"""Run a real Harness with one bound, read-only Workbench image tool. Never activate another tab."""

import argparse
import base64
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

from model_process import codex_turn
from skill_discovery import claude_final


ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "evaluation/visible-board-reading/case.json"
TOOL = "capture_board_view"
SERVER = "chatelectra_workbench"


def reference(case, board):
    png = CASE.with_name("reference.png").read_bytes()
    digest = hashlib.sha256(png).hexdigest()
    if digest != case["referencePngSha256"]:
        raise ValueError("The reference PNG differs from the frozen case")
    return {"boardId": board, "mimeType": "image/png", "byteLength": len(png), "sha256": digest}


def verify_frame(meta, image, expected):
    """Verify actual bytes in native MCP or Claude's image envelope."""
    if (not isinstance(meta, dict) or any(meta.get(k) != v for k, v in expected.items())
            or meta.get("status") not in (None, "ok", "completed") or meta.get("ok", True) is not True
            or not isinstance(image, dict) or image.get("type") != "image"):
        raise ValueError("Wrong board or image metadata")
    source = image.get("source", image)
    if (not isinstance(source, dict) or ("source" in image and ("data" in image or source.get("type") != "base64"))
            or source.get("mimeType", source.get("media_type")) != "image/png"
            or not isinstance(source.get("data"), str)):
        raise ValueError("Missing PNG content")
    raw = base64.b64decode(source["data"], validate=True)
    if len(raw) != expected["byteLength"] or hashlib.sha256(raw).hexdigest() != expected["sha256"]:
        raise ValueError("Frame differs from the public reference")


def serve(binding):
    sys.path.insert(0, str(ROOT / "companion"))
    import workbench_mcp
    workbench_mcp.BINDING = json.loads(binding.read_bytes())
    workbench_mcp.BINDING["boards"] = {workbench_mcp.BINDING["boardId"]}
    workbench_mcp.TOOLS = [t for t in workbench_mcp.TOOLS if t["name"] == TOOL]
    target = {key: workbench_mcp.BINDING[key] for key in ("session", "boardId")}
    expected = reference(json.loads(CASE.read_bytes()), target["boardId"])
    dispatch = workbench_mcp.call_action

    def capture(name, args):
        # Check before forwarding anything to a model. A matching board ID
        # alone does not guarantee that the current viewport is public.
        if name != TOOL or args != target:
            raise ValueError("Outside the bound read-only case")
        try:
            data = dispatch(name, args)
            image = data["image"]
            verify_frame(data, image, expected)
            return {**{k: data[k] for k in expected},
                    "image": {k: image[k] for k in ("type", "mimeType", "data")}}
        except (KeyError, ValueError, TypeError, OSError, subprocess.SubprocessError):
            raise ValueError("Capture unavailable or outside the public reference frame") from None

    workbench_mcp.call_action = capture
    sys.stdin.reconfigure(encoding="utf8")
    sys.stdout.reconfigure(encoding="utf8")
    workbench_mcp.serve()


def harness_command(name, directory, binding):
    executable = shutil.which("codex.cmd" if os.name == "nt" and name == "codex" else name)
    if not executable:
        raise RuntimeError(f"Missing {name} CLI")
    server = {"command":sys.executable, "args":[str(Path(__file__).resolve()), "--serve", str(binding)]}
    if name == "claude":
        cfg = directory / "mcp.json"
        cfg.write_text(json.dumps({"mcpServers":{SERVER:server}}), encoding="utf8")
        return [executable, "-p", "--verbose", "--output-format", "stream-json", "--no-session-persistence",
                "--strict-mcp-config", "--mcp-config", str(cfg), "--tools", "", "--allowedTools", f"mcp__{SERVER}__{TOOL}"]
    path = Path(os.environ.get("CODEX_HOME", Path.home()/".codex"))/"config.toml"
    config = tomllib.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    cmd = [executable, "-a","never","exec","--ephemeral","-s","read-only","--skip-git-repo-check","--json",
           "--disable","apps","--disable","shell_tool","--disable","unified_exec","-c",'model_reasoning_effort="low"',
           "-c", 'web_search="disabled"', "-c", "skills.include_instructions=false"]
    for other in config.get("mcp_servers",{}):
        if not re.fullmatch(r"[A-Za-z0-9_-]+",other):
            raise ValueError("Unrecognized configured MCP name")
        if other != SERVER:
            cmd += ["-c", f"mcp_servers.{other}.enabled=false"]
    for key, value in {**server,"enabled":True,"enabled_tools":[TOOL]}.items():
        cmd += ["-c", f"mcp_servers.{SERVER}.{key}={json.dumps(value)}"]
    return [*cmd, "-"]


