"""Run a real Harness with one bound, read-only Workbench image tool. Never activate another tab."""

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

from skill_discovery import claude_final


ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "evaluation/visible-board-reading/case.json"
TOOL = "capture_board_view"
SERVER = "chatelectra_workbench"


def serve(binding):
    sys.path.insert(0, str(ROOT / "companion"))
    import workbench_mcp
    workbench_mcp.BINDING = json.loads(binding.read_bytes())
    workbench_mcp.BINDING["boards"] = {workbench_mcp.BINDING["boardId"]}
    workbench_mcp.TOOLS = [t for t in workbench_mcp.TOOLS if t["name"] == TOOL]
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
           "--disable","apps","--disable","shell_tool","--disable","unified_exec","-c",'model_reasoning_effort="low"']
    for other in config.get("mcp_servers",{}):
        if not re.fullmatch(r"[A-Za-z0-9_-]+",other):
            raise ValueError("Unrecognized configured MCP name")
        if other != SERVER:
            cmd += ["-c", f"mcp_servers.{other}.enabled=false"]
    for key, value in {**server,"enabled":True,"enabled_tools":[TOOL]}.items():
        cmd += ["-c", f"mcp_servers.{SERVER}.{key}={json.dumps(value)}"]
    return [*cmd, "-"]


def audit(harness, session, board, output):
    if output.exists():
        raise FileExistsError(output)
    case = json.loads(CASE.read_bytes())
    target = {"session":session, "boardId":board}
    prompt = case["prompt"] + "\n" + json.dumps(target)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        trace = folder / "tool-log.jsonl"
        binding = folder / "binding.json"
        binding.write_text(json.dumps({**target,"traceFile":str(trace)}),encoding="utf8")
        cmd = harness_command(harness, folder, binding)
        version = subprocess.check_output([cmd[0],"--version"],encoding="utf8").strip()
        start = perf_counter()
        result = subprocess.run(cmd,input=prompt,cwd=folder,capture_output=True,encoding="utf8",timeout=240,
                                env={**os.environ,"PYTHONIOENCODING":"utf8","ENABLE_TOOL_SEARCH":"false"})
        seconds = round(perf_counter()-start,3)
        calls = [json.loads(line) for line in trace.read_text(encoding="utf8").splitlines()] if trace.exists() else []
    answer, model, assistant, results, unexpected, model_calls = None, None, None, [], [], []
    for line in result.stdout.splitlines():
        event = json.loads(line)
        if harness == "codex" and event.get("type") == "item.completed":
            item = event["item"]
            if item["type"] == "agent_message":
                answer = item["text"]
            elif item["type"] == "mcp_tool_call":
                model_calls.append([item.get("server"),item.get("tool")])
            elif item["type"] not in ("reasoning","todo_list"):
                unexpected.append(item["type"])
        if harness == "claude" and event.get("parent_tool_use_id") is None:
            if event.get("type") == "assistant":
                assistant = event["message"]
                model = assistant.get("model") or model
                for part in assistant.get("content",[]):
                    if part.get("type") == "tool_use":
                        model_calls.append([SERVER,TOOL] if part.get("name")==f"mcp__{SERVER}__{TOOL}" else [None,part.get("name")])
            elif event.get("type") == "result":
                results.append(event)
    if harness == "claude":
        _, answer = claude_final(results,assistant,{})
    try:
        parsed = json.loads((answer or "").strip().removeprefix("```json").removesuffix("```").strip())
    except ValueError:
        parsed = None
    returned = [c for c in calls if c["event"]=="returned"]
    same = bool(returned) and all(c["args"]==target and c.get("imageSha256")==case["referencePngSha256"] for c in returned)
    report = {"harness":harness,"version":version,"reportedModel":model,"seconds":seconds,
              "caseSha256":hashlib.sha256(CASE.read_bytes()).hexdigest(),"boardId":board,"processExit":result.returncode,
              "modelToolCalls":model_calls,"unexpectedEvents":unexpected,
              "capturedFrames":[{"boardId":c["boardId"],"sha256":c["imageSha256"],"bytes":c["imageBytes"]} for c in returned],
              "sameReferenceFrame":same,"answer":parsed}
    report["passed"] = (result.returncode==0 and same and parsed==case["expected"] and not unexpected
                        and model_calls==[[SERVER,TOOL]]*len(returned))
    with output.open("x",encoding="utf8") as f:
        json.dump(report,f,ensure_ascii=False,indent=2)
        f.write("\n")
    print(json.dumps(report,ensure_ascii=True))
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
