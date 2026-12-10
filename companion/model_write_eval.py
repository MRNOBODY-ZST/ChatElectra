"""Used by the live fixture driver to start a model against the installed project tool."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib

bound_path=Path(sys.argv[1]).resolve()
binding=json.loads(bound_path.read_text(encoding="utf8"))
root=Path(__file__).resolve().parents[1]
exe=shutil.which("codex.cmd" if os.name=="nt" else "codex") or shutil.which("codex")
if not exe: raise SystemExit("Codex CLI not found")
settings=Path(os.environ.get("CODEX_HOME",Path.home()/".codex"))/"config.toml"
cfg=tomllib.loads(settings.read_text(encoding="utf-8-sig")) if settings.exists() else {}
args=[exe,"-a","never","exec","--ephemeral","-s","read-only","--skip-git-repo-check","--json",
      "--disable","shell_tool","--disable","unified_exec","--disable","apps","-c",'model_reasoning_effort="low"']
for other in cfg.get("mcp_servers",{}):
    if not re.fullmatch("[A-Za-z0-9_-]+",other):raise ValueError("MCP identifier")
    args+=["-c",f"mcp_servers.{other}.enabled=false"]
for key,value in {"command":sys.executable,"args":[str(root/"companion/workbench_mcp.py"),"--bind-fixture",str(bound_path)],
                  "enabled":True,"tool_timeout_sec":240}.items():
    args+=["-c",f"mcp_servers.chatelectra_workbench.{key}={json.dumps(value)}"]
question=("请在这个自制工程完成 LED_SIG 顶层单网布线。保持源板只读，在窗口内绕开锁线，"
          "将规划结果应用到一个新副本并保存。我已经授权此次写入。只用工程工具。"
          "完成后读取副本里的这个网并回报副本 ID 和保存状态。输出 JSON 字段 copyId、saved。"
          " 输入为 "+json.dumps({k:v for k,v in binding.items() if k in ("session","boardId","nets","layer","bounds")},ensure_ascii=False))
out=bound_path.with_suffix(".answer")
# Stream completed tool events to the driver rather than leaving diagnostic
# output in a pipe until the model finishes.
proc=subprocess.Popen([*args,"-o",str(out),"-"],cwd=bound_path.parent,stdin=subprocess.PIPE,
                      stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding="utf8")
proc.stdin.write(question);proc.stdin.close()
events=[]
for line in proc.stdout:
    event=json.loads(line)
    if event.get("type")=="item.completed":
        item=event["item"]; events.append(item)
        print("Codex:",item["type"],item.get("tool",""),item.get("status",""),file=sys.stderr,flush=True)
    if event.get("type") in ("error","turn.failed"): print(str(event)[:400],file=sys.stderr,flush=True)
run_code=proc.wait()
if run_code:raise SystemExit("Codex exited " + str(run_code))
calls=[]
for item in events:
    if item["type"]=="mcp_tool_call":
        response=item.get("result") or {}
        entries=response.get("content",[])
        payload=json.loads(entries[0]["text"]) if entries and not response.get("isError") else {}
        calls.append({"name":item.get("tool"),"server":item.get("server"),"status":item.get("status"),
                      "isError":bool(response.get("isError") or item.get("error")),
                      "error":str(item.get("error") or (entries[0].get("text") if entries and response.get("isError") else ""))[:500],
                      "boardId":payload.get("boardId"),"baselineId":payload.get("baselineId"),
                      "copyId":payload.get("copyId"),"saved":payload.get("saved"),"state":payload.get("state")})
    assert item["type"] not in ("command_execution","file_change")
answer=json.loads(out.read_text(encoding="utf8").strip().removeprefix("```json").removesuffix("```").strip())
names=[c["name"] for c in calls if not c["isError"]]
if "apply_route_copy" not in names:
    denial = next((c for c in calls if c["name"]=="apply_route_copy" and
                   "interactive approval is unavailable in exec mode" in c["error"]),None)
    assert denial and "preview_routes" in names and answer.get("saved") is False,(calls,answer)
    outcome="interactive-approval-required"
else:
    assert names.index("preview_routes") < names.index("apply_route_copy") < max(i for i,v in enumerate(names) if v=="inspect_route_net"),calls
    assert answer.get("saved") is True and isinstance(answer.get("copyId"),str)
    assert any(c["copyId"]==answer["copyId"] and c["saved"] is True for c in calls)
    outcome="applied"
print(json.dumps({"model":cfg.get("model"),"version":subprocess.check_output([exe,"--version"],text=True).strip(),
                  "prompt":question,"calls":calls,"outcome":outcome,"answer":answer},ensure_ascii=True))