def image_reply(content, expected):
    if (not isinstance(content, list) or len(content) != 2 or not isinstance(content[0], dict)
            or content[0].get("type") != "text" or not isinstance(content[0].get("text"), str)):
        raise ValueError("Missing image and metadata")
    verify_frame(json.loads(content[0]["text"]), content[1], expected)


def model_trace(harness, events, target, expected):
    calls = []
    if harness == "codex":
        items, answer, _ = codex_turn(events, {(SERVER, TOOL)})
        for item in items:
            args = item["arguments"]
            if (json.loads(args) if isinstance(args, str) else args) != target:
                raise ValueError("Unbound capture")
            image_reply(item["result"].get("content"), expected)
            calls.append([SERVER, TOOL])
        return calls, answer, None

    model = assistant = None
    results, pending, seen = [], set(), set()
    for event in events:
        if (not isinstance(event, dict) or event.get("parent_tool_use_id") is not None
                or event.get("error") is not None or results):
            raise ValueError("Invalid or late Claude event")
        kind = event.get("type")
        if kind == "result":
            results.append(event)
            continue
        if kind in ("system", "rate_limit_event"):
            continue
        message = event.get("message")
        if (kind not in ("assistant", "user") or not isinstance(message, dict)
                or not isinstance(message.get("content"), list)
                or message.get("stop_reason") not in (None, "tool_use", "end_turn", "stop_sequence")):
            raise ValueError("Invalid or interrupted Claude message")
        assistant = message if kind == "assistant" else None
        if assistant and isinstance(message.get("model"), str) and message["model"].strip() not in ("", "unknown", "<synthetic>"):
            model = message["model"]
        for part in message["content"]:
            tag = part.get("type") if isinstance(part, dict) else None
            if tag in ("text", "thinking", "redacted_thinking"):
                continue
            if kind == "assistant" and tag == "tool_use":
                token = part.get("id")
                if (not isinstance(token, str) or not token or token in seen or part.get("input") != target
                        or part.get("name") != f"mcp__{SERVER}__{TOOL}"):
                    raise ValueError("Unbound or duplicate capture")
                seen.add(token)
                pending.add(token)
            elif kind == "user" and tag == "tool_result":
                token = part.get("tool_use_id")
                if not isinstance(token, str) or token not in pending or part.get("is_error", False) is not False:
                    raise ValueError("Unmatched or unsuccessful image response")
                image_reply(part.get("content"), expected)
                pending.remove(token)
                calls.append([SERVER, TOOL])
            else:
                raise ValueError("Unexpected Claude message content")
    _, answer = claude_final(results, assistant, pending)
    if not model or not answer:
        raise ValueError("Missing final Claude answer")
    return calls, answer, model


