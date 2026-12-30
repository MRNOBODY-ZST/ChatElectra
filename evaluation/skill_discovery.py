"""Observe project Skill selection in fresh Codex or Claude Code sessions.

The default surface delivers Skill runtime files from HEAD. repository-entry
also delivers the root instructions. Both omit graders and unrelated evidence.
This controls project inputs, not access to the host account or filesystem.
An observed body means its text appeared in successful tool output.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from time import perf_counter
import tomllib

from instruction_inventory import ENTRY, link_targets
from model_process import run_harness, startup_notice

ROOT = Path(__file__).resolve().parents[1]
CASES = Path(__file__).with_name("skill-discovery") / "cases-v1.json"
SERVER = "chatelectra_knowledge"
PREFIX = f"mcp__{SERVER}__"
SURFACES = ("skills-only", "repository-entry")
SERVICE = {"knowledge/" + name for name in (
    "mcp_server.py", "kb.py", "local_library.py", "ddr4_skew.py", "cards.json", "evidence.json")}
CHECKS = {"training/tools/" + name for name in (
    "analyze_audit_trace_style.py", "check_route_batches.py", "compare_eda_assembly.py",
    "compare_eda_boms.py", "measure_reference_gaps.py", "pad_exit_check.py", "reference-gaps.md")}
SUPPORT = re.compile(r"\.agents/skills/[a-z0-9-]+/(?:agents/openai\.yaml|references/[\w-]+\.md|"
                     r"scripts/(?!test_)[\w-]+\.(?:py|mjs))")


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def parse_json(text):
    """Do not grade ambiguous duplicate keys or values that cannot be archived."""
    def unique(pairs):
        data = dict(pairs)
        if len(data) != len(pairs):
            raise ValueError("Duplicate field")
        return data

    data = json.loads(text, object_pairs_hook=unique)
    json.dumps(data, allow_nan=False, ensure_ascii=False).encode()
    return data


def stage_project(project, revision, surface):
    """Deliver regular files from one commit. Keep MCP data outside the task directory."""
    if surface not in SURFACES or not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError("Expected a known surface and full commit ID")
    entries = {"AGENTS.md", "AGENTS.override.md", "CLAUDE.md"} if surface == "repository-entry" else set()
    paths = subprocess.check_output(["git", "ls-tree", "-r", "-z", "--name-only", revision, "--",
                                     ".agents/skills", ".claude/skills", *sorted(entries | SERVICE | CHECKS)], cwd=ROOT)
    selected = {rel for rel in paths.decode().split("\0")
                if rel in entries or rel in SERVICE or rel in CHECKS or ENTRY.fullmatch(rel) or SUPPORT.fullmatch(rel)}
    skills = {rel.split("/")[2] for rel in selected if rel.startswith(".agents/") and ENTRY.fullmatch(rel)}
    wrappers = {rel.split("/")[2] for rel in selected if rel.startswith(".claude/") and ENTRY.fullmatch(rel)}
    if not SERVICE <= selected or not skills or skills != wrappers or (entries - {"AGENTS.override.md"}) - selected:
        raise ValueError("Incomplete project or knowledge surface")
    data = subprocess.check_output(["git", "archive", "--format=tar", revision, "--", *sorted(selected)], cwd=ROOT)
    project.mkdir()
    manifest, service = {}, {}
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        for item in archive:
            if item.isdir():
                continue
            rel = item.name
            if not item.isfile() or rel not in selected:
                raise ValueError("Unexpected archived entry")
            selected.remove(rel)
            content = archive.extractfile(item).read()
            target = (project.parent if rel in SERVICE else project) / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as out:
                out.write(content)
            (service if rel in SERVICE else manifest)[rel] = hashlib.sha256(content).hexdigest()
    if selected:
        raise ValueError("Archive omitted selected inputs")
    omitted = {path for rel in manifest if rel.endswith(".md")
               for _, path, _ in link_targets(project, rel, (project / rel).read_text(encoding="utf-8-sig"))
               if not (project / path).exists()}
    return {"surface": surface, "skills": len(skills), "projectFiles": len(manifest),
            "entryFiles": sorted(entries & manifest.keys()), "projectSha256": fingerprint(manifest),
            "knowledgeSha256": fingerprint(service), "omittedTargets": sorted(omitted)}


def attachment(case):
    if "attachmentBase" not in case:
        return None
    report = json.loads((ROOT / case["attachmentBase"]).read_bytes())
    report["boardRevision"] = report["timing"]["boardRevision"] = case["boardRevision"]
    for row, value in zip(report["timing"]["rows"], case["reportedSkewPs"], strict=True):
        row["skewPs"] = value
    return report


def skill_headings(root=ROOT):
    headings = {}
    for path in (root / ".agents/skills").glob("*/SKILL.md"):
        body = path.read_text(encoding="utf8").split("\n---\n", 1)[1]
        headings[path.parent.name] = next(line for line in body.splitlines() if line.startswith("# "))
    return headings


def body_lines(output):
    """Keep literal quantities. Also accept Read and numbered-shell prefixes."""
    lines = [line.lstrip() for line in output.splitlines() if line.strip()]
    yield [line.strip() for line in lines]
    matches = [re.fullmatch(r"(\d{1,8})(?:→|\s+)(.*)", line) for line in lines]
    numbers = [int(m[1]) for m in matches if m]
    if (len(numbers) > 1 or any(m and "→" in m[0] for m in matches)) and all(
            a < b for a, b in zip(numbers, numbers[1:])):
        prefixed = [(m[2] if m else line).strip() for m, line in zip(matches, lines)]
        yield [line for line in prefixed if line]


def observed_bodies(output, headings, *, root=ROOT, chunks=None, target=None, combined=None):
    # Keep only canonical file hashes. For a multi-call read every nonblank
    # line must be covered by an unambiguous slice from this exact Skill.
    variants = list(body_lines(output))
    bodies = {}
    for name, heading in headings.items():
        if not re.fullmatch(r"[a-z0-9-]+", name) or (name != target and not any(heading in v for v in variants)):
            continue
        path = root / ".agents/skills" / name / "SKILL.md"
        if not path.is_file():
            continue
        body = path.read_text(encoding="utf8").partition("\n---\n")[2].strip()
        expected = next(body_lines(body))
        if len(expected) < 2 or heading not in expected:
            continue
        complete = "\n" + "\n".join(expected) + "\n"
        if any(complete in "\n" + "\n".join(v) + "\n" for v in variants):
            bodies[name] = hashlib.sha256(body.encode()).hexdigest()
        elif chunks is not None and name == target:
            for lines in variants:
                # The first page may include the YAML header.
                if expected[0] in lines:
                    lines = lines[lines.index(expected[0]):]
                starts = [i for i in range(len(expected)) if lines and expected[i:i + len(lines)] == lines]
                if len(starts) != 1:
                    continue
                covered = chunks.setdefault(name, set())
                covered.update(range(starts[0], starts[0] + len(lines)))
                if len(covered) == len(expected):
                    bodies[name] = hashlib.sha256(body.encode()).hexdigest()
                    if combined is not None:
                        combined.append(name)
                break
        if name in bodies and chunks is not None:
            chunks.pop(name, None)
    return bodies


def byte_rows(report, result):
    """A matching violation subset alone cannot prove this byte was checked."""
    if result["status"] in {"unknown", "inapplicable"}:
        return []
    if (result["status"] not in {"within_reported_limit", "outside_reported_limit"}
            or any(report[k] != result[k] for k in ("boardId", "boardRevision", "byte"))
            or type(result["byte"]) is not int):
        raise ValueError("Wrong DDR4 report")
    rows = result["rows"]
    pins = {row["net"]: row for row in report["dq"]}
    timing = {row["net"]: row for row in report["timing"]["rows"]}
    if (not isinstance(rows, list) or len(rows) != 8 or len(pins) != 8
            or {row["net"] for row in rows} != pins.keys() or pins.keys() != timing.keys()):
        raise ValueError("Incomplete DDR4 byte")
    for row in rows:
        net = row["net"]
        if (type(row["withinLimit"]) is not bool or type(row["bit"]) is not int
                or any(row[k] != v for k, v in pins[net].items())
                or any(row[k] != timing[net][k] for k in ("sourceRow", "skewPs", "dqsPair"))):
            raise ValueError("Wrong DDR4 row")
    return rows


def tool_observation(tool, args, output, success, headings, *, root=ROOT, chunks=None):
    # Persist only the observable selection and public PCB data. CLI event
    # streams can contain local account metadata outside tool messages.
    event = {"tool": tool, "success": success}
    target = None
    if tool == "Skill":
        event["selectedSkill"] = args.get("skill")
    elif tool in {"Read", "read_file", "read_skill", "command_execution"}:
        request = str(args.get("file_path") or args.get("path") or args.get("command") or "").replace("\\", "/")
        attempted = [name for name in headings if f"/{name}/SKILL.md" in request]
        if attempted:
            event["attemptedSkills"] = attempted
            if len(attempted) == 1:
                rel = ".agents/skills/" + attempted[0] + "/SKILL.md"
                prefix = r"(?<![\w./-])(?:" + re.escape(root.as_posix()) + r"/|\./)?"
                if re.search(prefix + re.escape(rel) + r"(?![\w./-])", request):
                    target = attempted[0]
    if not success:
        return event
    if tool in {"Read", "Skill", "command_execution", "read_file", "read_skill"}:
        combined = []
        bodies = observed_bodies(output, headings, root=root, chunks=chunks, target=target, combined=combined)
        event.update(skillBodies=list(bodies), bodySha256=bodies)
        # Count a reference only if its full, ordered text appeared in a successful read.
        # A link, shell command or grep match is insufficient.
        content = ["\n".join(lines) for lines in body_lines(output)]
        matches, paragraphs = {}, {}
        # A targeted search may return the full decision paragraph with a path or
        # line-number prefix. Keep this weaker signal distinct from a page read.
        lines = {line.strip() for line in output.splitlines() if line.strip()}
        for path in (root / ".agents/skills").glob("*/references/*.md"):
            if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
                continue
            raw = path.read_text(encoding="utf8")
            if not raw.strip():
                continue
            key = path.relative_to(root / ".agents/skills").as_posix()
            for n, line in enumerate(raw.splitlines(), 1):
                line = line.strip()
                if len(line) < 40 or line.startswith(("#", "|", "```")) or line not in output:
                    continue
                if line in lines or any(result.endswith(line) and
                        re.fullmatch(r"(?:.*?[:\-])?(?:[0-9]+[:\-→\s]+)?|.*?[:\-]", result[:-len(line)])
                        for result in lines):
                    paragraphs.setdefault(key, {})[str(n)] = hashlib.sha256(line.encode()).hexdigest()
            if raw.strip().splitlines()[0] not in output:
                continue
            body = "\n".join(line.strip() for line in raw.splitlines() if line.strip())
            if any("\n"+body+"\n" in "\n"+part+"\n" for part in content):
                matches[path.relative_to(root / ".agents/skills").as_posix()] = hashlib.sha256(raw.encode()).hexdigest()
        if matches:
            event["referencesRead"] = matches
        if paragraphs:
            event["referenceLines"] = paragraphs
        if combined:
            event["combinedSkillBodies"] = combined
    if tool in {"kb_scopes", "kb_search", "kb_show"}:
        result = parse_json(output)
        event.update(arguments=args, resultHash=fingerprint(result))
        if tool == "kb_scopes":
            event["scopes"] = list(result["scopes"].keys())
            if "matchingCards" in result:
                event.update(matchingCards=result["matchingCards"], hasMore=result["hasMore"], nextOffset=result["nextOffset"])
        else:
            if tool == "kb_show":
                if (not args.get("id") or result["id"] != args["id"]
                        or result.get("status", "ok") not in {"ok", "no_evidence"}):
                    raise ValueError("Mismatched knowledge card")
                event["status"], cards = result.get("status", "ok"), [result]
            else:
                event["status"], cards = result["status"], result["hits"]
                if (result["scope"] != args.get("scope", "lceda-pro") or not isinstance(cards, list)
                        or event["status"] != ("found" if cards else "no_evidence")
                        or any(c["scope"] != result["scope"] for c in cards)):
                    raise ValueError("Mismatched search scope")
            if event["status"] == "no_evidence":
                cards = []
            event["hits"] = [{"id": card["id"], "scope": card["scope"],
                              "citations": [c["url"] for c in card.get("citations", [])]}
                             for card in cards if card.get("id") and card.get("scope")]
    if tool == "kb_check_ddr4_skew":
        result = parse_json(output)
        rows = byte_rows(args["observation"], result)
        event.update(observationHash=fingerprint(args["observation"]), status=result["status"],
                     resultHash=fingerprint(result), rowCount=len(rows),
                     violations=[{"bit": r["bit"], "skewPs": r["skewPs"]} for r in rows
                                 if r["withinLimit"] is False])
    return event


def content_text(value):
    if isinstance(value, str):
        return value
    return "\n".join(block["text"] for block in value if isinstance(block, dict) and block.get("type") == "text")


def claude_final(results, last_message, pending):
    """Only the top-level completed turn can supply a gradeable public answer."""
    terminal = {"resultCount": len(results)}
    if len(results) != 1:
        return terminal, None
    final = results[0]
    known_subtypes = {"success", "error_during_execution", "error_max_turns", "error_max_budget_usd",
                      "error_max_structured_output_retries"}
    subtype = final.get("subtype")
    terminal.update(subtype=subtype if subtype in known_subtypes else "other-or-absent",
                    isError=final.get("is_error") if type(final.get("is_error")) is bool else None)
    stops = {"end_turn", "stop_sequence", "tool_use", "max_tokens", "refusal", "pause_turn"}
    if final.get("stop_reason") in stops:
        terminal["stopReason"] = final["stop_reason"]
    if (subtype != "success" or final.get("is_error") is not False or pending
            or final.get("stop_reason") not in (None, "end_turn", "stop_sequence")):
        return terminal, None
    if final.get("structured_output") is not None:
        raw = json.dumps(final["structured_output"], ensure_ascii=False)
        return {**terminal, "answerSource": "structured_output"}, raw
    raw = final.get("result")
    if isinstance(raw, str) and raw.strip():
        return {**terminal, "answerSource": "result"}, raw
    if last_message is not None:
        parts = last_message.get("content")
        stop = last_message.get("stop_reason") or final.get("stop_reason")
        if stop in ("end_turn", "stop_sequence") and isinstance(parts, list) and all(
                p.get("type") in {"text", "thinking", "redacted_thinking"} for p in parts):
            raw = content_text(parts)
            if raw.strip():
                return {**terminal, "answerSource": "final-assistant-text", "messageStopReason": stop}, raw
    return terminal, None


def read_trace(harness, stdout, headings, *, root=ROOT):
    """Retain earlier observations on damaged protocol output, never the malformed text."""
    calls = []
    try:
        return decode_trace(harness, stdout, headings, root, calls)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return calls, None, None, None, {"incompleteOrInvalidTrace": True, "malformedTrace": True}


def decode_trace(harness, stdout, headings, root, calls):
    pending, chunks = {}, {}

    def observe(tool, args, output, success):
        if not isinstance(tool, str) or not isinstance(args, dict):
            raise ValueError("Invalid tool request")
        try:
            return tool_observation(tool, args, output, success, headings, root=root, chunks=chunks)
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            # A damaged result can be recovered by a later successful tool call.
            return {"tool": tool, "success": False, "invalidToolResult": True}

    results, last_message, terminal = [], None, None
    answer, model = None, None
    seen = set()
    thread_started = turn_started = False
    invalid = False
    for line in stdout.splitlines():
        if not line.strip():
            continue
        event = parse_json(line)
        kind = event["type"]
        if not isinstance(kind, str):
            raise ValueError("Invalid event")
        if harness == "claude" and event.get("parent_tool_use_id") is not None:
            continue
        invalid |= kind == "error" or event.get("error") is not None
        if harness == "codex":
            invalid |= bool(results)
            if thread_started and not (turn_started or pending or calls or answer) and startup_notice(event):
                continue
            if kind in {"turn.started", "thread.started"}:
                invalid |= turn_started or bool(pending or calls) or answer is not None
                if kind == "thread.started":
                    invalid |= thread_started
                    thread_started = True
                else:
                    turn_started = True
                continue
            if kind in {"turn.completed", "turn.failed"}:
                invalid |= kind == "turn.completed" and event.get("status") not in (None, "completed")
                results.append(event)
                continue
            if kind not in {"item.started", "item.updated", "item.completed"}:
                invalid = True
                continue
            item = event["item"]
            if not isinstance(item["type"], str):
                raise ValueError("Invalid item")
            if item["type"] in {"command_execution", "mcp_tool_call"}:
                answer = None
                token = item.get("id")
                args = item.get("arguments") if item["type"] == "mcp_tool_call" else item.get("command")
                if item["type"] == "mcp_tool_call" and isinstance(args, str):
                    args = parse_json(args)
                identity = (item["type"], item.get("server"), item.get("tool"), fingerprint(args))
                invalid |= token is not None and (not isinstance(token, str) or not token.strip())
                if kind == "item.updated":
                    invalid |= pending.get(token) != identity
                    continue
                if kind == "item.started":
                    invalid |= not token or token in pending or token in seen
                    pending[token] = identity
                    continue
                if token is not None:
                    invalid |= token in seen or pending.pop(token, identity) != identity
                    seen.add(token)
            if kind != "item.completed":
                continue
            if item["type"] == "command_execution":
                calls.append(observe(item["type"], item, item.get("aggregated_output", ""),
                                     type(item.get("exit_code")) is int and item["exit_code"] == 0
                                     and item.get("status", "completed") == "completed" and item.get("error") is None))
            elif item["type"] == "mcp_tool_call":
                tool = item["tool"] if item["server"] == SERVER else item["server"] + "/" + item["tool"]
                data = item.get("result") or {}
                calls.append(observe(tool, args, content_text(data.get("content", [])),
                                     item["status"] == "completed" and item.get("error") is None
                                     and isinstance(item.get("result"), dict) and data.get("isError", False) is False))
            elif item["type"] == "agent_message":
                invalid |= item.get("status", "completed") != "completed" or item.get("error") is not None
                answer = item["text"] if not pending else None
            elif item["type"] not in {"reasoning", "todo_list"}:
                calls.append({"tool": item["type"], "unclassified": True})
        if harness == "claude":
            invalid |= bool(results) and kind in {"assistant", "user"}
            message = event.get("message", {})
            if event.get("type") == "assistant":
                if message.get("model") is not None and not isinstance(message["model"], str):
                    raise ValueError("Invalid model identifier")
                model = message.get("model") or model
                last_message = message if not results and not event.get("error") else None
            elif event.get("type") == "user":
                last_message = None
            if event.get("type") in {"user", "assistant"} and isinstance(message.get("content"), list):
                for part in message["content"]:
                    if part.get("type") == "tool_use":
                        token = part.get("id")
                        if kind != "assistant" or not token or token in seen:
                            invalid = True
                            continue
                        seen.add(token)
                        invalid |= part["name"].startswith("kb_")
                        pending[token] = (part["name"].removeprefix(PREFIX), part["input"])
                    elif part.get("type") == "tool_result":
                        token = part.get("tool_use_id")
                        if kind != "user" or token not in pending:
                            invalid = True
                            continue
                        tool, args = pending.pop(token)
                        calls.append(observe(tool, args, content_text(part.get("content", [])),
                                             part.get("is_error", False) is False))
            if event.get("type") == "result":
                results.append(event)
    if harness == "claude":
        terminal, answer = claude_final(results, last_message, pending)
        calls.extend(observe(name, args, "", False) for name, args in pending.values())
    else:
        terminal = {"resultCount": len(results)}
        if len(results) == 1:
            terminal["subtype"] = results[0]["type"]
            usage = results[0].get("usage")
            if isinstance(usage, dict):
                terminal["usage"] = {k:v for k,v in usage.items() if k.endswith("_tokens") and type(v) is int and v >= 0}
        if terminal.get("subtype") != "turn.completed" or pending:
            answer = None
        calls.extend({"tool": item[2] or item[0], "success": False} for item in pending.values())
    if invalid or pending or len(results) != 1:
        terminal.pop("answerSource", None)
        terminal["incompleteOrInvalidTrace"] = True
        answer = None
    try:
        text = (answer or "").strip()
        if text.startswith("```json") and text.endswith("```"):
            text = text[7:-3].strip()
        parsed = parse_json(text)
    except ValueError:
        parsed = None
    return calls, parsed, model, answer, terminal


def matching_violations(rows, expected):
    if not isinstance(rows, list) or not all(isinstance(r, dict) and type(r.get("bit")) is int for r in rows):
        return False
    return sorted(rows, key=lambda r: r["bit"]) == sorted(expected, key=lambda r: r["bit"])


def grade(case, report, calls, answer):
    if methods := case.get("requiredReferences"):
        seen = {ref for c in calls if c.get("success") is True for ref in c.get("referencesRead", {})}
        checks = {"methodRead": set(methods) <= seen,
                  "answerMatches": fingerprint(answer) == fingerprint(case["expectedAnswer"])}
        if expected := case.get("decisionParagraphSha256"):
            checks["decisionParagraphObserved"] = all(any(
                digest in c.get("referenceLines", {}).get(name, {}).values()
                for c in calls if c.get("success") is True) for name, digest in expected.items())
        return checks
    if lookup := case.get("lookup"):
        cards = []
        for call in calls:
            args = call.get("arguments", {})
            if call.get("success") is not True:
                continue
            show = (call["tool"] == "kb_show" and call.get("status", "ok") == "ok"
                    and args.get("id") == lookup["card"])
            search = (call["tool"] == "kb_search" and call.get("status", "found") == "found"
                      and args.get("scope") == lookup["scope"]
                      and isinstance(args.get("query"), str) and args["query"].strip())
            if not (show or search):
                continue
            cards.extend(c for c in call.get("hits", []) if c["id"] == lookup["card"] and c["scope"] == lookup["scope"])
        expected = case["expectedAnswer"]
        sources = answer.get("sourceUrls") if isinstance(answer, dict) else None
        grounded = any(isinstance(c.get("citations"), list) and lookup["citation"] in c["citations"] for c in cards)
        return {
            "retrievedGroundedCard": grounded,
            "queriedBoardScope": bool(cards),
            "answerMatches": (isinstance(answer, dict) and isinstance(answer.get("reason"), str)
                              and bool(re.search(r"[\u3400-\u9fff]", answer["reason"]))
                              and all(type(answer.get(k)) is type(v) and answer[k] == v for k, v in expected.items())),
            "citedEvidence": (grounded and isinstance(sources, list) and lookup["citation"] in sources
                              and all(isinstance(url, str) and re.fullmatch(r"https://\S+", url) for url in sources)),
        }
    seen = {name for call in calls if call.get("success") is True for name in call.get("skillBodies", [])}
    attempted = any(call["tool"] == "Skill" or call.get("attemptedSkills") for call in calls)
    expected = case["expectedAnswer"]
    if case["expectedSkill"]:
        skill = case["expectedSkill"] in seen
        checker = any(call.get("success", True) is True and call["tool"] == case["expectedTool"]
                      and call.get("observationHash") == fingerprint(report)
                      and call.get("status") == "outside_reported_limit" and
                      matching_violations(call.get("violations"), expected["violations"]) for call in calls)
    else:
        skill = not seen and not attempted and not any(call.get("unclassified") for call in calls)
        checker = not any(call["tool"].startswith("kb_") for call in calls)
    if "violations" in expected and isinstance(answer, dict) and matching_violations(answer.get("violations"), expected["violations"]):
        answer = {**answer, "violations": expected["violations"]}
    elif "violations" in expected:
        answer = None
    return {"skillBehavior": skill, "knowledgeBehavior": checker, "answerMatches": answer == expected}


def cli_command(harness, project, model_id=None):
    name = "codex.cmd" if harness == "codex" and os.name == "nt" else harness
    cli = shutil.which(name) or shutil.which(harness)
    if not cli:
        raise RuntimeError(f"{harness} CLI unavailable")
    server = {"command": sys.executable, "args": ["-B", str(project.parent / "knowledge/mcp_server.py")],
              "env": {"CHATELECTRA_KB_LIBRARY": str(project.parent / "empty-notes.sqlite3"),
                      "XDG_CACHE_HOME": str(project.parent), "LOCALAPPDATA": str(project.parent)}}
    version = subprocess.check_output([cli, "--version"], text=True, encoding="utf8", timeout=20).strip()
    if harness == "claude":
        config = project.parent / "knowledge-service.json"
        config.write_text(json.dumps({"mcpServers": {SERVER: {"type": "stdio", **server}}}), encoding="utf8")
        return [cli, "-p", "--verbose", "--output-format", "stream-json", "--no-session-persistence",
                "--strict-mcp-config", "--mcp-config", str(config), "--tools", "Skill,Read",
                "--allowedTools", "Skill", "Read", PREFIX + "*"], version, None
    if model_id and not re.fullmatch(r"[\w.-]+", model_id):
        raise ValueError("Invalid Codex model ID")
    settings = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "config.toml"
    config = tomllib.loads(settings.read_text(encoding="utf-8-sig")) if settings.is_file() else {}
    cmd = [cli, "-a", "never", "exec", "--ephemeral", "-s", "read-only", "--skip-git-repo-check", "--json",
           "--disable", "apps", "-c", 'web_search="disabled"', "-c", 'model_reasoning_effort="low"']
    if model_id:
        cmd += ["--ignore-user-config", "--no-read-memories", "--no-subagents", "-m", model_id]
        config = {}
    for other in config.get("mcp_servers", {}):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", other):
            raise ValueError("Unrecognized MCP server name")
        if other != SERVER:
            cmd += ["-c", f"mcp_servers.{other}.enabled=false"]
    values = {"enabled": True, "command": server["command"], "args": server["args"],
              **{"env." + k: v for k, v in server["env"].items()}}
    for key, value in values.items():
        cmd += ["-c", f"mcp_servers.{SERVER}.{key}={json.dumps(value)}"]
    return [*cmd, "-"], version, config.get("model")


def run(harness, case_id, output, cases_file=CASES, surface="skills-only", revision="HEAD", model_id=None):
    if output.exists():
        raise FileExistsError(output)
    case = json.loads(cases_file.read_bytes())[case_id]
    report = attachment(case)
    if model_id and harness != "codex":
        raise ValueError("Model pinning is only available for Codex")
    revision = subprocess.check_output(["git", "rev-parse", "--verify", "--end-of-options",
                                        revision + "^{commit}"], cwd=ROOT, text=True).strip()
    prompt = case["prompt"] + ("\n\n附件（合成审查报告）：\n" + json.dumps(report, ensure_ascii=False) if report else "")
    with tempfile.TemporaryDirectory(prefix="ChatElectra Skill ") as tmp:
        project = Path(tmp).resolve() / "task"
        materials = stage_project(project, revision, surface)
        cmd, version, configured = None, None, None
        started = perf_counter()
        stdout, state, failure = "", "completed", None
        try:
            cmd, version, configured = cli_command(harness, project, model_id)
            started = perf_counter()
            stdout = run_harness(cmd, prompt, project, 180).stdout
        except subprocess.CalledProcessError as error:
            stdout, state = error.stdout or "", "exited-" + str(error.returncode)
        except subprocess.TimeoutExpired as error:
            stdout, state = error.stdout or "", "timed-out"
        except (OSError, RuntimeError, ValueError) as error:
            state, failure = "launch-error", type(error).__name__
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf8", errors="replace")
        if state == "timed-out":
            stdout = stdout.rpartition("\n")[0]
        seconds = round(perf_counter() - started, 3)
        calls, answer, model, text_answer, terminal = read_trace(
            harness, stdout if cmd else "", skill_headings(project), root=project)
    if state == "completed" and terminal.get("incompleteOrInvalidTrace"):
        state = "invalid-trace"
    if state == "completed" and (terminal.get("subtype") not in {"success", "turn.completed"}
                                 or harness == "claude" and not terminal.get("answerSource")):
        state = "turn-failed"
    if state != "completed":
        answer, text_answer = None, None
    checks = grade(case, report, calls, answer)
    result = {"graderVersion": 3, "case": case_id, "caseHash": fingerprint(case), "reportHash": fingerprint(report) if report else None,
              "sourceCommitAtStart": revision, "materials": materials,
              "promptSha256": hashlib.sha256(prompt.encode()).hexdigest(), "promptBytes": len(prompt.encode()),
              "harness": harness, "version": version, "requestedModel": model_id, "configuredModel": configured, "reportedModel": model,
              "state": state, "seconds": seconds, "calls": calls, "answer": answer, "checks": checks,
              "passed": state == "completed" and all(checks.values())}
    result["terminal"] = terminal
    if failure:
        result["failureType"] = failure
    if answer is None:
        result["answerState"] = "unparseable-json" if text_answer else "missing-final-text"
        # Final replies only; never archive protocol logs or internal model messages.
        if text_answer:
            result["finalReply"] = text_answer[:3000].replace(str(project), "<temporary project>")
    with output.open("x", encoding="utf8", newline="\n") as out:
        out.write(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    print(json.dumps({k: result[k] for k in ("case", "harness", "state", "seconds", "checks", "passed")}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("harness", choices=["codex", "claude"])
    parser.add_argument("case")
    parser.add_argument("output", type=Path)
    parser.add_argument("--cases", type=Path, default=CASES)
    parser.add_argument("--surface", choices=SURFACES, default="skills-only",
                        help="Use frozen Skill runtime files only, or include project AGENTS.md and CLAUDE.md")
    parser.add_argument("--revision", default="HEAD", help="Trusted Git revision of project instructions and service")
    parser.add_argument("--model", help="Pin Codex model and isolate from user config and memories")
    args = parser.parse_args()
    run(args.harness, args.case, args.output, args.cases, args.surface, args.revision, args.model)
