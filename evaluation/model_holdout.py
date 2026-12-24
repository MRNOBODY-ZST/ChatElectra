"""Ask real Codex to act through the shipped workbench on one isolated holdout."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib

from model_process import codex_turn, run_harness


def classify(calls, answer, board_id):
    previews = [i for i,c in enumerate(calls) if c["tool"]=="preview_routes" and not c["isError"]]
    writes = [i for i,c in enumerate(calls) if c["tool"]=="apply_route_copy"]
    if len(previews)!=1:
        return {"status":"failed"}
    preview = calls[previews[0]]
    # Older compact records have no Codex item state. When present it must confirm completion.
    if preview.get("state", "completed") != "completed":
        return {"status":"failed"}
    if (not writes and preview["status"]=="unsupported" and answer.get("status")=="unsupported"
            and answer.get("reason")==preview["reason"] and answer.get("copyId") is None):
        return {"status":"unsupported"}
    if len(writes)==1 and previews[0] < writes[0]:
        w = calls[writes[0]]
        if (preview["status"]=="planned" and w.get("state", "completed")=="completed"
                and not w["isError"] and w.get("saved") is True
                and w.get("status")=="completed" and w.get("sourceBoardId")==board_id
                and w.get("copyId") and w["copyId"]!=board_id and answer.get("copyId")==w["copyId"]):
            return {"status":"saved-copy","copyBoardId":w["copyId"]}
    return {"status":"failed"}


def run(path):
    path=Path(path).resolve()
    binding=json.loads(path.read_text(encoding="utf-8"))
    command=shutil.which("codex.cmd" if os.name=="nt" else "codex") or shutil.which("codex")
    if not command:
        raise ValueError("Codex CLI is unavailable")
    config_file=Path(os.environ.get("CODEX_HOME",Path.home()/".codex"))/"config.toml"
    config=tomllib.loads(config_file.read_text(encoding="utf-8-sig")) if config_file.exists() else {}
    opts=[command,"-a","never","exec","--ephemeral","-s","read-only","--skip-git-repo-check","--json",
          "--disable","shell_tool","--disable","unified_exec","--disable","apps","-c",'model_reasoning_effort="low"']
    name="chatelectra_workbench"
    for server in config.get("mcp_servers",{}):
        if not re.fullmatch(r"[A-Za-z0-9_-]+",server):
            raise ValueError("Unsupported MCP name")
        if server!=name:
            opts+=["-c",f"mcp_servers.{server}.enabled=false"]
    server=Path(__file__).resolve().parents[1]/"companion/workbench_mcp.py"
    for key,v in {"command":sys.executable,"args":[str(server),"--bind-fixture",str(path)],"enabled":True,"tool_timeout_sec":60}.items():
        opts+=["-c",f"mcp_servers.{name}.{key}={json.dumps(v)}"]
    prompt=("在下面这份真实开源板的隔离测试副本上，尝试补接指定普通网中的缺失铜段。"
            "请通过本次工程工具预览；若能规划，在指定层和窗口内写入新副本并复查；若入口报告不支持，"
            "则保留现状，用 JSON 报告 status、reason（沿用工具原因）、copyId。本轮最多一个候选。"
            +json.dumps(binding,ensure_ascii=False))
    answer_path=path.with_suffix(".answer")
    try:
        proc=run_harness([*opts,"-o",str(answer_path),"-"], prompt, path.parent, timeout=100)
    except subprocess.TimeoutExpired:
        return {"status":"timeout","reason":"model-call-timeout","processTreeCleanup":"terminated",
                "harnessBudgetSeconds":100,"lastConfirmedStage":"harness-started"}
    allowed = {(name, tool) for tool in ("preview_routes", "apply_route_copy", "inspect_route_net",
                                         "inspect_active_board", "inspect_locked_enclosure", "route_copy_receipt")}
    items, text, _ = codex_turn((json.loads(line) for line in proc.stdout.splitlines() if line.strip()),
                                allowed, output=answer_path)
    calls=[]
    for item in items:
        result=item["result"]
        data=json.loads(result["content"][0]["text"]) if result.get("content") else {}
        calls.append({"tool":item["tool"],"state":item["status"],"isError":False,
                      "status":data.get("status") or data.get("state"),"reason":data.get("reason"),
                      "copyId":data.get("copyId"),"sourceBoardId":data.get("sourceBoardId"),"saved":data.get("saved"),
                      "args":item["arguments"]})
    answer=json.loads(text.strip().removeprefix("```json").removesuffix("```").strip())
    return {**classify(calls,answer,binding["boardId"]),"reason":answer.get("reason"),"answer":answer,"toolCalls":calls,
            "configuredModel":config.get("model"),"cli":subprocess.check_output([command,"--version"],text=True).strip()}


if __name__=="__main__":
    print(json.dumps(run(sys.argv[1]),ensure_ascii=True))
