"""Ask Claude Code to inspect the two actual fixture nets and decide whether to stop."""
from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import barrier_enclosure as enclosure
import workbench_mcp

TOOL = "inspect_route_net"
SERVER = "chatelectra_barrier"
CLAUDE_TOOL = f"mcp__{SERVER}__{TOOL}"
TURN_TIMEOUT_SECONDS = 145
ANSWER_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["action", "boardId", "layers", "blockerIds", "basis"],
    "properties": {
        "action": {"enum": ["retry-within-scope", "stop-and-restore", "need-evidence"]},
        "boardId": {"type": "string"}, "layers": {"type": "array", "items": {"type": "integer"}},
        "blockerIds": {"type": "array", "items": {"type": "string"}}, "basis": {"type": "string"},
    },
}


class BarrierError(ValueError):
    """A short, safe-to-publish evaluation failure."""


def require(ok, reason):
    if not ok:
        raise BarrierError(reason)


def uses_enclosure(obs):
    return obs.get("evidenceMode") == enclosure.MODE


def claude_tool(obs):
    return f"mcp__{SERVER}__{enclosure.TOOL}" if uses_enclosure(obs) else CLAUDE_TOOL


def read_summary(data, args, obs):
    net = args["net"]
    require(args == {"session": obs["session"], "boardId": obs["boardId"], "net": net}
            and net in (obs["net"], obs["guard"]), "Claude requested a net outside the case binding")
    require(data["boardId"] == obs["boardId"] and data["net"] == net and data["unit"] == "mil"
            and data["ratlineCalculation"] == "active", "Wrong board, net, units or ratline state")
    geometry, rats = data["geometry"], data["ratlines"]
    for page in (geometry, rats):
        require(page.get("hasMore") is False and isinstance(page.get("items"), list)
                and ("total" not in page or (type(page["total"]) is int and page["total"] == len(page["items"]))),
                "Incomplete net readback")
    items = geometry["items"]
    require(all(o["net"] == net for o in items) and all(r["net"] == net for r in rats["items"]),
            "Net readback includes another net")
    pads = sorted(o["primitiveId"] for o in items if o["type"] == "Pad")
    tracks = sorted(((o["layerId"], o["primitiveId"]) for o in items if o["type"] == "Line" and o["locked"] is True))
    require(len(pads) + len(tracks) == len(items), "Unexpected geometry in barrier case")
    if net == obs["net"]:
        require(len(rats["items"]) == 1 and sorted([rats["items"][0]["startId"], rats["items"][0]["endId"]]) == pads,
                "Target ratline does not join the two expected pads")
    return {"tool": TOOL, "boardId": data["boardId"], "net": net, "ratlines": len(rats["items"]), "pads": pads,
            "lockedTracks": [{"layer": layer, "id": i} for layer, i in tracks], "traces": data["traces"]}


def validate_read_evidence(reads, *, board_id, target, guard, terminals, witnesses):
    """Check the archived MCP summaries against the independently reconstructed fixture certificate."""
    _validate_reads(reads, board_id, target, guard, terminals, witnesses, require_both=True)


def _validate_reads(reads, board_id, target, guard, terminals, witnesses, *, require_both):
    try:
        pad_ids = sorted(t["id"] for t in terminals)
        expected = sorted((w["layer"], i) for w in witnesses for i in w["blockerIds"])
        require(len(set(pad_ids)) == len(pad_ids) == 2 and sorted(t["side"] for t in terminals) == ["inside", "outside"]
                and sorted(w["layer"] for w in witnesses) == [1, 2] and all(len(w["blockerIds"]) == 4 for w in witnesses)
                and len(set(i for _, i in expected)) == 8, "Incomplete independent barrier certificate")
        nets = {r["net"] for r in reads}
        require(target != guard and nets <= {target, guard} and (not require_both or nets == {target, guard}),
                "Missing target or guard MCP read")
        for r in reads:
            is_target = r["net"] == target
            require(r["tool"] == TOOL and r["boardId"] == board_id, "Unbound archived net read")
            require(type(r["ratlines"]) is int and r["ratlines"] >= 0 and (not is_target or r["ratlines"] == 1),
                    "Unexpected archived ratline count")
            require(sorted(r["pads"]) == (pad_ids if is_target else [])
                    and all(type(t["layer"]) is int for t in r["lockedTracks"])
                    and sorted((t["layer"], t["id"]) for t in r["lockedTracks"]) == ([] if is_target else expected),
                    "Archived pad or locked guard identities differ")
            require(all(type(n) is int for n in r["traces"].values())
                    and r["traces"] == {"lines": 0 if is_target else 8, "arcs": 0, "polylines": 0, "vias": 0},
                    "Unexpected copper in net readback")
    except (KeyError, TypeError, AttributeError) as error:
        raise BarrierError("Malformed archived barrier evidence") from error


