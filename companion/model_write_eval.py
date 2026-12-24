"""Used by the live fixture driver to start a model against the installed project tool."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib

import write_receipts

EVALUATION = str(Path(__file__).resolve().parents[1] / "evaluation")
if EVALUATION not in sys.path:
    sys.path.insert(0, EVALUATION)
from model_process import codex_turn


def plan_args(args):
    return {"gridMil": 10, "maxStates": 20000, "copyScope": "pcb-only",
            **{k: v for k, v in args.items() if k not in ("baselineId", "requestId")}}


def planned(binding, args, data):
    plan = plan_args(args)
    target = {"session": binding["session"], "boardId": binding["boardId"], "nets": binding["nets"],
              "layer": binding["layer"], "bounds": binding["bounds"], "copyScope": binding.get("copyScope", "pcb-only")}
    baseline = data.get("baselineId")
    return (set(args) <= target.keys() | {"gridMil", "maxStates"}
            and all(plan.get(k) == v for k, v in target.items())
            and data.get("status") == "planned" and data.get("net") == binding["nets"][0]
            and all(data.get(k) == plan[k] for k in ("boardId", "layer", "bounds"))
            and all(data.get(k, plan[k]) == plan[k] for k in ("gridMil", "maxStates", "copyScope"))
            and isinstance(baseline, str) and re.fullmatch("[a-f0-9]{64}", baseline) is not None)


def inspected(binding, copy_id, args, data):
    # The locked-guard fixture fits in one page. A trailing page alone proves nothing.
    net = binding["nets"][0]
    geometry, rats = data.get("geometry"), data.get("ratlines")
    return (args == {"session": binding["session"], "boardId": copy_id, "net": net}
            and data.get("boardId") == copy_id and data.get("net") == net and data.get("unit") == "mil"
            and data.get("ratlineCalculation") == "active"
            and isinstance(rats, dict) and rats.get("items") == [] and rats.get("hasMore") is False
            and isinstance(geometry, dict) and geometry.get("hasMore") is False
            and isinstance(geometry.get("items"), list)
            and any(isinstance(p, dict) and p.get("type") == "Line" and p.get("net") == net
                    and p.get("layerId") == binding["layer"] for p in geometry["items"]))


def classify(events, binding, answer):
    if not isinstance(answer, dict):
        raise ValueError("Expected a model answer object")
    calls, previews = [], {}
    request = copy_id = None
    read = denied = False
    for item in events:
        if item["type"] in ("command_execution", "file_change"):
            raise ValueError("Unexpected tool")
        if item["type"] != "mcp_tool_call":
            continue
        if item.get("server") != "chatelectra_workbench":
            raise ValueError("Unexpected MCP server")
        name = item.get("tool")
        args = item.get("arguments", {})
        if isinstance(args, str):
            args = json.loads(args)
        response = item.get("result") or {}
        if not isinstance(response, dict):
            raise ValueError("Malformed MCP result")
        entries = response.get("content", [])
        failed = (item.get("status") != "completed" or response.get("isError", False) is not False
                  or item.get("error") is not None or not entries)
        data = json.loads(entries[0]["text"]) if entries and not failed else {}
        if not isinstance(args, dict) or not isinstance(data, dict):
            raise ValueError("Expected structured MCP arguments and reply")
        error = str(item.get("error") or (entries[0].get("text") if entries and response.get("isError") else ""))[:500]
        calls.append({"name": name, "server": item["server"], "status": item.get("status"),
                      "isError": failed, "error": error, "boardId": data.get("boardId"),
                      "baselineId": data.get("baselineId"), "copyId": data.get("copyId"),
                      "saved": data.get("saved"), "state": data.get("state")})
        if name == "preview_routes" and planned(binding, args, data):
            previews[data["baselineId"]] = plan_args(args)
        elif name == "apply_route_copy":
            baseline, plan = args.get("baselineId"), plan_args(args)
            if (not write_receipts.named(args.get("requestId")) or not isinstance(baseline, str)
                    or previews.get(baseline) != plan):
                raise ValueError("Write did not follow a matching planned preview")
            identity = (args["requestId"], baseline, plan)
            if request is not None and request != identity:
                raise ValueError("Multiple write requests for the same fixture")
            request = identity
            if (item.get("status") == "failed" and item.get("result") is None
                    and "interactive approval is unavailable in exec mode" in error):
                denied = True
            elif (failed or not write_receipts.completed(data, args)
                  or (copy_id is not None and copy_id != data["copyId"])):
                raise ValueError("Unconfirmed write or mismatched copy")
            else:
                copy_id = data["copyId"]
        elif name == "inspect_route_net" and copy_id and inspected(binding, copy_id, args, data):
            read = True
        elif failed:
            raise ValueError("Unsuccessful fixture call")
    if denied and not copy_id and answer.get("saved") is False and answer.get("copyId") is None:
        return calls, "interactive-approval-required"
    if read and not denied and answer.get("saved") is True and answer.get("copyId") == copy_id:
        return calls, "applied"
    raise ValueError("Missing copy inspection or inconsistent model answer")


def main():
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
        if not line.strip():
            continue
        try:
            event=json.loads(line)
        except ValueError:
            event=None  # Drain the child before rejecting a broken event stream.
        events.append(event)
        if not isinstance(event,dict):
            continue
        if event.get("type")=="item.completed" and isinstance(event.get("item"),dict):
            item=event["item"]
            print("Codex:",item.get("type"),item.get("tool",""),item.get("status",""),file=sys.stderr,flush=True)
        if event.get("type") in ("error","turn.failed"): print(event["type"],file=sys.stderr,flush=True)
    run_code=proc.wait()
    if run_code:raise SystemExit("Codex exited " + str(run_code))
    allowed = {("chatelectra_workbench", tool) for tool in (
        "preview_routes", "apply_route_copy", "inspect_route_net", "inspect_active_board",
        "inspect_locked_enclosure", "route_copy_receipt")}
    items, text, _ = codex_turn(events, allowed, output=out, allow_failed=True)
    answer=json.loads(text.strip().removeprefix("```json").removesuffix("```").strip())
    calls, outcome = classify(items, binding, answer)
    print(json.dumps({"model":cfg.get("model"),"version":subprocess.check_output([exe,"--version"],text=True).strip(),
                      "prompt":question,"calls":calls,"outcome":outcome,"answer":answer},ensure_ascii=True))


if __name__ == "__main__":
    main()
