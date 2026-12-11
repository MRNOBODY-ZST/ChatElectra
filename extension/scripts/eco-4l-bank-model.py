"""Resolve a Chinese placement instruction with a live, read-only workbench MCP tool."""
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from time import perf_counter
import tomllib

ROOT = Path(__file__).resolve().parents[2]
NAME = "chatelectra_workbench"
TOOL = "inspect_placement_group"
CLAUDE_TOOL = f"mcp__{NAME}__{TOOL}"
REFS = ["J1", "J2", "R1", "R2"]
MOVE_FIELDS = {"ref": {"type": "string", "enum": ["J2", "R1", "R2"]}, "id": {"type": "string"},
               "x": {"type": "number"}, "y": {"type": "number"}, "rotation": {"type": "number"}}
ANSWER_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["boardId", "moves", "nets"],
                 "properties": {"boardId": {"type": "string"},
                                "moves": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                          "required": list(MOVE_FIELDS), "properties": MOVE_FIELDS}},
                                "nets": {"type": "array", "items": {"type": "string"}}}}
QUESTIONS = {
    "north-east": "台架北面的夹具调整了出口。请以源板为准，把 UART 的 RACK 端向右 40 mil、向上 110 mil 平移，同步移动两只 330 Ω 串阻。",
    "south-east": "条件变了，台架的出线口现在在南面。请从同一块原始板重新取值，把 UART 的 RACK 端和两个串阻向右 40 mil、向下 110 mil 平移。"
}

def question_for(direction, feedback=""):
    question = QUESTIONS[direction] + (
        "PCB 工程坐标向右为 X 正方向，向上为 Y 正方向。固定 DUT 端，保留旋转、地铜及差分参考对。"
        "DUT 端为 J1，RACK 端为 J2，UART 串阻为 R1 和 R2。"
        "只调用 inspect_placement_group 一次查询这四个位号的实时位置、器件 ID 及其焊盘网，然后直接完成回答。"
        "请在最终回复中直接给出含 boardId、moves、nets 的完整 JSON 对象。moves 数组每项含 ref、id、x、y、rotation，使用绝对 mil 坐标。"
        "moves 只包含需要移动的 J2、R1、R2，nets 是受这次移动影响的四条普通 UART 支线。不要执行写入。"
    )
    if feedback:
        question += " 上轮预检未通过，未写入副本。请重新查源板并按本轮方向重算。预检信息：" + feedback
    return question


def _json_text(content):
    if isinstance(content, list):
        if len(content) != 1 or content[0].get("type") != "text":
            raise ValueError("Unexpected MCP content")
        content = content[0].get("text")
    if not isinstance(content, str):
        raise ValueError("MCP result is not text")
    return json.loads(content)


def _validate_observation(args, data, session, board_id):
    refs = args.get("refs") if isinstance(args, dict) else None
    if (not isinstance(refs, list) or len(refs) != len(REFS) or not all(isinstance(r, str) for r in refs)
            or set(refs) != set(REFS) or args != {"session": session, "boardId": board_id, "refs": refs}):
        raise ValueError("Unbound placement request")
    if not isinstance(data, dict) or data.get("boardId") != board_id or data.get("unit") != "mil":
        raise ValueError("Unbound placement observation")
    if data.get("axes") != {"positiveX": "right", "positiveY": "up"}:
        raise ValueError("Unexpected placement axes")
    components = data.get("components")
    if (not isinstance(components, list) or not all(isinstance(c, dict) for c in components)
            or [c.get("ref") for c in components] != refs):
        raise ValueError("Model did not inspect the four live components")
    ids = set()
    for component in components:
        if (not isinstance(component.get("id"), str) or not component["id"] or type(component.get("locked")) is not bool
                or not all(_number(component.get(k)) for k in ("x", "y", "rotation"))):
            raise ValueError("Malformed placement component")
        if component["id"] in ids:
            raise ValueError("Duplicate placement component ID")
        ids.add(component["id"])
        pins = component.get("pins")
        if (not isinstance(pins, list) or len(pins) != 2 or not all(isinstance(p, dict) for p in pins)
                or {p.get("number") for p in pins} != {"1", "2"}
                or not all(isinstance(p.get("net"), str) and p["net"] and _number(p.get("x")) and _number(p.get("y"))
                           for p in pins)):
            raise ValueError("Malformed placement pad readback")
    return data


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _validate_answer(answer, board_id):
    if not isinstance(answer, dict) or set(answer) != {"boardId", "moves", "nets"} or answer["boardId"] != board_id:
        raise ValueError("Model returned a different board")
    moves = answer.get("moves")
    if (not isinstance(moves, list) or len(moves) != 3
            or {m.get("ref") for m in moves if isinstance(m, dict)} != {"J2", "R1", "R2"}):
        raise ValueError("Model returned an incomplete move set")
    if any(not isinstance(m, dict) or set(m) != {"ref", "id", "x", "y", "rotation"}
           or not isinstance(m["id"], str) or not m["id"] or not all(_number(m[k]) for k in ("x", "y", "rotation"))
           for m in moves):
        raise ValueError("Malformed model move")
    nets = answer.get("nets")
    if not isinstance(nets, list) or len(nets) != 4 or not all(isinstance(n, str) and n for n in nets) or len(set(nets)) != 4:
        raise ValueError("Malformed model network list")
    return answer


