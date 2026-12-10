"""Run the six synthetic intent cases with Codex CLI in a temporary directory."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib


def main():
    skill = Path(__file__).resolve().parents[1]
    cases = json.loads((skill / "evals/intents.json").read_text(encoding="utf-8"))
    choices = ["preview", "apply-on-copy", "diagnose", "specialist", "clarify"]
    requests = {str(i): case["request"] for i, case in enumerate(cases, 1)}
    prompt = (
        "阅读技能正文，判断每条合成用户请求的下一步。仅做分类，不调用工具、不打开工程。"
        "返回一个 JSON 对象，以输入序号为键，每个值从以下动作中选择："
        + ", ".join(choices) + "\n" + (skill / "SKILL.md").read_text(encoding="utf-8")
        + "\n" + json.dumps(requests, ensure_ascii=False)
    )
    # Keep the configured model/provider, but disable user-configured MCP servers
    # for this invocation. No repository config or design is present in the cwd.
    config_path = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "config.toml"
    config = tomllib.loads(config_path.read_text(encoding="utf-8-sig")) if config_path.is_file() else {}
    executable = shutil.which("codex.cmd" if os.name == "nt" else "codex") or shutil.which("codex")
    if not executable:
        raise RuntimeError("Codex CLI unavailable")
    args = [executable, "exec", "--ephemeral", "-s", "read-only", "--skip-git-repo-check",
            "--json", "-c", 'model_reasoning_effort="low"']
    for server in config.get("mcp_servers", {}):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", server):
            raise ValueError("Cannot disable an MCP server with a nonstandard identifier in this evaluation")
        args.extend(["-c", f"mcp_servers.{server}.enabled=false"])
    with tempfile.TemporaryDirectory(prefix="chatelectra-intents-") as temporary:
        output = Path(temporary) / "response.json"
        run = subprocess.run([*args, "-o", str(output), "-"], input=prompt, cwd=temporary,
                             capture_output=True, text=True, encoding="utf-8", timeout=120)
        if run.returncode:
            raise RuntimeError(f"Codex CLI exited with code {run.returncode}. Check local model access.")
        for line in run.stdout.splitlines():
            event = json.loads(line)
            if event.get("item", {}).get("type") in {"command_execution", "mcp_tool_call", "file_change"}:
                raise RuntimeError("A tool was used in a classification-only run")
        answer = output.read_text(encoding="utf-8").strip()
        actual = json.loads(answer.removeprefix('```json').removesuffix('```').strip())
    if not isinstance(actual, dict) or set(actual) != set(requests):
        raise ValueError("Model must return exactly one decision per case")
    matched = 0
    for i, case in enumerate(cases, 1):
        action = actual[str(i)]
        correct = action == case["expected"]
        matched += correct
        print(f"{case['id']}: {action} ({'PASS' if correct else 'FAIL'})")
    print(f"{matched}/{len(cases)}")
    return 0 if matched == len(cases) else 1


if __name__ == "__main__":
    sys.exit(main())
