"""Opt-in Codex integration test using the real shipped knowledge MCP over stdio."""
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

from kb import DATA_DIR


PROMPT = """我手里的 USB 差分对已经核对为 ESP32-S3 原生接口，目标差分阻抗和容差是多少？
另一个板是 CP2102N 收发器，我能直接套用同一数值吗？请使用本次可用的 ChatElectra 知识工具检索，
给出原始资料的固定版本链接，并实际查询 cp2102n-usb 范围是否有证据。
仅输出 JSON，字段为 nominalOhm、tolerancePercent、sourceUrl、bridgeStatus（无证据填 no_evidence）。"""


def ask(prompt, timeout=150):
    command = shutil.which("codex.cmd" if os.name == "nt" else "codex") or shutil.which("codex")
    if not command:
        raise RuntimeError("Codex CLI unavailable")
    options = [command,"-a","never","exec","--ephemeral","-s","read-only","--skip-git-repo-check","--json",
               "--disable","shell_tool","--disable","unified_exec","--disable","apps","-c",'model_reasoning_effort="low"']
    config_file = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "config.toml"
    config = tomllib.loads(config_file.read_text(encoding="utf-8-sig")) if config_file.exists() else {}
    name = "chatelectra_knowledge"
    for other in config.get("mcp_servers", {}):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", other):
            raise ValueError("Unexpected MCP server name")
        if other != name:
            options += ["-c", f"mcp_servers.{other}.enabled=false"]
    for key, value in {"command":sys.executable,"args":[str(DATA_DIR / "mcp_server.py")],"enabled":True}.items():
        options += ["-c", f"mcp_servers.{name}.{key}={json.dumps(value)}"]
    version = subprocess.check_output([command, "--version"], text=True, encoding="utf-8").strip()
    with tempfile.TemporaryDirectory(prefix="chatelectra-kb-model-") as directory:
        output = Path(directory) / "answer.json"
        start = perf_counter()
        proc = subprocess.run([*options, "-o",str(output),"-"], cwd=directory, input=prompt, capture_output=True,
                              text=True, encoding="utf-8", timeout=timeout, check=True)
        seconds = round(perf_counter() - start, 2)
        items = [e["item"] for e in map(json.loads, proc.stdout.splitlines()) if e["type"] == "item.completed"]
        answer = json.loads(output.read_text(encoding="utf-8").strip().removeprefix("```json").removesuffix("```").strip())
    records = []
    for item in items:
        if item["type"] in ("command_execution", "file_change"):
            raise AssertionError("Unexpected tool")
        if item["type"] != "mcp_tool_call":
            continue
        assert item["server"] == name and item["status"] == "completed" and not item.get("error"), item.get("tool")
        args = item["arguments"]
        args = json.loads(args) if isinstance(args, str) else args
        tool_result = item.get("result", {})
        contents = tool_result.get("content", [])
        payload = json.loads(next(block["text"] for block in contents if block["type"] == "text"))
        ids = [card["id"] for card in payload.get("hits", [])]
        records.append({"tool":item["tool"], "arguments":args, "status":payload.get("status", "ok"), "hitIds":ids})
    return {"cli":version,"configuredModel":config.get("model"),"sessionSeconds":seconds,
            "prompt":prompt,"completedTools":records,"answer":answer}


def evaluate():
    run = ask(PROMPT)
    records, answer = run["completedTools"], run["answer"]
    assert any("esp32s3.usb-impedance" in record["hitIds"] or
               record["arguments"].get("id") == "esp32s3.usb-impedance" for record in records)
    assert any(record["arguments"].get("scope") == "cp2102n-usb" and record["status"] == "no_evidence" for record in records)
    assert (answer["nominalOhm"], answer["tolerancePercent"], answer["bridgeStatus"]) == (90, 10, "no_evidence")
    url = "https://github.com/espressif/esp-hardware-design-guidelines/blob/170d5a258999e94495d0f8eb1a2e41196adc8d5c/docs/en/pcb-layout-design.rst"
    assert answer["sourceUrl"].startswith(url + "#L") and "402" in answer["sourceUrl"]
    return {"ok":True, **run}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(evaluate(),indent=2,ensure_ascii=False))