def _extract_answer(final, board_id):
    if final.get("structured_output") is not None:
        return _validate_answer(final["structured_output"], board_id), "structured_output"
    # Claude may precede or follow the JSON with an explanation. Accept exactly one
    # complete move object; its numerical poses still go through the native preflight.
    raw = final.get("result") or ""
    decoder = json.JSONDecoder()
    answers = []
    for index, char in enumerate(raw):
        if char != "{":
            continue
        try:
            value, _ = decoder.raw_decode(raw[index:])
        except ValueError:
            continue
        if isinstance(value, dict) and {"boardId", "moves", "nets"} <= value.keys():
            answers.append(_validate_answer(value, board_id))
    if len(answers) != 1:
        raise ValueError("Claude returned no unique JSON placement decision")
    return answers[0], "result"


def _claude_answer(events, trace, session, board_id):
    pending, format_calls, seen = {}, set(), set()
    reads, model, final = [], None, None
    for event in events:
        kind = event.get("type")
        if kind == "result":
            if final is not None:
                raise ValueError("Repeated Claude result")
            final = event
        if kind not in ("assistant", "user"):
            continue
        message = event.get("message")
        if not isinstance(message, dict):
            continue
        if kind == "assistant" and isinstance(message.get("model"), str) and message["model"].strip():
            if message["model"] not in ("<synthetic>", "unknown"):
                model = message["model"]
        for part in message.get("content", []):
            if not isinstance(part, dict):
                continue
            if kind == "assistant" and part.get("type") == "tool_use":
                call_id = part.get("id")
                if not isinstance(call_id, str) or call_id in seen:
                    raise ValueError("Invalid Claude tool call identity")
                seen.add(call_id)
                if part.get("name") == "StructuredOutput":
                    format_calls.add(call_id)
                elif part.get("name") == CLAUDE_TOOL:
                    if not isinstance(part.get("input"), dict):
                        raise ValueError("Malformed placement tool request")
                    pending[call_id] = part["input"]
                else:
                    raise ValueError("Unexpected tool invoked during placement decision: " + repr(part.get("name")))
            elif kind == "user" and part.get("type") == "tool_result":
                call_id = part.get("tool_use_id")
                if call_id in format_calls:
                    format_calls.remove(call_id)
                    continue
                if call_id not in pending or part.get("is_error"):
                    raise ValueError("Unmatched or unsuccessful Claude tool response")
                args = pending.pop(call_id)
                data = _json_text(part.get("content"))
                data = _validate_observation(args, data, session, board_id)
                reads.append({"tool": TOOL, "requestedRefs": args["refs"], "observation": data})
    if final is None or final.get("subtype") != "success" or final.get("is_error") or not model:
        raise ValueError("Claude did not complete a structured placement decision")
    if pending or format_calls:
        raise ValueError("Incomplete Claude tool calls")
    if len(reads) != 1:
        raise ValueError("Expected one live placement observation")
    answer, answer_source = _extract_answer(final, board_id)
    if len(trace) != 2 or [row.get("event") for row in trace] != ["started", "returned"]:
        raise ValueError("Workbench journal does not confirm the live placement call")
    expected_args = {"session": session, "boardId": board_id, "refs": reads[0]["requestedRefs"]}
    if any(row.get("tool") != TOOL or row.get("args") != expected_args for row in trace):
        raise ValueError("Workbench journal has an unbound placement call")
    return {"provider": "claude", "reportedModel": model, "reads": reads, "answer": answer,
            "answerSource": answer_source, "usage": final.get("usage")}


