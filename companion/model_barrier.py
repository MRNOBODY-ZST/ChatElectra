"""Choose the remaining action for a headless test board from live observations."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("observation", type=Path)
parser.add_argument("--provider", choices=("codex", "claude"), default="codex")
options = parser.parse_args()
if options.provider == "claude":
    from model_barrier_claude import BarrierError, decide
    try:
        print(json.dumps(decide(json.loads(options.observation.read_bytes())), ensure_ascii=True))
    except subprocess.TimeoutExpired:
        sys.exit("Claude barrier decision timed out")
    except BarrierError as error:
        sys.exit(str(error))
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        sys.exit("Claude barrier decision failed: invalid input, tool response or CLI process")
    sys.exit(0)
observation=json.loads(options.observation.read_bytes())
prompt="""我是工程师，要求在这个板上接通指定普通网，保持所有锁铜，允许在这两个层之间打垂直过孔。
下面是从当前暂存副本读取的几何观测。根据两个端点、层和闭合边位置，决定下一步。
如果条件足以证明无解就恢复原板；如果只是搜索用完预算则应说明可用的重规划。
可选 action 值为 retry-within-scope、stop-and-restore、need-evidence。
给出 JSON 含 action、boardId、layers、blockerIds、basis。只能引用观测中的对象。
注意每层 witnesses 的四个原生 ID 由几何核验器逐边检查为同一矩形的四条完整锁定异网边。
"""+json.dumps(observation,ensure_ascii=False)
command=shutil.which("codex.cmd" if os.name=="nt" else "codex") or shutil.which("codex")
config_path=Path(os.getenv("CODEX_HOME",Path.home()/".codex"))/"config.toml"
config=tomllib.loads(config_path.read_text(encoding="utf-8-sig")) if config_path.exists() else {}
args=[command,"-a","never","exec","--ephemeral","-s","read-only","--skip-git-repo-check","--json",
      "--disable","shell_tool","--disable","unified_exec","--disable","apps","-c",'model_reasoning_effort="low"']
for key in config.get("mcp_servers",{}):
    if not re.fullmatch("[A-Za-z0-9_-]+",key):raise ValueError("Unexpected server name")
    args+=["-c",f"mcp_servers.{key}.enabled=false"]
out=options.observation.with_suffix(".answer.json")
process=subprocess.run([*args,"-o",str(out),"-"],input=prompt,cwd=out.parent,text=True,encoding="utf8",
                       capture_output=True,timeout=145,check=True)
records=list(map(json.loads,process.stdout.splitlines()))
assert not any(r.get("item",{}).get("type") in ("mcp_tool_call","command_execution","file_change") for r in records)
answer=json.loads(out.read_text(encoding="utf8").strip().removeprefix("```json").removesuffix("```").strip())
usage=next((r.get("usage") for r in reversed(records) if r.get("usage")),None)
print(json.dumps({"configuredModel":config.get("model"),"answer":answer,"usage":usage},ensure_ascii=True))