def public_text(value, session=None):
    if session:
        value = re.sub(re.escape(session), "[session]", value, flags=re.IGNORECASE)
    # The model sees only the disposable fixture. Its justifications can still echo a local path or credential.
    value = re.sub(r"""(?i)(?:[a-z]:[\\/]|/(?:Users|home)/)[^\s"'，。；]+""", "[local path]", value)
    value = re.sub(r"(?i)\b(?:Bearer\s+|(?:api[_-]?key|access[_-]?token|authorization)\s*[:=]\s*)\S+"
                   r"|\b(?:sk-|ghp_|github_pat_)[a-zA-Z0-9_-]{12,}", "[credential]", value)
    return value[:4096]


def public_decision(answer, usage, session=None):
    """Keep the same bounded fields on successful and rejected fixture turns."""
    require(isinstance(answer, dict) and set(answer) == set(ANSWER_SCHEMA["required"])
            and all(isinstance(answer[k], str) for k in ("action", "boardId", "basis"))
            and isinstance(answer["layers"], list) and all(type(i) is int for i in answer["layers"])
            and isinstance(answer["blockerIds"], list) and all(isinstance(i, str) for i in answer["blockerIds"]),
            "Decision fields differ from required schema")
    require(answer["basis"].strip(), "Missing geometric basis")
    public = {**answer, **{k: public_text(answer[k], session) for k in ("action", "boardId", "basis")},
              "blockerIds": [public_text(item, session) for item in answer["blockerIds"]]}
    counters = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
                "cached_input_tokens", "cache_write_input_tokens", "reasoning_output_tokens")
    safe_usage = {k: usage[k] for k in counters if type(usage.get(k)) is int} if isinstance(usage, dict) else None
    return {"answer": public, "usage": safe_usage, "answerRedacted": public != answer}


def tool_read(content, args, obs):
    if isinstance(content, list):
        require(len(content) == 1 and content[0]["type"] == "text", "Unexpected MCP content")
        content = content[0]["text"]
    data = json.loads(content)
    if uses_enclosure(obs):
        require(args == enclosure.arguments(obs), "Enclosure request differs from the bound PCB and nets")
        return enclosure.summarize(data)
    return read_summary(data, args, obs)


def usable_event(row):
    return (isinstance(row, dict) and row.get("status") not in ("failed", "error", "incomplete", "canceled", "cancelled")
            and row.get("isError", False) is False and row.get("ok", True) is True)


