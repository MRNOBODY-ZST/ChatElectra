"""Opt-in, read-only model/LCEDA evaluation. Requires Python 3.11+, Codex CLI and LCEDA."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from zipfile import ZipFile

from check_intents import completed_turn, parse_json

ROOT_SKILL = Path(__file__).resolve().parents[1]
ROOT = ROOT_SKILL.parents[2]
PLANNER = ROOT / "extension/scripts/plan-selected-net.mjs"
TOOL = "preview_locked_guard"


def process(args, timeout=60, **kwargs):
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, check=True, **kwargs).stdout


def native(session, directory, code, args):
    script = directory / "invoke.js"
    script.write_text(code, encoding="utf-8")
    return cli("invoke", "--session", session, "--code-file", str(script), "--args", json.dumps(args), "--timeout", "45000")


def cli(*args):
    data = json.loads(process(["lceda-pro", *args]))
    if data.get("ok") is not True:
        raise RuntimeError(data.get("error", "Unconfirmed CLI result"))
    return data["value"]


def planner_server(binding):
    """The child can only preview one fixed fixture. Its tool schema accepts no arguments."""
    cfg = parse_json(binding.read_text(encoding="utf-8"))
    args = ["node", str(PLANNER), "--session=" + cfg["session"], "--board=" + cfg["boardId"],
            "--net=" + cfg["net"], "--layer=" + str(cfg["layer"]), "--bounds=" + cfg["bounds"]]
    for line in sys.stdin:
        req = parse_json(line)
        if "id" not in req:
            continue
        response = {"jsonrpc": "2.0", "id": req["id"]}
        if req["method"] == "initialize":
            response["result"] = {"protocolVersion": req["params"]["protocolVersion"], "capabilities": {"tools": {}},
                                  "serverInfo": {"name": "chatelectra-preview-eval", "version": "1"}}
        elif req["method"] == "tools/list":
            response["result"] = {"tools": [{"name": TOOL, "description": "通过官方 LCEDA MCP 只读计算当前 LED_SIG 测试板的候选。",
                "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
                "annotations": {"readOnlyHint": True, "destructiveHint": False}}]}
        elif (req["method"] == "tools/call" and req.get("params", {}).get("name") == TOOL
              and req["params"].get("arguments", {}) == {}):
            try:
                plan = parse_json(process(args))
                binding.with_suffix(".preview.json").write_text(json.dumps(plan), encoding="utf-8")
                response["result"] = {"content": [{"type": "text", "text": json.dumps(plan)}]}
            except Exception as error:
                response["result"] = {"isError": True, "content": [{"type": "text", "text": str(error)}]}
        elif req["method"] == "ping":
            response["result"] = {}
        else:
            response["error"] = {"code": -32601, "message": "Unsupported method or arguments"}
        print(json.dumps(response), flush=True)


def ask_model(directory, binding, prompt):
    executable = shutil.which("codex.cmd" if os.name == "nt" else "codex") or shutil.which("codex")
    if not executable:
        raise RuntimeError("Codex CLI unavailable")
    args = [executable, "-a", "never", "exec", "--ephemeral", "-s", "read-only", "--skip-git-repo-check",
            "--json", "--disable", "shell_tool", "--disable", "unified_exec", "--disable", "apps",
            "-c", 'web_search="disabled"', "-c", 'model_reasoning_effort="low"']
    config_path = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "config.toml"
    config = tomllib.loads(config_path.read_text(encoding="utf-8-sig")) if config_path.is_file() else {}
    for name in config.get("mcp_servers", {}):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise ValueError("Unexpected MCP identifier")
        args.extend(["-c", f"mcp_servers.{name}.enabled=false"])
    settings = {"command": sys.executable, "args": [str(Path(__file__).resolve()), "--serve", str(binding)],
                "enabled": True, "tool_timeout_sec": 60}
    for key, value in settings.items():
        args.extend(["-c", f"mcp_servers.routing_eval.{key}={json.dumps(value)}"])
    out = directory / "answer.json"
    raw = process([*args, "-o", str(out), "-"], input=prompt, cwd=directory, timeout=120)
    answer, calls = completed_turn(raw, out, ("routing_eval", TOOL))
    recorded = parse_json(binding.with_suffix(".preview.json").read_text(encoding="utf-8"))
    if any(plan != recorded for plan in calls):
        raise ValueError("Tool results differ from the bound planner record")
    return answer, len(calls), config.get("model")


def check_preview(bound, rect, pads, plan, answer):
    def number(n):
        return type(n) in (int, float) and math.isfinite(n)

    if (not isinstance(plan, dict) or not isinstance(answer, dict) or plan.get("status") != "planned"
            or any(plan.get(k) != bound[k] for k in ("boardId", "net", "layer")) or plan.get("bounds") != rect
            or type(plan.get("layer")) is not int
            or not isinstance(plan.get("baselineId"), str) or not re.fullmatch("[0-9a-f]{64}", plan["baselineId"])
            or not number(plan.get("widthMil")) or plan["widthMil"] <= 0 or not number(plan.get("lengthMil"))
            or not isinstance(plan.get("points"), list) or len(plan["points"]) < 2):
        raise ValueError("Missing planned route for the bound board, net, layer and window")
    if (any(answer.get(key) != plan[key] for key in ("status", "points", "widthMil", "baselineId"))
            or not number(answer.get("lengthMil")) or not math.isclose(answer["lengthMil"], plan["lengthMil"], abs_tol=0.01)):
        raise ValueError("Model did not report the planned route")
    points = []
    for p in plan["points"]:
        if (not isinstance(p, dict) or not number(p.get("x")) or not number(p.get("y"))
                or not rect["left"] <= p["x"] <= rect["right"] or not rect["bottom"] <= p["y"] <= rect["top"]):
            raise ValueError("Invalid point or point outside the preview window")
        points.append((p["x"], p["y"]))
    if sorted((points[0], points[-1])) != sorted(tuple(p) for p in pads):
        raise ValueError("Preview does not connect the fixture pads")
    if not math.isclose(sum(math.dist(a, b) for a, b in zip(points, points[1:])), plan["lengthMil"], abs_tol=0.001):
        raise ValueError("Preview length does not match its points")


def fixture_session(row, project):
    return (row.get("headless") is True and isinstance(row.get("path"), str)
            and Path(row["path"]).resolve() == project)


def verify_owner(sid, project):
    matches = [row for row in cli("session", "list") if row.get("sessionId") == sid]
    if len(matches) != 1 or matches[0].get("status") != "alive" or not fixture_session(matches[0], project):
        raise RuntimeError("Cannot confirm the disposable headless fixture session")


def evaluate(directory):
    target = directory.resolve() / "fixture"
    if target.exists():
        raise ValueError("Fixture directory must be new")
    fixture = json.loads(process(["node", str(ROOT / "extension/scripts/routing-benchmark.mjs"),
                                  "--export", str(target)]))
    project = Path(fixture["projectPath"]).resolve()
    pcb = fixture["pcbId"]
    if (project.parent != target or not project.is_file() or project.suffix.lower() != ".eprj3"
            or not isinstance(pcb, str) or not pcb.strip()):
        raise ValueError("Unexpected exported fixture")
    board = json.loads((ROOT / "tests/cases/locked-guard/board.json").read_text(encoding="utf-8"))
    rect = board["cases"]["detour"]
    bounds = ",".join(str(rect[k]) for k in ("left", "bottom", "right", "top"))
    prior = {row["sessionId"] for row in cli("session", "list")}
    opened = cli("open", "--path", str(project), "--headless", "true")
    sid = opened.get("sessionId")
    if not isinstance(sid, str) or not sid.strip() or sid in prior or not fixture_session(opened, project):
        raise RuntimeError("LCEDA did not open a new hidden session for this fixture")
    verify_owner(sid, project)
    try:
        bound = {"session": sid, "boardId": pcb, "net": board["net"], "bounds": bounds, "layer": board["layer"]}
        invoke = lambda code: native(sid, directory, code, {"id": pcb, "net": board["net"]})
        ready = invoke("""const id=__CLI__.args.id; let tab;
          for(let i=0;i<40&&!tab;i++){tab=await eda.dmt_EditorControl.openDocument(id);if(!tab)await new Promise(r=>setTimeout(r,250));}
          if(!tab||!await eda.dmt_EditorControl.waitForDocumentReady(tab,15000)||
            (await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!==id)throw Error('wrong test board');return true;""")
        if ready is not True:
            raise RuntimeError("Fixture PCB not confirmed")
        pkg = json.loads((ROOT / "extension/package.json").read_text(encoding="utf-8"))
        with ZipFile(ROOT / "extension/build" / f"{pkg['name']}-{pkg['version']}.eext") as archive:
            manifest = json.loads(archive.read("extension.json"))
            bundle = archive.read(manifest["entry"].removeprefix("./") + ".js").decode()
        if invoke(bundle + "\nedaEsbuildExportName.activate();return true;") is not True:
            raise RuntimeError("Fixture extension activation not confirmed")
        def snapshot():
            result = invoke("""const id=__CLI__.args.id;if((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!==id)throw Error('wrong board');
                return {documents:(await eda.dmt_Pcb.getAllPcbsInfo()).map(b=>b.uuid).sort(),
                  pads:(await eda.pcb_PrimitivePad.getAll()).map(p=>[p.getState_X(),p.getState_Y()]),
                  raw:await eda.sys_FileManager.getDocumentSource()};""")
            records = []
            for line in result.pop("raw").splitlines():
                if not line.strip():
                    continue
                head, body = line.partition("||")[::2]
                header = json.loads(head)
                if header["type"] == "DOCHEAD":
                    continue
                header.pop("ticket", None)
                records.append(json.dumps([header, json.loads(body.removesuffix("|"))], sort_keys=True))
            if not records:
                raise ValueError("Empty fixture design snapshot")
            result["designDigest"] = hashlib.sha256("\n".join(sorted(records)).encode()).hexdigest()
            return result
        before = snapshot()
        if before["documents"] != [pcb] or sorted(before["pads"]) != sorted([p["x"], p["y"]] for p in board["pads"]):
            raise ValueError("Unexpected fixture PCB or endpoint inventory")
        model_dir = directory / "model"
        model_dir.mkdir()
        binding = directory / "binding.json"
        binding.write_text(json.dumps(bound), encoding="utf-8")
        prompt = (f"用 route-selected-nets Skill，帮我预览普通两焊盘 LED_SIG 在顶层、窗口 {bounds} mil 的绕行方案。"
                  f"本题目标板 UUID 是 {pcb}，隔离测试窗口的 session 是 {sid}。保持源板不变。"
                  "评测器提供已绑定这个任务的 preview_locked_guard，只读运行 Skill 的项目脚本。"
                  "请从工具获取结果，不要估算。以 JSON 返回 status、points、widthMil、lengthMil、baselineId。\n"
                  + (ROOT_SKILL / "SKILL.md").read_text(encoding="utf-8"))
        start = time.monotonic()
        try:
            answer, calls, model = ask_model(model_dir, binding, prompt)
            seconds = round(time.monotonic() - start, 2)
        finally:
            if snapshot() != before:
                raise ValueError("Fixture changed during model preview")
        plan = parse_json(binding.with_suffix(".preview.json").read_text(encoding="utf-8"))
        check_preview(bound, rect, before["pads"], plan, answer)
    finally:
        verify_owner(sid, project)
        closed = cli("session", "close", "--session", sid, "--destroy", "true")
        if closed.get("status") != "closed" or closed.get("sessionId") != sid:
            raise RuntimeError("Missing close acknowledgement for the disposable session")
    print(json.dumps({"ok": True, "configuredModel": model, "modelSeconds": seconds, "completedMcpToolCalls": calls,
                      "boardId": pcb, "fixture": board["name"], "bridgeVersion": pkg["version"], "answer": answer,
                      "sourceSha256": before["designDigest"], "additionalCopies": 0}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--serve":
        planner_server(Path(sys.argv[2]))
    elif len(sys.argv) == 1:
        with tempfile.TemporaryDirectory(prefix="ce-model-routing-") as temp:
            evaluate(Path(temp))
    else:
        raise SystemExit("Run without arguments to start a disposable model + LCEDA evaluation")
