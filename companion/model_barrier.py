"""Choose the remaining action for a headless test board from live observations."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib

from model_barrier_claude import BarrierError, TURN_TIMEOUT_SECONDS, decide, public_decision

EVALUATION = str(Path(__file__).resolve().parents[1] / "evaluation")
if EVALUATION not in sys.path:
    sys.path.insert(0, EVALUATION)
from model_process import codex_turn


def decide_codex(observation):
    # This variant receives the measured certificate, never a live-session handle.
    prompt = """我是工程师，要求在这个板上接通指定普通网，保持所有锁铜，允许在这两个层之间打垂直过孔。
下面是从当前暂存副本读取的几何观测。根据两个端点、层和闭合边位置，决定下一步。
如果条件足以证明无解就恢复原板；如果只是搜索用完预算则应说明可用的重规划。
可选 action 值为 retry-within-scope、stop-and-restore、need-evidence。
给出 JSON 含 action、boardId、layers、blockerIds、basis。只能引用观测中的对象。
注意每层 witnesses 的四个原生 ID 由几何核验器逐边检查为同一矩形的四条完整锁定异网边。
""" + json.dumps({k: v for k, v in observation.items() if k != "session"}, ensure_ascii=False)
    command = shutil.which("codex.cmd" if os.name == "nt" else "codex") or shutil.which("codex")
    if not command:
        raise BarrierError("Codex CLI unavailable")
    config_path = Path(os.getenv("CODEX_HOME", Path.home()/".codex")) / "config.toml"
    config = tomllib.loads(config_path.read_text(encoding="utf-8-sig")) if config_path.exists() else {}
    args = [command, "-a", "never", "exec", "--ephemeral", "-s", "read-only", "--skip-git-repo-check", "--json",
            "--disable", "shell_tool", "--disable", "unified_exec", "--disable", "apps", "-c", 'model_reasoning_effort="low"',
            "-c", 'web_search="disabled"', "-c", "skills.include_instructions=false"]
    for key in config.get("mcp_servers", {}):
        if not re.fullmatch("[A-Za-z0-9_-]+", key):
            raise BarrierError("Unexpected server name")
        args += ["-c", f"mcp_servers.{key}.enabled=false"]
    with tempfile.TemporaryDirectory(prefix="chatelectra-barrier-") as directory:
        out = Path(directory) / "answer.json"
        process = subprocess.run([*args, "-o", str(out), "-"], input=prompt, cwd=out.parent, text=True,
                                 encoding="utf8", capture_output=True, timeout=TURN_TIMEOUT_SECONDS)
        if process.returncode:
            raise BarrierError(f"Codex CLI exited with status {process.returncode}")
        events = (json.loads(line) for line in process.stdout.splitlines() if line.strip())
        _, text, final = codex_turn(events, output=out)
    answer = json.loads(text.strip().removeprefix("```json").removesuffix("```").strip())
    return {"configuredModel": config.get("model"), **public_decision(answer, final.get("usage"), observation.get("session"))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observation", type=Path)
    parser.add_argument("--provider", choices=("codex", "claude"), default="codex")
    options = parser.parse_args()
    run = decide if options.provider == "claude" else decide_codex
    try:
        print(json.dumps(run(json.loads(options.observation.read_bytes())), ensure_ascii=True))
    except subprocess.TimeoutExpired:
        sys.exit(f"{options.provider} barrier decision timed out")
    except BarrierError as error:
        sys.exit(str(error))
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        sys.exit(f"{options.provider} barrier decision failed: invalid input, tool response or CLI process")