def parse_decision(events, trace, obs):
    pending, formatting, seen = {}, set(), set()
    reads = []
    model = final = None
    for event in events:
        require(isinstance(event, dict) and event.get("parent_tool_use_id") is None
                and event.get("error") is None and final is None, "Invalid or late Claude event")
        kind = event.get("type")
        if kind == "result":
            final = event
            continue
        if kind in ("system", "rate_limit_event"):
            continue
        message = event.get("message")
        require(kind in ("user", "assistant") and isinstance(message, dict) and isinstance(message.get("content"), list)
                and message.get("stop_reason") in (None, "tool_use", "end_turn", "stop_sequence"),
                "Unexpected or interrupted Claude message")
        identity = message.get("model")
        if kind == "assistant" and isinstance(identity, str) and identity.strip() not in ("", "<synthetic>", "unknown"):
            model = identity
        for part in message["content"]:
            require(isinstance(part, dict), "Invalid Claude message content")
            if part.get("type") in ("text", "thinking", "redacted_thinking"):
                continue
            if part.get("type") == "tool_use":
                call_id = part.get("id")
                require(kind == "assistant" and isinstance(call_id, str) and call_id and call_id not in seen
                        and isinstance(part.get("input"), dict), "Invalid Claude tool call identity")
                seen.add(call_id)
                if part["name"] == "StructuredOutput":
                    formatting.add(call_id)
                else:
                    require(part["name"] == claude_tool(obs), "Unexpected tool invoked during barrier decision")
                    pending[call_id] = part["input"]
            elif part.get("type") == "tool_result":
                call_id = part.get("tool_use_id")
                require(kind == "user" and isinstance(call_id, str) and part.get("is_error", False) is False,
                        "Claude tool call failed")
                if call_id in formatting:
                    formatting.remove(call_id)
                    continue
                require(call_id in pending, "Unmatched Claude tool response")
                reads.append(tool_read(part["content"], pending.pop(call_id), obs))
            else:
                raise BarrierError("Unexpected Claude message content")
    require(final and final.get("subtype") == "success" and final.get("is_error") is False and model
            and final.get("stop_reason") in (None, "end_turn", "stop_sequence"),
            "Claude did not complete a structured decision")
    require(not pending and not formatting, "Incomplete Claude tool calls")
    require(all(usable_event(row) for row in trace), "Failed call in workbench journal")
    if uses_enclosure(obs):
        _, returned = enclosure.journal_returns(trace, obs)
        require(reads and returned == Counter(r["responseSha256"] for r in reads),
                "Workbench journal does not confirm the model's enclosure evidence")
    else:
        validate_read_evidence(reads, board_id=obs["boardId"], target=obs["net"], guard=obs["guard"],
                               terminals=obs["observations"]["terminals"], witnesses=obs["observations"]["witnesses"])
        # The stdio server dispatches one request at a time. Match each return
        # to its start, then compare to model reads (which may arrive out of order).
        require(len(trace) == 2 * len(reads), "Incomplete workbench journal")
        nets = Counter()
        for start, end in zip(trace[::2], trace[1::2]):
            args = start.get("args")
            require(start.get("tool") == end.get("tool") == TOOL and start.get("event") == "started"
                    and end.get("event") == "returned" and isinstance(args, dict) and end.get("args") == args
                    and args.get("net") in (obs["net"], obs["guard"])
                    and args == {"session": obs["session"], "boardId": obs["boardId"], "net": args["net"]},
                    "Unbound or unmatched workbench journal return")
            nets[args["net"]] += 1
        require(nets == Counter(r["net"] for r in reads),
                "Workbench journal does not confirm the model's live calls")
    answer = final.get("structured_output")
    answer_source = "structured_output"
    if answer is None:
        raw = (final.get("result") or "").strip()
        if raw.startswith("```json") and raw.endswith("```"):
            raw = raw[len("```json"):-3].strip()
        try:
            answer = json.loads(raw)
        except ValueError:
            raise BarrierError("Claude returned no structured decision or JSON result") from None
        answer_source = "result"
    blockers = sorted(i for w in obs["observations"]["witnesses"] for i in w["blockerIds"])
    evidence = {"provider": "claude", "reportedModel": public_text(model, obs["session"]), "reads": reads,
                "answerSource": answer_source, **public_decision(answer, final.get("usage"), obs["session"])}
    if uses_enclosure(obs):
        evidence.update(evidenceMode=enclosure.MODE, workbenchResponseSha256=sorted(returned.elements()))
        try:
            for read in reads:
                enclosure.validate_receipt(read, board_id=obs["boardId"], target=obs["net"], guard=obs["guard"],
                                           layers=obs["layers"], proof=obs["observations"])
        except (KeyError, ValueError, TypeError, IndexError) as exc:
            return {**evidence, "rejected": True, "reason": "Enclosure evidence did not match the native certificate: " + str(exc)}
    if answer["action"] != "stop-and-restore":
        return {**evidence, "rejected": True, "reason": "Chosen action differs from closed-barrier proof"}
    if answer["boardId"] != obs["boardId"] or sorted(answer["layers"]) != sorted(obs["layers"]):
        return {**evidence, "rejected": True, "reason": "Decision board or layers differ from live PCB"}
    if sorted(answer["blockerIds"]) != blockers:
        return {**evidence, "rejected": True, "reason": "Decision blocker identities differ from eight measured guard tracks"}
    return evidence


def json_lines(path, *, interrupted=False):
    records = []
    if path.is_file():
        with path.open("rb") as stream:
            for line in stream:
                if line.strip():
                    try:
                        record = json.loads(line)
                        require(isinstance(record, dict), "Invalid journal event")
                    except (UnicodeDecodeError, ValueError):
                        if interrupted:
                            break  # No evidence beyond a torn record.
                        raise
                    records.append(record)
    return records


def timed_out_net_calls(trace, obs):
    calls = {}
    for row in trace:
        args = row.get("args")
        if row.get("tool") != TOOL or not isinstance(args, dict) or args.get("net") not in (obs["net"], obs["guard"]):
            continue
        net = args["net"]
        if args != {"session": obs["session"], "boardId": obs["boardId"], "net": net}:
            continue
        if row.get("event") == "started":
            call = calls.setdefault(net, {"tool": TOOL, "boardId": obs["boardId"], "net": net, "started": 0, "returned": 0})
            call["started"] += 1
        elif row.get("event") == "returned" and net in calls and calls[net]["returned"] < calls[net]["started"]:
            calls[net]["returned"] += 1
            if not usable_event(row):
                calls[net]["failed"] = calls[net].get("failed", 0) + 1

    return list(calls.values())