def _claude_decide(session, board_id, question, skill):
    command = shutil.which("claude") or shutil.which("claude.cmd")
    if not command:
        raise ValueError("Claude Code CLI unavailable")
    with tempfile.TemporaryDirectory(prefix="chatelectra-bank-claude-", ignore_cleanup_errors=True) as tmp:
        directory = Path(tmp)
        trace = directory / "trace.jsonl"
        binding = directory / "binding.json"
        binding.write_text(json.dumps({"session": session, "boardId": board_id, "traceFile": str(trace)}), encoding="utf8")
        config = directory / "mcp.json"
        config.write_text(json.dumps({"mcpServers": {NAME: {"type": "stdio", "command": sys.executable,
            "args": [str(Path(__file__).resolve()), "--serve-read", str(binding)]}}}), encoding="utf8")
        events_path = directory / "turn.jsonl"
        prompt = (f"布局参考\n{skill}\n本次工程指令\n{question}\nsession={session}\nboardId={board_id}\n"
                  '输出字段名严格使用 {"boardId":"…","moves":[{"ref":"…","id":"…","x":0,"y":0,"rotation":0}],'
                  '"nets":["…"]}。请把示意中的值替换为全部真实结果并结束本轮。')
        version = subprocess.check_output([command, "--version"], encoding="utf8", stderr=subprocess.DEVNULL, timeout=8).strip()
        start = perf_counter()
        with events_path.open("wb") as stream:
            result = subprocess.run([command, "-p", "--verbose", "--output-format", "stream-json",
                "--strict-mcp-config", "--mcp-config", str(config), "--no-session-persistence", "--tools", "",
                "--allowedTools", CLAUDE_TOOL, "--json-schema", json.dumps(ANSWER_SCHEMA)], input=prompt,
                stdout=stream, stderr=subprocess.DEVNULL, text=True, encoding="utf8", cwd=directory, timeout=180,
                env={**os.environ, "ENABLE_TOOL_SEARCH": "false", "PYTHONIOENCODING": "utf8"})
        events = [json.loads(line) for line in events_path.read_text(encoding="utf8").splitlines() if line.strip()]
        if result.returncode:
            subtype = next((e.get("subtype") for e in events if e.get("type") == "result"), "no-result")
            raise ValueError(f"Claude Code exit {result.returncode}, terminal status {subtype}")
        trace_rows = [json.loads(line) for line in trace.read_text(encoding="utf8").splitlines() if line.strip()] if trace.exists() else []
        evidence = _claude_answer(events, trace_rows, session, board_id)
        evidence.update(cli=version, seconds=round(perf_counter() - start, 3))
        return evidence