def workbench_trace(lines, target, expected):
    events = [json.loads(line) for line in lines if line.strip()]
    if not events or len(events) % 2:
        raise ValueError("Missing capture")
    frames = []
    for start, end in zip(events[::2], events[1::2]):
        if (not isinstance(start, dict) or not isinstance(end, dict)
                or start.get("tool") != TOOL or end.get("tool") != TOOL
                or start.get("event") != "started" or end.get("event") != "returned"
                or start.get("args") != target or end.get("args") != target
                or end.get("status") not in (None, "ok", "completed") or end.get("boardId") != target["boardId"]
                or end.get("imageSha256") != expected["sha256"] or end.get("imageBytes") != expected["byteLength"]):
            raise ValueError("Unmatched or incorrect capture")
        frames.append({"boardId": end["boardId"], "sha256": end["imageSha256"], "bytes": end["imageBytes"]})
    return frames


def audit(harness, session, board, output):
    if output.exists():
        raise FileExistsError(output)
    if harness not in ("codex", "claude") or not all(isinstance(s, str) and s.strip() for s in (session, board)):
        raise ValueError("Missing harness, session or board")
    case_bytes = CASE.read_bytes()
    case = json.loads(case_bytes)
    expected = reference(case, board)
    target = {"session": session, "boardId": board}
    prompt = case["prompt"] + "\n" + json.dumps(target)
    frames, model_calls, unexpected = [], [], []
    parsed = model = exit_code = None
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        trace = folder / "tool-log.jsonl"
        binding = folder / "binding.json"
        binding.write_text(json.dumps({**target, "traceFile": str(trace)}), encoding="utf8")
        cmd = harness_command(harness, folder, binding)
        version = subprocess.check_output([cmd[0], "--version"], encoding="utf8", timeout=10).strip()
        start = perf_counter()
        try:
            result = subprocess.run(cmd, input=prompt, cwd=folder, capture_output=True, encoding="utf8", timeout=240,
                                    env={**os.environ, "PYTHONIOENCODING":"utf8", "ENABLE_TOOL_SEARCH":"false"})
            exit_code = result.returncode
            events = (json.loads(line) for line in result.stdout.splitlines() if line.strip())
            model_calls, answer, model = model_trace(harness, events, target, expected)
        except subprocess.TimeoutExpired:
            unexpected.append("timeout")
        except (ValueError, KeyError, TypeError, OSError):
            unexpected.append("invalid-model-trace")
        else:
            try:
                payload = json.loads(answer.strip().removeprefix("```json").removesuffix("```").strip())
                if (isinstance(payload, dict) and payload.keys() == case["expected"].keys()
                        and all(v is None or (isinstance(v, str) and len(v) <= 128 and session.casefold() not in v.casefold())
                                for v in payload.values())):
                    parsed = payload
            except ValueError:
                pass  # A non-JSON answer is a grading failure, not a harness failure.
        seconds = round(perf_counter() - start, 3)
        try:
            frames = workbench_trace(trace.read_text(encoding="utf8").splitlines(), target, expected)
        except (ValueError, OSError):
            unexpected.append("invalid-workbench-trace")
    if session.casefold() in version.casefold() or (model and session.casefold() in model.casefold()):
        version, model = None, None
        unexpected.append("unsafe-harness-identity")
    report = {"harness": harness, "version": version, "reportedModel": model, "seconds": seconds,
              "caseSha256": hashlib.sha256(case_bytes).hexdigest(), "boardId": board, "processExit": exit_code,
              "modelToolCalls": model_calls, "unexpectedEvents": unexpected,
              "capturedFrames": frames, "sameReferenceFrame": bool(frames), "answer": parsed}
    report["passed"] = (exit_code == 0 and bool(frames) and not unexpected and len(model_calls) == len(frames)
                        and parsed == case["expected"])
    with output.open("x", encoding="utf8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(json.dumps(report, ensure_ascii=True))
    return report["passed"]


if __name__=="__main__":
    if len(sys.argv)==3 and sys.argv[1]=="--serve":
        serve(Path(sys.argv[2]))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("harness",choices=["codex","claude"])
        parser.add_argument("session")
        parser.add_argument("board")
        parser.add_argument("output",type=Path)
        args = parser.parse_args()
        sys.exit(0 if audit(args.harness,args.session,args.board,args.output) else 1)
