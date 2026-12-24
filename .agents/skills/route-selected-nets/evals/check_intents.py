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


def parse_json(text):
    """Keep the standalone Skill evaluators strict without requiring the repository harness."""
    def unique(pairs):
        data = dict(pairs)
        if len(data) != len(pairs):
            raise ValueError("Duplicate field")
        return data

    data = json.loads(text, object_pairs_hook=unique)
    json.dumps(data, allow_nan=False, ensure_ascii=False).encode()
    return data


def completed_turn(stdout, output, preview=None):
    """Accept one finished Codex turn, with only explicitly authorized empty-argument tool calls."""
    started = done = False
    pending, finished, calls = set(), set(), []
    final = None
    for line in stdout.splitlines():
        if not line.strip():
            continue
        event = parse_json(line)
        kind = event["type"]
        if done or kind in ("error", "turn.failed") or event.get("error") is not None:
            raise ValueError("Failed or extraneous Codex event")
        if kind == "turn.started":
            if started:
                raise ValueError("Multiple Codex turns")
            started = True
        elif kind == "turn.completed":
            if event.get("status") not in (None, "completed"):
                raise ValueError("Contradictory Codex turn status")
            done = True
        elif kind in ("item.started", "item.updated", "item.completed"):
            item = event["item"]
            expected = "completed" if kind == "item.completed" else "in_progress"
            if item.get("error") is not None or item.get("status") not in (None, expected):
                raise ValueError("Failed Codex item")
            if item["type"] == "agent_message" and kind == "item.completed":
                final = item.get("text") if not pending else None
            elif item["type"] == "mcp_tool_call" and preview is not None:
                final = None
                key = item.get("id")
                args = item.get("arguments")
                if isinstance(args, str):
                    args = parse_json(args)
                if (not isinstance(key, str) or not key or key in finished or args != {}
                        or (item.get("server"), item.get("tool")) != preview):
                    raise ValueError("Unexpected or duplicate preview call")
                if kind == "item.completed":
                    result = item.get("result") or {}
                    content = result.get("content", [])
                    if (item.get("status") != "completed" or result.get("isError", False) is not False
                            or len(content) != 1 or content[0].get("type") != "text"):
                        raise ValueError("Missing successful preview result")
                    calls.append(parse_json(content[0]["text"]))
                    pending.discard(key)
                    finished.add(key)
                elif kind == "item.started" and key not in pending:
                    pending.add(key)
                elif kind != "item.updated" or key not in pending:
                    raise ValueError("Invalid preview call sequence")
            elif item["type"] not in ("reasoning", "agent_message", "todo_list"):
                raise ValueError("Unauthorized action in model evaluation")
        elif kind != "thread.started":
            raise ValueError("Unexpected Codex event")
    if not done or pending or (preview and not calls) or not isinstance(final, str):
        raise ValueError("Incomplete Codex turn, answer or tool call")
    if final.strip() != output.read_text(encoding="utf-8").strip():
        raise ValueError("Final message and output file differ")
    return parse_json(final.strip().removeprefix('```json').removesuffix('```').strip()), calls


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
    args = [executable, "-a", "never", "exec", "--ephemeral", "-s", "read-only", "--skip-git-repo-check",
            "--json", "--disable", "shell_tool", "--disable", "unified_exec", "--disable", "apps",
            "-c", 'web_search="disabled"', "-c", 'model_reasoning_effort="low"']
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
        actual, _ = completed_turn(run.stdout, output)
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