def _codex_decide(session, board_id, direction, feedback=""):
    command = shutil.which("codex.cmd" if os.name == "nt" else "codex") or shutil.which("codex")
    if not command:
        raise ValueError("Codex CLI unavailable")
    if os.name == "nt" and command.lower().endswith(".cmd"):
        # Launch npm's actual executable so a timeout also terminates the model process.
        bundled = list((Path(command).parent/"node_modules/@openai/codex/node_modules").glob(
            "@openai/codex-win32-*/vendor/*/bin/codex.exe"))
        if len(bundled) == 1:
            command = str(bundled[0])
    config_path = Path(os.environ.get("CODEX_HOME", Path.home()/".codex"))/"config.toml"
    config = tomllib.loads(config_path.read_text(encoding="utf-8-sig")) if config_path.exists() else {}
    settings = [command,"-a","never","exec","--ephemeral","-s","read-only","--skip-git-repo-check","--json",
                "--disable","shell_tool","--disable","unified_exec","--disable","apps","-c",'model_reasoning_effort="low"']
    for name in config.get("mcp_servers", {}):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise ValueError("Unexpected MCP server name")
        settings.extend(["-c",f"mcp_servers.{name}.enabled=false"])
    question = QUESTIONS[direction] + (
        "PCB 工程坐标向右为 X 正方向，向上为 Y 正方向。固定 DUT 端，保留旋转、地铜及差分参考对。"
        "DUT 端为 J1，RACK 端为 J2，UART 串阻为 R1 和 R2。"
        "先调用 inspect_placement_group 一次查询这四个位号的实时位置、器件 ID 及其焊盘网。"
        "只输出 JSON 对象，包含 boardId、moves 数组（每项含 ref、id、x、y、rotation，使用绝对 mil 坐标）和 nets 数组。"
        "nets 是受这次移动影响的四条普通 UART 支线。不要执行写入。"
    )
    if feedback:
        question += " 上轮预检未通过，未写入副本。请重新查源板并按本轮方向重算。预检信息：" + feedback
    skill = (ROOT/".agents/skills/place-interface-group/SKILL.md").read_text(encoding="utf8")
    # On Windows a just-exited CLI helper can briefly retain its inherited stdout handle.
    # Removing that ephemeral journal is independent of the validated model response.
    with tempfile.TemporaryDirectory(prefix="chatelectra-bank-model-", ignore_cleanup_errors=True) as tmp:
        directory = Path(tmp)
        binding = directory/"binding.json"
        binding.write_text(json.dumps({"session":session,"boardId":board_id}),encoding="utf8")
        conf = {"command":sys.executable, "args":[str(ROOT/"companion/workbench_mcp.py"),"--bind-fixture",str(binding)],
                "enabled":True, "enabled_tools":[TOOL],"tool_timeout_sec":70}
        for key,value in conf.items():
            settings.extend(["-c",f"mcp_servers.{NAME}.{key}={json.dumps(value)}"])
        prompt = question + f"\nsession={session}\nboardId={board_id}\n布局 Skill\n{skill}"
        output = directory/"answer.json"
        start = perf_counter()
        with (directory/"turn.jsonl").open("w",encoding="utf8") as journal:
            proc = subprocess.run([*settings,"-o",str(output),"-"], input=prompt,cwd=directory,stdout=journal,
                                  stderr=subprocess.DEVNULL,encoding="utf8",errors="replace",timeout=240)
        events = [json.loads(line) for line in (directory/"turn.jsonl").read_text(encoding="utf8").splitlines()]
        if proc.returncode:
            types = [e["type"] for e in events if "type" in e][-6:]
            raise ValueError(f"Codex CLI exit {proc.returncode}, last event types {types}")
        answer = json.loads(output.read_text(encoding="utf8").strip().removeprefix("```json").removesuffix("```").strip())
        seconds = round(perf_counter()-start,3)
    reads = []
    for event in events:
        if event.get("type") != "item.completed":
            continue
        item = event["item"]
        if item["type"] in ("command_execution","file_change"):
            raise ValueError("Unexpected tool during placement decision")
        if item["type"] != "mcp_tool_call":
            continue
        if item["server"] != NAME or item["tool"] != TOOL or item.get("status") != "completed" or item.get("error"):
            raise ValueError("Unexpected or unsuccessful model tool call")
        args = json.loads(item["arguments"]) if isinstance(item["arguments"],str) else item["arguments"]
        data = json.loads(item["result"]["content"][0]["text"])
        if args["session"] != session or data["boardId"] != board_id or data["unit"] != "mil":
            raise ValueError("Unbound placement observation")
        reads.append({"tool":TOOL,"requestedRefs":args["refs"],"observation":data})
    if not reads or {c["ref"] for read in reads for c in read["observation"]["components"]} != {"J1","J2","R1","R2"}:
        raise ValueError("Model did not inspect the four live components")
    return {"question":question,"reads":reads,"answer":answer,"seconds":seconds,
            "usage":next((e["usage"] for e in reversed(events) if e.get("usage")),None),
            "cli":subprocess.check_output([command,"--version"],text=True).strip(),"configuredModel":config.get("model")}


def decide(session, board_id, direction, feedback="", provider="codex"):
    if direction not in QUESTIONS:
        raise ValueError("Unknown placement direction")
    if provider not in ("codex", "claude"):
        raise ValueError("Unsupported placement harness")
    if provider == "codex":
        return _codex_decide(session, board_id, direction, feedback)
    question = question_for(direction, feedback)
    skill = (ROOT / ".agents/skills/place-interface-group/SKILL.md").read_text(encoding="utf8")
    return {**_claude_decide(session, board_id, question, skill), "question": question}


def serve_read(binding_file):
    # Reduce both discovery and dispatch to this single read, including calls that skip tools/list.
    sys.path.insert(0, str(ROOT / "companion"))
    import workbench_mcp
    binding = json.loads(Path(binding_file).read_bytes())
    workbench_mcp.BINDING = {**binding, "boards": {binding["boardId"]}}
    workbench_mcp.TOOLS = [t for t in workbench_mcp.TOOLS if t["name"] == TOOL]
    sys.stdin.reconfigure(encoding="utf8")
    sys.stdout.reconfigure(encoding="utf8")
    workbench_mcp.serve()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--serve-read":
        serve_read(sys.argv[2])
        sys.exit(0)
    if len(sys.argv) not in (5, 6):
        raise SystemExit("usage: eco-4l-bank-model.py SESSION BOARD_ID DIRECTION FEEDBACK [codex|claude]")
    try:
        print(json.dumps(decide(*sys.argv[1:5], provider=sys.argv[5] if len(sys.argv) == 6 else "codex"), ensure_ascii=True))
    except ValueError as error:
        # A concise diagnostic for the parent to include in this attempt's evidence.
        print(json.dumps({"rejection": str(error)[:200]}))
        sys.exit(1)
