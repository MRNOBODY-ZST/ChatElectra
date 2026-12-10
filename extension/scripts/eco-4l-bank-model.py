"""Resolve a Chinese placement instruction against a live PCB using a read-only Codex workbench tool."""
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

ROOT = Path(__file__).resolve().parents[2]
NAME = "chatelectra_workbench"
TOOL = "inspect_placement_group"
QUESTIONS = {
    "north-east": "台架北面的夹具调整了出口。请以源板为准，把 UART 的 RACK 端向右 40 mil、向上 110 mil 平移，同步移动两只 330 Ω 串阻。",
    "south-east": "条件变了，台架的出线口现在在南面。请从同一块原始板重新取值，把 UART 的 RACK 端和两个串阻向右 40 mil、向下 110 mil 平移。"
}


def decide(session, board_id, direction, feedback=""):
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


if __name__ == "__main__":
    print(json.dumps(decide(*sys.argv[1:]),ensure_ascii=True))