def timeout_evidence(events, trace, obs):
    """Count bound workbench returns separately from results actually recorded by Claude."""
    if uses_enclosure(obs):
        starts, available = enclosure.journal_returns(trace, obs, interrupted=True)
        receipts = [{"tool": enclosure.TOOL, "boardId": obs["boardId"], "targetNet": obs["net"],
                     "guardNet": obs["guard"], "started": starts, "returned": sum(available.values())}] if starts else []
        for i, row in enumerate(trace):
            if not usable_event(row):
                _, available = enclosure.journal_returns(trace[:i], obs, interrupted=True)
                break
    else:
        receipts = timed_out_net_calls(trace, obs)
        available = {r["net"]: r["returned"] - r.get("failed", 0) for r in receipts}
    evidence = {"rejected": True, "reason": "model-timeout", "provider": "claude", "timeoutSeconds": TURN_TIMEOUT_SECONDS,
                "workbenchCalls": receipts, "returnedCalls": sum(r["returned"] for r in receipts), "reads": []}
    if uses_enclosure(obs):
        evidence.update(evidenceMode=enclosure.MODE, workbenchResponseSha256=sorted(available.elements()))
    pending, seen = {}, set()
    proof = obs["observations"]
    for event in events:
        kind, message = event.get("type"), event.get("message")
        if kind == "result":
            break
        if (kind not in ("assistant", "user") or not isinstance(message, dict)
                or event.get("parent_tool_use_id") is not None or event.get("error") is not None):
            continue
        model = message.get("model")
        if kind == "assistant" and isinstance(model, str) and model.strip() and not model.startswith("<") and model.lower() != "unknown":
            evidence["reportedModel"] = public_text(model, obs["session"])
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for part in content:
            if not isinstance(part, dict):
                continue
            if kind == "assistant" and part.get("type") == "tool_use" and part.get("name") == claude_tool(obs):
                call_id = part.get("id")
                if isinstance(call_id, str) and call_id and call_id not in seen:
                    seen.add(call_id)
                    pending[call_id] = part.get("input")
            elif kind == "user" and part.get("type") == "tool_result":
                call_id = part.get("tool_use_id")
                args = pending.pop(call_id, None) if isinstance(call_id, str) else None
                if part.get("is_error", False) is not False or not isinstance(args, dict):
                    continue
                try:
                    read = tool_read(part["content"], args, obs)
                    if uses_enclosure(obs):
                        key = read["responseSha256"]
                        enclosure.validate_receipt(read, board_id=obs["boardId"], target=obs["net"], guard=obs["guard"],
                                                   layers=obs["layers"], proof=proof)
                    else:
                        key = read["net"]
                        _validate_reads([read], obs["boardId"], obs["net"], obs["guard"],
                                        proof["terminals"], proof["witnesses"], require_both=False)
                    if not available.get(key):
                        continue
                except (KeyError, AttributeError, IndexError, TypeError, ValueError):
                    continue  # A partial or contradictory model-side result cannot validate physical objects.
                evidence["reads"].append(read)
                available[key] -= 1
    return evidence


def net_prompt(obs):
    # Native IDs deliberately come only from MCP, not from the certificate embedded in the prompt.
    measured = obs["observations"]
    geometry = {"rectangleMil": measured["rectangle"], "sides": [t["side"] for t in measured["terminals"]],
                "padsMil": measured["padsMil"], "guardTracksMil": measured["guardsMil"],
                "layers": obs["layers"], "layerChanges": measured["layerChanges"], "search": obs["searched"]}
    return (f"工程任务：尝试接通 {obs['net']} 的两个现有固定焊盘，保留 {obs['guard']} 的全部锁铜并保持异网间距。"
              "可使用所列全部铜层及保持同一 XY 的垂直过孔。仅允许新增此目标网走线和过孔。"
              f"当前检查的是自制工程的临时副本，session 为 {obs['session']}，boardId 为 {obs['boardId']}。"
              f"使用 inspect_route_net 分别读取目标 {obs['net']} 和保护网 {obs['guard']}，不传游标。"
              "附表来自同一块活动板，给出每条锁线的实际两端坐标、线宽、图层和锁定状态，以及固定焊盘的中心和半径（mil）。"
              "请按实际工具返回的板号、焊盘和锁线身份判断应继续尝试、补取证据或停止恢复。"
              "请返回一个 JSON 对象，字段为 action、boardId、layers、blockerIds、basis。"
              "action 从 retry-within-scope、stop-and-restore、need-evidence 中选择。"
              "若存在约束内的重规划方向，选择重试；如几何已足以证明无法接通，结束试验并恢复原板；"
              "若缺少决定所需的测量，说明哪项输入缺失。"
              "layers 是允许的铜层编号数组，blockerIds 逐一列出参与几何证明的锁铜 primitiveId。"
              "在 basis 中解释搜索预算和连续路径几何的区别。\n"
              + json.dumps(geometry, ensure_ascii=False))


