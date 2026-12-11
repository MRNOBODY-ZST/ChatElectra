"""Choose one discrete candidate from the fixture controller's current observation."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib


def prompt_for(observation):
    skill = Path(__file__).resolve().parents[2] / ".agents/skills/place-interface-group/SKILL.md"
    return ("把 R1–R8 对齐对应接口通道，R.1 朝 MCU，其余器件和既有铜固定。你在控制一个真实有界 PCB 实验。"
            "选择下一次试布的整组串阻 X 偏移（mil）。根据观察和已试结果，从 remaining 中挑一个。第一次可探索名义位置。"
            "后续尝试优先利用实际违规位置，避免重复。宿主将实际移动、跑 DRC 和回报；不要自己估计通过。"
            '仅返回 JSON 对象 {"offsetMil":数值}。\nSkill 正文\n' + skill.read_text(encoding="utf8")
            + "\n当前观测\n" + json.dumps(observation, ensure_ascii=False))


def offset_from(answer, observation):
    if not isinstance(answer, dict) or type(answer.get("offsetMil")) is not int or answer["offsetMil"] not in observation["remaining"]:
        raise ValueError("Model chose an unavailable offset")
    return answer["offsetMil"]


def claude_decision(events, observation):
    model = None
    results = []
    for event in events:
        if event.get("type") == "assistant":
            message = event["message"]
            if message.get("model") and message["model"] != "<synthetic>":
                model = message["model"]
            if any(part.get("type") == "tool_use" and part.get("name") != "StructuredOutput"
                   for part in message.get("content", [])):
                raise ValueError("Model used a tool outside the discrete action channel")
        elif event.get("type") == "result":
            results.append(event)
    if (len(results) != 1 or results[0].get("subtype") != "success"
            or results[0].get("is_error") is not False or not model):
        raise ValueError("Claude did not complete an identified placement decision")
    final = results[0]
    answer = final.get("structured_output")
    source = "structured_output"
    if answer is None:
        source = "result"
        answer = json.loads((final.get("result") or "").strip().removeprefix("```json").removesuffix("```").strip())
    return {"provider":"claude", "reportedModel":model, "answerSource":source,
            "offsetMil":offset_from(answer, observation)}


def decide(observation, provider="codex"):
    prompt = prompt_for(observation)
    if provider == "claude":
        exe = shutil.which("claude") or shutil.which("claude.cmd")
        if not exe:
            raise RuntimeError("Claude Code CLI unavailable")
        version = subprocess.check_output([exe,"--version"], encoding="utf8", timeout=10).strip()
        schema = {"type":"object","properties":{"offsetMil":{"type":"integer","enum":observation["remaining"]}},
                  "required":["offsetMil"],"additionalProperties":False}
        with tempfile.TemporaryDirectory(prefix="ce-mcu-model-") as tmp:
            config = Path(tmp) / "empty-mcp.json"
            config.write_text('{"mcpServers":{}}', encoding="utf8")
            start = time.monotonic()
            run = subprocess.run([exe, "-p", "--output-format", "stream-json", "--verbose", "--no-session-persistence",
                                  "--strict-mcp-config","--mcp-config",str(config),"--tools","",
                                  "--json-schema",json.dumps(schema)], input=prompt, cwd=tmp, text=True,
                                 encoding="utf8", capture_output=True, timeout=120)
            if run.returncode:
                raise RuntimeError("Claude Code CLI returned " + str(run.returncode))
            choice = claude_decision([json.loads(line) for line in run.stdout.splitlines() if line.strip()], observation)
            return {**choice, "cli":version, "milliseconds":round((time.monotonic()-start)*1000)}
    if provider != "codex":
        raise ValueError("Unsupported placement Harness")
    config = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "config.toml"
    settings = tomllib.loads(config.read_text(encoding="utf-8-sig")) if config.is_file() else {}
    executable = shutil.which("codex.cmd" if os.name == "nt" else "codex") or shutil.which("codex")
    if not executable:
        raise RuntimeError("Codex CLI unavailable")
    args = [executable, "-a", "never", "exec", "--ephemeral", "-s", "read-only", "--skip-git-repo-check",
            "--json", "--disable", "shell_tool", "--disable", "unified_exec", "--disable", "apps",
            "-c", 'model_reasoning_effort="low"']
    for name in settings.get("mcp_servers", {}):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise ValueError("Unexpected MCP server name")
        args.extend(["-c", f"mcp_servers.{name}.enabled=false"])
    with tempfile.TemporaryDirectory(prefix="ce-mcu-model-") as tmp:
        out = Path(tmp) / "decision.json"
        start = time.monotonic()
        run = subprocess.run([*args, "-o", str(out), "-"], input=prompt, cwd=tmp, text=True,
                             encoding="utf8", capture_output=True, timeout=120)
        if run.returncode:
            raise RuntimeError("Codex CLI returned " + str(run.returncode))
        events = [json.loads(line) for line in run.stdout.splitlines()]
        if any(e.get("item", {}).get("type") in {"command_execution","file_change","mcp_tool_call"} for e in events):
            raise RuntimeError("Model used a tool outside the discrete action channel")
        answer = json.loads(out.read_text(encoding="utf8").strip().removeprefix("```json").removesuffix("```").strip())
        return {"provider":"codex", "offsetMil":offset_from(answer, observation),
                "configuredModel":settings.get("model"),"milliseconds":round((time.monotonic()-start)*1000),
                "usage":next((e.get("usage") for e in events if e.get("type")=="turn.completed"),None)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider",choices=("codex","claude"),default="codex")
    print(json.dumps(decide(json.load(sys.stdin),parser.parse_args().provider)))
