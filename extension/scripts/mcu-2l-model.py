"""Choose one discrete candidate from the fixture controller's current observation."""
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


def decide(observation):
    skill = Path(__file__).resolve().parents[2] / ".agents/skills/place-interface-group/SKILL.md"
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
    prompt = ("把 R1–R8 对齐对应接口通道，R.1 朝 MCU，其余器件和既有铜固定。你在控制一个真实有界 PCB 实验。"
              "选择下一次试布的整组串阻 X 偏移（mil）。根据观察和已试结果，从 remaining 中挑一个。第一次可探索名义位置。"
              "后续尝试优先利用实际违规位置，避免重复。宿主将实际移动、跑 DRC 和回报；不要自己估计通过。"
              '仅返回 JSON 对象 {"offsetMil":数值}。\nSkill 正文\n' + skill.read_text(encoding="utf8")
              + "\n当前观测\n" + json.dumps(observation, ensure_ascii=False))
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
        value = answer.get("offsetMil")
        if type(value) is not int or value not in observation["remaining"]:
            raise ValueError("Model chose an unavailable offset")
        return {"offsetMil":value,"configuredModel":settings.get("model"),"milliseconds":round((time.monotonic()-start)*1000),
                "usage":next((e.get("usage") for e in events if e.get("type")=="turn.completed"),None)}


if __name__ == "__main__":
    print(json.dumps(decide(json.load(sys.stdin))))