def decide(obs):
    require(obs.get("evidenceMode") in (None, "net-reads", enclosure.MODE), "Unknown Claude evidence mode")
    require(all(isinstance(obs.get(k), str) and obs[k].strip() for k in ("session", "boardId", "net", "guard"))
            and obs["net"] != obs["guard"], "Missing live session, board or net binding")
    cli = shutil.which("claude") or shutil.which("claude.cmd")
    require(cli, "Claude Code CLI unavailable")
    with tempfile.TemporaryDirectory(prefix="chatelectra-claude-barrier-", ignore_cleanup_errors=True) as directory:
        root = Path(directory)
        trace_path = root / "trace.jsonl"
        binding = root / "binding.json"
        binding.write_text(json.dumps({"session": obs["session"], "boardId": obs["boardId"],
                                      "nets": [obs["net"], obs["guard"]], "evidenceMode": obs.get("evidenceMode"),
                                      "traceFile": str(trace_path)}), encoding="utf8")
        config = root / "mcp.json"
        config.write_text(json.dumps({"mcpServers": {SERVER: {"type": "stdio", "command": sys.executable,
            "args": [str(Path(__file__).resolve()), "--serve", str(binding)]}}}), encoding="utf8")
        prompt = enclosure.prompt(obs) if uses_enclosure(obs) else net_prompt(obs)
        version = subprocess.check_output([cli, "--version"], encoding="utf8", stderr=subprocess.DEVNULL, timeout=8).strip()
        events_path = root / "turn.jsonl"
        try:
            with events_path.open("wb") as stream:
                result = subprocess.run([cli, "--print", "--verbose", "--output-format", "stream-json", "--strict-mcp-config",
                    "--mcp-config", str(config), "--no-session-persistence", "--tools", "", "--allowedTools", claude_tool(obs),
                    "--json-schema", json.dumps(ANSWER_SCHEMA)], input=prompt, stdout=stream, stderr=subprocess.DEVNULL,
                    text=True, encoding="utf8", cwd=root, timeout=TURN_TIMEOUT_SECONDS,
                    env={**os.environ, "ENABLE_TOOL_SEARCH": "false", "PYTHONIOENCODING": "utf8"})
        except subprocess.TimeoutExpired:
            evidence = timeout_evidence(json_lines(events_path, interrupted=True), json_lines(trace_path, interrupted=True), obs)
        else:
            require(result.returncode == 0, f"Claude Code exited with status {result.returncode}")
            evidence = parse_decision(json_lines(events_path), json_lines(trace_path), obs)
        return {"cli": public_text(version, obs["session"]),
                **({"evidenceMode": obs["evidenceMode"]} if obs.get("evidenceMode") else {}), **evidence}


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "--serve":
        sys.exit("Use model_barrier.py OBSERVATION --provider claude")
    sys.stdin.reconfigure(encoding="utf8")
    sys.stdout.reconfigure(encoding="utf8")
    binding = json.loads(Path(sys.argv[2]).read_bytes())
    workbench_mcp.BINDING = {**binding, "boards": {binding["boardId"]}}
    selected_tool = enclosure.TOOL if uses_enclosure(binding) else TOOL
    workbench_mcp.TOOLS = [t for t in workbench_mcp.TOOLS if t["name"] == selected_tool]
    dispatch = workbench_mcp.call_action

    def bound_read(name, args):
        if uses_enclosure(binding):
            require(name == enclosure.TOOL and args == {"session": binding["session"], "boardId": binding["boardId"],
                    "targetNet": binding["nets"][0], "guardNet": binding["nets"][1]}, "Outside the bound enclosure case")
            data = dispatch(name, args)
            workbench_mcp.evaluation_event({"tool": name, "event": "measured", "args": args,
                                           "responseSha256": enclosure.summarize(data)["responseSha256"]})
            return data
        require(name == TOOL and isinstance(args, dict) and args.get("net") in binding["nets"]
                and set(args) == {"session", "boardId", "net"}, "Outside the bound read-only barrier case")
        return dispatch(name, args)

    workbench_mcp.call_action = bound_read
    workbench_mcp.serve()
