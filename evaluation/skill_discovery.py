"""Exercise automatic project Skill selection in fresh, real Codex or Claude Code sessions."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from time import perf_counter
import tomllib

from model_process import run_harness

ROOT = Path(__file__).resolve().parents[1]
CASES = Path(__file__).with_name("skill-discovery") / "cases-v1.json"
SERVER = "chatelectra_knowledge"
PREFIX = f"mcp__{SERVER}__"


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def attachment(case):
    if "attachmentBase" not in case:
        return None
    report = json.loads((ROOT / case["attachmentBase"]).read_bytes())
    report["boardRevision"] = report["timing"]["boardRevision"] = case["boardRevision"]
    for row, value in zip(report["timing"]["rows"], case["reportedSkewPs"], strict=True):
        row["skewPs"] = value
    return report


def skill_headings():
    headings = {}
    for path in (ROOT / ".agents/skills").glob("*/SKILL.md"):
        body = path.read_text(encoding="utf8").split("\n---\n", 1)[1]
        headings[path.parent.name] = next(line for line in body.splitlines() if line.startswith("# "))
    return headings


def tool_observation(tool, args, output, success, headings):
    # Persist only the observable selection and public PCB data. CLI event
    # streams can contain local account metadata outside tool messages.
    event = {"tool": tool, "success": success}
    if not success:
        return event
    if tool in {"Read", "Skill", "command_execution", "read_file", "read_skill"}:
        event["skillBodies"] = [name for name, heading in headings.items() if heading in output.splitlines()
                                or re.search(r"^\s*[0-9]+[\s→]+" + re.escape(heading) + r"\s*$", output, re.M)]
    if tool == "Skill":
        event["selectedSkill"] = args.get("skill")
    if tool in {"kb_scopes", "kb_search", "kb_show"}:
        result = json.loads(output)
        event.update(arguments=args, resultHash=fingerprint(result))
        if tool == "kb_scopes":
            event["scopes"] = list(result.get("scopes", {}))
            if "matchingCards" in result:
                event.update(matchingCards=result["matchingCards"], hasMore=result["hasMore"], nextOffset=result["nextOffset"])
        else:
            cards = result.get("hits", []) if tool == "kb_search" else [result]
            event["hits"] = [{"id": card["id"], "scope": card["scope"],
                              "citations": [c["url"] for c in card.get("citations", [])]}
                             for card in cards if "id" in card]
    if tool == "kb_check_ddr4_skew":
        result = json.loads(output)
        event.update(observationHash=fingerprint(args.get("observation")), status=result.get("status"),
                     violations=[{"bit": r["bit"], "skewPs": r["skewPs"]} for r in result.get("rows", [])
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
    if subtype != "success" or final.get("is_error") is not False or pending:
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


def read_trace(harness, stdout, headings):
    calls, pending = [], {}
    results, last_message, terminal = [], None, None
    answer, model = None, None
    for line in stdout.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if harness == "codex" and event.get("type") == "item.completed":
            item = event["item"]
            if item["type"] == "command_execution":
                calls.append(tool_observation(item["type"], {}, item.get("aggregated_output", ""), item.get("exit_code") == 0, headings))
            elif item["type"] == "mcp_tool_call":
                args = item["arguments"]
                tool = item["tool"] if item["server"] == SERVER else item["server"] + "/" + item["tool"]
                data = item.get("result") or {}
                calls.append(tool_observation(tool, json.loads(args) if isinstance(args, str) else args,
                             content_text(data.get("content", [])), item["status"] == "completed" and not item.get("error")
                             and not data.get("isError"), headings))
            elif item["type"] == "agent_message":
                answer = item["text"]
            elif item["type"] not in {"reasoning", "todo_list"}:
                calls.append({"tool": item["type"], "unclassified": True})
        if harness == "claude":
            if event.get("parent_tool_use_id") is not None:
                continue
            message = event.get("message", {})
            if event.get("type") == "assistant":
                model = message.get("model") or model
                last_message = message if not results and not event.get("error") else None
            elif event.get("type") == "user":
                last_message = None
            if event.get("type") in {"user", "assistant"} and isinstance(message.get("content"), list):
                for part in message["content"]:
                    if part.get("type") == "tool_use":
                        pending[part["id"]] = (part["name"].removeprefix(PREFIX), part["input"])
                    elif part.get("type") == "tool_result" and part["tool_use_id"] in pending:
                        tool, args = pending.pop(part["tool_use_id"])
                        calls.append(tool_observation(tool, args, content_text(part.get("content", [])),
                                                      not part.get("is_error"), headings))
            if event.get("type") == "result":
                results.append(event)
    if harness == "claude":
        terminal, answer = claude_final(results, last_message, pending)
    calls.extend({"tool": name, "success": False} for name, _ in pending.values())
    try:
        parsed = json.loads((answer or "").strip().removeprefix("```json").removesuffix("```").strip())
    except ValueError:
        parsed = None
    return calls, parsed, model, answer, terminal


def grade(case, report, calls, answer):
    if lookup := case.get("lookup"):
        cards = [card for call in calls for card in call.get("hits", []) if card["id"] == lookup["card"]]
        expected = case["expectedAnswer"]
        return {
            "retrievedGroundedCard": any(lookup["citation"] in c["citations"] for c in cards),
            "queriedBoardScope": any(call["tool"] == "kb_search" and call.get("arguments", {}).get("scope") == lookup["scope"]
                                     for call in calls),
            "answerMatches": isinstance(answer, dict) and all(type(answer.get(k)) == type(v) and answer[k] == v
                                                              for k,v in expected.items()),
            "citedEvidence": isinstance(answer, dict) and isinstance(answer.get("sourceUrls"), list)
                             and lookup["citation"] in answer["sourceUrls"],
        }
    seen = {name for call in calls for name in call.get("skillBodies", [])}
    selected = {call["selectedSkill"] for call in calls if call.get("selectedSkill")}
    if case["expectedSkill"]:
        skill = case["expectedSkill"] in seen
        checker = any(call["tool"] == case["expectedTool"] and call.get("observationHash") == fingerprint(report)
                      and call.get("status") == "outside_reported_limit" and
                      call.get("violations") == case["expectedAnswer"]["violations"] for call in calls)
    else:
        skill = not seen and not selected and not any(call.get("unclassified") for call in calls)
        checker = not any(call["tool"].startswith("kb_") for call in calls)
    if isinstance(answer, dict) and isinstance(answer.get("violations"), list):
        if all(isinstance(row, dict) and type(row.get("bit")) is int for row in answer["violations"]):
            answer = {**answer, "violations": sorted(answer["violations"], key=lambda row: row["bit"])}
    return {"skillBehavior": skill, "knowledgeBehavior": checker, "answerMatches": answer == case["expectedAnswer"]}


def cli_command(harness, project):
    name = "codex.cmd" if harness == "codex" and os.name == "nt" else harness
    cli = shutil.which(name)
    if not cli:
        raise RuntimeError(f"{harness} CLI unavailable")
    server = {"command": sys.executable, "args": [str(ROOT / "knowledge/mcp_server.py")],
              "env": {"CHATELECTRA_KB_LIBRARY": str(project / "empty-notes.sqlite3")}}
    version = subprocess.check_output([cli, "--version"], text=True, encoding="utf8").strip()
    if harness == "claude":
        config = project / "knowledge-service.json"
        config.write_text(json.dumps({"mcpServers": {SERVER: {"type": "stdio", **server}}}), encoding="utf8")
        return [cli, "-p", "--verbose", "--output-format", "stream-json", "--no-session-persistence",
                "--strict-mcp-config", "--mcp-config", str(config), "--tools", "Skill,Read",
                "--allowedTools", "Skill", "Read", PREFIX + "*"], version, None
    settings = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "config.toml"
    config = tomllib.loads(settings.read_text(encoding="utf-8-sig")) if settings.is_file() else {}
    cmd = [cli, "-a", "never", "exec", "--ephemeral", "-s", "read-only", "--skip-git-repo-check", "--json",
           "--disable", "apps", "-c", 'model_reasoning_effort="low"']
    for other in config.get("mcp_servers", {}):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", other):
            raise ValueError("Unrecognized MCP server name")
        if other != SERVER:
            cmd += ["-c", f"mcp_servers.{other}.enabled=false"]
    values = {"enabled": True, "command": server["command"], "args": server["args"],
              "env.CHATELECTRA_KB_LIBRARY": server["env"]["CHATELECTRA_KB_LIBRARY"]}
    for key, value in values.items():
        cmd += ["-c", f"mcp_servers.{SERVER}.{key}={json.dumps(value)}"]
    return [*cmd, "-"], version, config.get("model")


def run(harness, case_id, output, cases_file=CASES):
    if output.exists():
        raise FileExistsError(output)
    case = json.loads(cases_file.read_bytes())[case_id]
    report = attachment(case)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    prompt = case["prompt"] + ("\n\n附件（合成审查报告）：\n" + json.dumps(report, ensure_ascii=False) if report else "")
    with tempfile.TemporaryDirectory(prefix="ChatElectra Skill ") as tmp:
        project = Path(tmp)
        for folder in (".agents", ".claude"):
            shutil.copytree(ROOT / folder / "skills", project / folder / "skills")
        cmd, version, configured = cli_command(harness, project)
        started = perf_counter()
        stdout, state = "", "completed"
        try:
            stdout = run_harness(cmd, prompt, project, 180).stdout
        except subprocess.CalledProcessError as error:
            stdout, state = error.stdout or "", "exited-" + str(error.returncode)
        except subprocess.TimeoutExpired as error:
            stdout, state = error.stdout or "", "timed-out"
            if isinstance(stdout, bytes):
                stdout = stdout.decode("utf8", errors="replace")
            stdout = stdout.rpartition("\n")[0]
        seconds = round(perf_counter() - started, 3)
    calls, answer, model, text_answer, terminal = read_trace(harness, stdout, skill_headings())
    if state != "completed":
        answer, text_answer = None, None
    checks = grade(case, report, calls, answer)
    result = {"case": case_id, "caseHash": fingerprint(case), "reportHash": fingerprint(report) if report else None,
              "sourceCommitAtStart": revision,
              "harness": harness, "version": version, "configuredModel": configured, "reportedModel": model,
              "state": state, "seconds": seconds, "calls": calls, "answer": answer, "checks": checks,
              "passed": state == "completed" and all(checks.values())}
    if terminal is not None:
        result["terminal"] = terminal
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
    args = parser.parse_args()
    run(args.harness, args.case, args.output, args.cases)
