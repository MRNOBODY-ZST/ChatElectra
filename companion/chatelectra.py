"""Run and replay ChatElectra's real LCEDA fixture checks. Python 3.11+."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
CASES = {
    "locked-guard": ("routing-benchmark.mjs", "tests/cases/locked-guard/board.json", True),
    "shared-corridor": ("multi-net-benchmark.mjs", "tests/cases/shared-corridor/board.json", True),
    "blocked-channel": ("blocked-channel.mjs", "tests/cases/blocked-channel/board.json", False),
    "mcu-2l": ("mcu-2l-check.mjs", "tests/cases/mcu-2l/board.json", True),
    "eco-4l": ("eco-4l.mjs", "tests/cases/eco-4l/contract.json", False),
    "eco-4l-bank": ("eco-4l-bank.mjs", "tests/cases/eco-4l/bank/contract.json", False),
}


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def controller_sources(root):
    """Raw checkout bytes in the directories used by the case and model controllers."""
    patterns = ("companion/*.py", "evaluation/model_process.py", "extension/scripts/*.mjs", "extension/scripts/*.py",
                ".agents/skills/*/scripts/*.mjs", ".agents/skills/*/scripts/*.py",
                "extension/package.json", "extension/package-lock.json")
    return {path.relative_to(root).as_posix(): digest(path.read_bytes())
            for pattern in patterns for path in sorted(root.glob(pattern)) if path.is_file()}


def checkout_at_launch(root):
    try:
        head = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "HEAD"],
                              capture_output=True, check=True).stdout.decode("ascii").strip()
        status = subprocess.run(["git", "-C", str(root), "status", "--porcelain=v1", "-z",
                                 "--untracked-files=normal"], capture_output=True, check=True)
        return head, not bool(status.stdout)
    except (OSError, subprocess.CalledProcessError):
        return None, None


def compare_controller_sources(recorded, current):
    ensure(isinstance(recorded, dict) and recorded, "This run did not record controller source hashes")
    differences = sorted(path for path in recorded.keys() | current.keys()
                         if recorded.get(path) != current.get(path))
    ensure(not differences, "Controller source bytes differ: " + ", ".join(differences))
    return len(recorded)


def default_runs():
    data = os.environ.get("LOCALAPPDATA") if os.name == "nt" else os.environ.get("XDG_STATE_HOME")
    return Path(data or Path.home() / ".local/state") / "ChatElectra" / "runs"


def journal(directory):
    db = sqlite3.connect(directory / "runs.sqlite3", timeout=20)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, fixture TEXT NOT NULL,
        status TEXT NOT NULL, started TEXT NOT NULL, finished TEXT, report_hash TEXT, reason TEXT)""")
    return db


def ensure(condition, message):
    if not condition:
        raise ValueError(message)


def bank_file_hashes(work):
    # Enumerate generated files independently of the archived list of paths.
    return {path.relative_to(work).as_posix(): digest(path.read_bytes())
            for folder in ("output", "reopened") for path in sorted((work / folder).rglob("*"))
            if path.is_file()}


def verify_bank_decision(work, variant, source_id, targets, harness="codex"):
    decision = variant["modelDecision"]
    saved = json.loads((work / "output" / ("model-" + variant["alternate"]["name"] + ".json")).read_bytes())
    ensure(decision == saved and decision["seconds"] > 0 and decision["cli"], "ECO model evidence differs")
    ensure(decision.get("provider", "codex") == harness, "ECO model provider differs")
    if harness == "claude":
        model = decision.get("reportedModel")
        ensure(isinstance(model, str) and model.strip() and model not in ("unknown", "<synthetic>")
               and decision.get("answerSource") in ("structured_output", "result"),
               "Claude model identity or structured answer missing")
    reads = decision["reads"]
    ensure(reads and all(r["tool"] == "inspect_placement_group" and r["observation"]["boardId"] == source_id
                         and r["observation"]["unit"] == "mil" for r in reads), "ECO model inspection was not bound to source")
    components = {c["ref"]: c for read in reads for c in read["observation"]["components"]}
    ensure(set(components) == {"J1", "J2", "R1", "R2"}, "incomplete model inspection")
    if harness == "claude":
        ensure(len(reads) == 1 and len(reads[0]["requestedRefs"]) == 4
               and [c["ref"] for c in reads[0]["observation"]["components"]] == reads[0]["requestedRefs"],
               "Claude did not read the four requested references together")
        ensure({c["ref"] for c in components.values() if c["locked"]} == {"J1"}
               and all(len(c["pins"]) == 2 and {p["number"] for p in c["pins"]} == {"1", "2"} for c in components.values())
               and {p["net"] for c in components.values() for p in c["pins"]} == targets, "ECO pad readback differs")
    answer = decision["answer"]
    ensure(answer["boardId"] == source_id and set(answer["nets"]) == targets
           and set(answer["nets"]) == {p["net"] for p in variant["replacement"]["paths"]}, "model target nets differ")
    moves = answer["moves"]
    ensure({m["ref"] for m in moves} == {"J2", "R1", "R2"} and len(moves) == 3
           and all(m["id"] == components[m["ref"]]["id"] for m in moves), "model target components differ")
    ensure([{k: m[k] for k in ("id", "x", "y", "rotation")} for m in moves] == variant["moves"],
           "executed coordinates differ from model output")
    deltas = variant["alternate"]
    for move in moves:
        source = components[move["ref"]]
        ensure((move["x"], move["y"], move["rotation"]) ==
               (source["x"] + deltas["dx"], source["y"] + deltas["dy"], source["rotation"]),
               "ECO action differs from observed component pose and requested direction")


def verify_bank(work, planned, receipt, model, harness="codex"):
    ensure(receipt["files"] == bank_file_hashes(work), "saved ECO project or evidence digest differs")
    ensure(receipt["model"] is model and receipt.get("harness", "codex") == harness, "ECO run mode differs")
    for folder in (work / "output", work / "reopened"):
        ensure(len(list(folder.glob("*.eprj3"))) == 1 and len(list((folder / "pcb").glob("*.epcb2"))) == 5
               and len(list((folder / "sch").rglob("*.esch2"))) == 1, "incomplete saved ECO project")
    verify_bank_reports(work, planned, model, harness)


def verify_bank_reports(work, planned, model, harness="codex"):
    host = json.loads((work / "output/bank-report.json").read_bytes())
    reopened = json.loads((work / "reopened/reopen-report.json").read_bytes())
    schematic = json.loads((work / "output/schematic-readback.json").read_bytes())
    expected_counts = (44, 88, 43)
    ensure(host["fixture"] == planned["title"] and (host["partCount"], host["terminalCount"], host["netCount"]) == expected_counts,
           "four-layer bank inventory differs")
    ensure(len(schematic["sch"]) == len({part["uid"] for part in schematic["sch"]}) == expected_counts[0]
           and sum(len(part["pins"]) for part in schematic["sch"]) == expected_counts[1]
           and not schematic["schDrc"] and not host["schematicDrc"] and not reopened["schematicDrc"],
           "four-layer bank schematic inventory or ERC differs")
    mapped = json.dumps(schematic["sch"], ensure_ascii=False, separators=(",", ":")).encode("utf8")
    ensure(digest(mapped) == host["mappedEndpointDigest"], "archived schematic pin mapping differs")
    nets = {pin[1] for part in schematic["sch"] for pin in part["pins"]}
    ensure(len(nets) == expected_counts[2] and set(host["ratlines"]) == nets and not any(host["ratlines"].values()),
           "source board nets differ from schematic")
    ensure([layer["layerId"] for layer in host["layers"] if layer["kind"] == "copper"] == [1, 15, 16, 2]
           and host["pcbDrc"]["state"] == "passed" and host["pcbDrc"]["totalCount"] == 0 and host["pcbDrc"]["failedItems"] == 0,
           "source board stack or DRC failed")
    pair = planned["referencePair"]
    plane = planned["referencePlane"]
    ensure(host["pair"] == [{"name": pair["name"], "positiveNet": pair["positive"], "negativeNet": pair["negative"]}]
           and len(host["plane"]) == 1 and host["plane"][0]["net"] == plane["net"] and host["plane"][0]["layer"] == plane["layer"]
           and host["plane"][0]["locked"] and len(host["groundVias"]) == 4
           and all(v[1] == plane["net"] and v[-1] is True for v in host["groundVias"]), "protected copper differs")
    source_id = host["sourceBoardId"]
    ensure(reopened["sourceBoardId"] == source_id, "wrong reopened source board")
    pcb_ids = {source_id}
    deltas = {source_id: (0, 0)}
    variants = host["variants"]
    ensure([v["alternate"] for v in variants] == planned["alternates"], "missing or different ECO condition")
    targets = {channel + "_" + side for channel in planned["groups"][0]["channels"] for side in ("DUT", "RACK")}
    for v in variants:
        change, saved = v["alternate"], v["replacement"]
        ensure(v.get("decision", "fixture-input") == (harness if model else "fixture-input"), "ECO decision source differs")
        if model:
            verify_bank_decision(work, v, source_id, targets, harness)
        ensure(saved["placementSourceId"] == v["placementBoardId"] and saved["geometryVerified"] and saved["protectedRecordsVerified"]
               and saved["boardDrcState"] == "passed" and not saved["remainingDrc"] and set(saved["ratlines"]) == nets
               and not any(saved["ratlines"].values()), "ECO replacement failed or used another placement")
        graphs = saved["copperGraphs"]
        ensure(len(saved["removedLineIds"]) == len(targets) and {g["net"] for g in graphs} == targets
               and all(g["status"] == "single-chain" for g in graphs) and sum(g["segments"] for g in graphs) == 8,
               "ECO replacement copper differs")
        pcb_ids.update((v["placementBoardId"], saved["copyId"]))
        deltas[saved["copyId"]] = (change["dx"], change["dy"])
    ensure(len(pcb_ids) == 5 and sorted(reopened["boardIds"]) == sorted(pcb_ids), "reopened PCB identities differ")
    boards = {b["boardId"]: b for b in reopened["boards"]}
    ensure(len(reopened["boards"]) == 3 and set(boards) == set(deltas), "missing reopened source or finished variant")
    original = {ref: (x, y, angle) for ref, x, y, angle in boards[source_id]["positions"]}
    ensure(set(original) == {"J2", "R1", "R2"}, "incorrect ECO component group")
    for board_id, board in boards.items():
        dx, dy = deltas[board_id]
        ensure(sorted(board["positions"]) == sorted([ref, x + dx, y + dy, angle] for ref, (x, y, angle) in original.items()),
               "reopened component positions differ")
        ensure((board["comparedParts"], board["mappedPads"], board["zeroRatlineNets"]) == expected_counts
               and board["connectedDoubleEndedNets"] == 42 and board["drc"] == "passed" and board["violations"] == 0,
               "reopened PCB electrical verification failed")


def verify_mcu_model(manifest, result):
    """Validate bounded MCU placement decisions and their real candidates."""
    decisions = result.get("modelDecisions")
    if not manifest.get("model"):
        ensure(not decisions, "unrequested MCU model decisions present")
        return
    candidates = result.get("candidates")
    ensure(isinstance(candidates, list) and candidates, "missing MCU placement candidates")
    ensure(isinstance(decisions, list) and len(decisions) == len(candidates),
           "MCU model decisions do not cover candidates")
    provider = manifest.get("harness") or "codex"
    ensure(provider in ("codex", "claude"), "unknown MCU placement harness")
    source_id = result.get("sourceBoardId")
    allowed = [0, 45, -45, 80, -80]
    tried = []
    for index, (entry, candidate) in enumerate(zip(decisions, candidates)):
        observed, answer = entry.get("observation"), entry.get("decision")
        ensure(isinstance(observed, dict) and isinstance(answer, dict),
               "malformed MCU model decision")
        ensure(observed.get("sourceBoardId") == source_id,
               "MCU model observed another source board")
        remaining = [offset for offset in allowed if offset not in [item["offsetMil"] for item in tried]]
        ensure(observed.get("remaining") == remaining,
               "MCU model offered offsets differ from prior attempts")
        ensure(observed.get("tried") == tried,
               "MCU model tried history differs from candidates")
        offset = answer.get("offsetMil")
        ensure(type(offset) is int and offset in remaining,
               "MCU model selected an unavailable offset")
        ensure(offset == candidate.get("offsetMil"),
               "MCU candidate differs from model action")
        ensure(answer.get("milliseconds", 0) > 0, "MCU model timing is missing")
        actual_provider = answer.get("provider")
        if manifest.get("harness"):
            ensure(actual_provider == provider, "MCU model provider differs from harness")
        else:
            ensure(actual_provider in (None, "codex"), "legacy MCU model provider differs")
        if provider == "claude":
            ensure(answer.get("reportedModel"), "Claude MCU receipt lacks reported model")
            ensure(answer.get("cli"), "Claude MCU receipt lacks CLI identity")
            ensure(answer.get("answerSource") in ("result", "structured_output"),
                   "Claude MCU receipt lacks answer source")
        tried.append({"offsetMil": offset, "conflicts": candidate.get("conflicts")})
        if index < len(candidates) - 1:
            ensure(candidate.get("conflicts"),
                   "MCU controller continued after a conflict-free candidate")
    ensure(candidates[-1].get("copyId") == result.get("layoutBoardId") and
           not candidates[-1].get("conflicts"),
           "MCU model winner is not the conflict-free layout")


def verify(run_dir):
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf8"))
    name = manifest["fixture"]
    ensure(name in CASES, "unknown fixture")
    report_bytes = (run_dir / "report.json").read_bytes()
    result = json.loads(report_bytes)
    frozen = (run_dir / "fixture.json").read_bytes().replace(b"\r\n", b"\n")
    ensure(digest(frozen) == manifest["fixtureSha256"], "fixture digest differs")
    planned = json.loads(frozen)
    title = planned["title" if name == "eco-4l-bank" else "name"]
    ensure(result["fixture"] == title and result.get("ok",True) is True, "host case rejected")
    if name not in ("mcu-2l","eco-4l","eco-4l-bank"):
        ensure(result["fixtureSha256"] == manifest["fixtureSha256"], "host fixture digest differs")
    if name == "mcu-2l":
        verify_mcu_model(manifest, result)
        ensure(result["engineeringDrcPassed"] and result["sourceUnchanged"] and not result["drcAfter"] and
               len(result["sourceRatlines"])==16 and not result["remainingRatlines"] and len(result["moved"])==8,
               "MCU routing or DRC failed")
        ensure(len(result["targetCopper"])==16 and result["verifiedRefs"]==25,"MCU design inventory differs")
        ensure(set(result["exports"])=={"gerber.zip","eda-bom.csv","pick-and-place.csv"},"missing manufacture export")
        for file, record in result["exports"].items():
            ensure(file in ("gerber.zip","eda-bom.csv","pick-and-place.csv"),"unexpected manufacture output")
            ensure(digest((run_dir/"output"/file).read_bytes()) == record["sha256"],"manufacture output differs")
        for field in ("beforeImage","afterImage"):
            img=result[field]
            ensure(img["file"] in ("before.png","after.png") and
                   digest((run_dir/"output"/img["file"]).read_bytes())==img["sha256"],"MCU image differs")
    elif name == "eco-4l-bank":
        verify_bank(run_dir, planned, result, manifest["model"], manifest.get("harness", "codex"))
    elif name == "eco-4l":
        ensure(result["copperStack"]==[1,15,16,2] and len(result["variants"])==2,"incomplete ECO cases")
        for v in result["variants"]:
            rep=v["replacement"]
            ensure(v["sourceUnchanged"] and v["fixedCopperAndPlaneMatch"] and rep["geometryVerified"] and
                   rep["protectedRecordsVerified"] and rep["boardDrcState"]=="passed" and not rep["remainingDrc"] and
                   len(rep["ratlines"])==7 and not any(rep["ratlines"].values()),"four-layer replacement failed")
    elif name == "blocked-channel":
        proof = result["certificate"]
        ensure("modelFailure" not in result, "blocked-channel model evaluation failed")
        mode = manifest.get("evidenceMode")
        ensure(mode == result.get("evidenceMode") and (mode is None or
               (manifest.get("model") and manifest.get("harness") == "claude" and mode in ("net-reads", "verified-enclosure"))),
               "Claude barrier evidence mode differs")
        ensure(proof["status"] == "unreachable" and result["search"]["status"] == "blocked", "missing failure evidence")
        ensure(sorted(w["layer"] for w in proof["witnesses"]) == sorted(result["layers"]) and
               all(len(set(w["blockerIds"])) == 4 for w in proof["witnesses"]), "missing barrier witness")
        ensure(result["restored"] and result["restoredDesignHash"] == result["sourceDesignHash"] and
               result["copyDrcMatches"] and result["restoredDrcMatches"] and result["targetNewCopper"] == 0 and
               result["afterRatlines"] == result["beforeRatlines"] == 1, "baseline recovery differs")
        if manifest.get("model"):
            ensure("model" in result, "missing barrier model evidence")
            model = result["model"]
            provider = manifest.get("harness", "codex")
            ensure(provider in ("codex", "claude") and model.get("provider", "codex") == provider, "barrier harness differs")
            answer = model["answer"]
            ids = sorted(i for witness in proof["witnesses"] for i in witness["blockerIds"])
            ensure(answer["action"] == "stop-and-restore" and answer["boardId"] == result["copyBoardId"] and
                   sorted(answer["layers"]) == sorted(result["layers"]) and sorted(answer["blockerIds"]) == ids and
                   isinstance(answer["basis"], str) and answer["basis"].strip() and model["milliseconds"] > 0,
                   "model decision differs from the restored PCB or its barrier")
            if provider == "claude":
                ensure(model.get("reportedModel") and model.get("cli"), "missing Claude model or CLI identity")
                ensure(model.get("evidenceMode") == mode, "Claude receipt evidence mode differs")
                if mode == "verified-enclosure":
                    from barrier_enclosure import validate_receipt
                    reads = model["reads"]
                    ensure(reads and sorted(r["responseSha256"] for r in reads) == model["workbenchResponseSha256"],
                           "Unconfirmed model-side enclosure evidence")
                    for read in reads:
                        validate_receipt(read, board_id=result["copyBoardId"], target=planned["target"], guard=planned["guard"],
                                         layers=result["layers"], proof=proof)
                else:
                    from model_barrier_claude import validate_read_evidence
                    validate_read_evidence(model["reads"], board_id=result["copyBoardId"], target=planned["target"],
                                           guard=planned["guard"], terminals=proof["terminals"], witnesses=proof["witnesses"])
    else:
        single = name == "locked-guard"
        receipt = result["detour"] if single else result
        routes = [receipt] if single else result["persisted"]
        ensure(len(routes) == (1 if single else 2), "missing net")
        ensure(receipt["sourceUnchanged"] and receipt["protectedRecordsVerified"], "protection failed")
        ensure(not receipt["introducedViolations"] and receipt["additionalCopiesOnRetry"] == 0, "new DRC or extra copy")
        for route in routes:
            gap = route["minGuardGapMil" if single else "minForeignGapMil"]
            ensure(route["ratlinesAfter"] == 0 and route["ratlinesBefore"] == 1 and
                   gap >= route["clearanceMil"] and route["segments"] > 0, "copper readback failed")
        if single:
            ensure(result["sealed"]["additionalBoards"] == 0 and result["sealed"]["status"] == "blocked", "sealed case failed")
        else:
            ensure(receipt["copiesCreated"] == 1, "multiple copies")
        for label in ("before", "after"):
            img = (run_dir / "images" / (label + ".png")).read_bytes()
            ensure(digest(img) == result["images"][label]["sha256"], "image digest differs: " + label)
    return {"fixture": name, "status": "passed", "reportHash": digest(report_bytes)}


def run_case(args):
    name, runs = args.case, args.runs.resolve()
    ensure(not args.harness or name in ("mcu-2l", "blocked-channel", "eco-4l-bank"),
           "--harness applies to mcu-2l, blocked-channel or eco-4l-bank")
    ensure(not args.evidence_mode or (name == "blocked-channel" and args.harness == "claude"),
           "--evidence-mode requires blocked-channel --harness claude")
    evidence_mode = args.evidence_mode or ("net-reads" if name == "blocked-channel" and args.harness == "claude" else None)
    use_model = bool(args.model or args.harness)
    ensure(not args.native or name in ("shared-corridor","eco-4l"), "--native applies to shared-corridor or eco-4l")
    ensure(not args.model or name in ("mcu-2l","blocked-channel","eco-4l-bank"),
           "--model applies to mcu-2l, blocked-channel or eco-4l-bank")
    head, clean = checkout_at_launch(ROOT)
    sources = controller_sources(ROOT)
    runs.mkdir(parents=True, exist_ok=True)
    job = uuid.uuid4().hex
    work = runs / job
    work.mkdir()
    script, fixture_path, screenshots = CASES[name]
    fixture = (ROOT / fixture_path).read_bytes()
    (work / "fixture.json").write_bytes(fixture)
    command = ["node", str(ROOT / "extension/scripts" / script), "--report", str(work / "report.json")]
    if screenshots:
        command.extend(["--images", str(work / "images")])
    commands=[command]
    if name=="mcu-2l":
        commands=[
            ["node",str(ROOT/"extension/scripts/mcu-2l.mjs"),"--export",str(work/"input")],
            ["node",str(ROOT/"extension/scripts"/script),"--input",str(work/"input/case-input.json"),"--out",str(work/"output")],
        ]
        if use_model:
            commands[-1].extend(["--harness", args.harness or "codex"])
    if name=="eco-4l":
        command.append("--replace")
    if name == "eco-4l-bank":
        scripts = ROOT / "extension/scripts"
        commands = [["node", str(scripts / script), "--export", str(work / "output")],
                    ["node", str(scripts / "eco-4l-bank-reopen.mjs"), "--from", str(work / "output"),
                     "--to", str(work / "reopened")]]
        if use_model:
            commands[0].extend(["--harness", args.harness or "codex"])
    if name=="blocked-channel" and use_model:
        command.extend(["--harness", args.harness or "codex"])
        if evidence_mode:
            command.extend(["--evidence-mode", evidence_mode])
    if args.native:
        command.append("--native")
    manifest = {"id": job, "fixture": name, "fixtureSha256": digest(fixture.replace(b"\r\n", b"\n")),
                "gitCommit": head, "gitWorktreeCleanAtLaunch": clean, "controllerSourcesSha256": sources,
                "native": args.native, "model": use_model,
                "started": timestamp(), "bridgeVersion": json.loads((ROOT / "extension/package.json").read_bytes())["version"]}
    if use_model and name in ("mcu-2l", "blocked-channel", "eco-4l-bank"):
        manifest["harness"] = args.harness or "codex"
        if name == "blocked-channel" and evidence_mode:
            manifest["evidenceMode"] = evidence_mode
    (work / "manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf8")
    with closing(journal(runs)) as db:
        with db:
            db.execute("INSERT INTO runs(id,fixture,status,started) VALUES(?,?,?,?)", (job,name,"running",manifest["started"]))
        print(json.dumps({"id":job,"directory":str(work)},ensure_ascii=False),file=sys.stderr,flush=True)
        try:
            with (work/"stdout.log").open("wb") as out, (work/"stderr.log").open("wb") as err:
                for step in commands:
                    child = subprocess.run(step,cwd=ROOT,stdout=out,stderr=err)
                    ensure(child.returncode == 0, f"host exit {child.returncode}, see stderr.log and report.json")
            if name=="mcu-2l":
                (work/"report.json").write_bytes((work/"output/report.json").read_bytes())
            if name == "eco-4l-bank":
                receipt = {"fixture": json.loads(fixture)["title"], "model": use_model,
                           "harness": args.harness or "codex", "files": bank_file_hashes(work)}
                (work/"report.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf8")
            evidence = verify(work)
        except (Exception, KeyboardInterrupt) as exc:
            status = "interrupted" if isinstance(exc,KeyboardInterrupt) else "failed"
            with db:
                db.execute("UPDATE runs SET status=?,finished=?,reason=? WHERE id=?", (status,timestamp(),str(exc),job))
            raise
        with db:
            db.execute("UPDATE runs SET status='passed',finished=?,report_hash=? WHERE id=?", (timestamp(),evidence["reportHash"],job))
        return {"id":job,"directory":str(work),**evidence}


def diagnose_session(session):
    ensure(isinstance(session, str) and session.strip(), "--session requires a session ID")
    expected = json.loads((ROOT / "extension/extension.json").read_bytes())["version"]
    command = ["node", str(ROOT / "extension/scripts/smoke-mcp.mjs"), "--session", session]
    try:
        response = subprocess.run(command, capture_output=True, encoding="utf8", cwd=ROOT, timeout=180)
        smoke = json.loads(response.stdout)
        ensure(isinstance(smoke, dict), "official MCP probe did not return an object")
        passed = response.returncode == 0 and smoke.get("ok") is True
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        smoke, passed = {"error": str(exc)}, False

    server, bridge, board = (smoke.get(key, {}) for key in ("server", "bridge", "board"))
    transport = "ready" if smoke.get("transportReady") else "handshake-only" if server else "unconfirmed"
    version = bridge.get("version")
    plugin_status = "matched" if version == expected else "version-mismatch" if version else "unconfirmed"
    pcb = {"status": "not-checked" if not bridge else "unconfirmed"}
    if passed and board.get("boardId"):
        pcb = {"status": "active", "boardId": board["boardId"], "counts": board["counts"]}
    elif board.get("status") == "NO_ACTIVE_PCB":
        pcb = {"status": "NO_ACTIVE_PCB"}
    actions = []
    if transport != "ready":
        actions.append("用 lceda-pro doctor 核对桌面连接，并确认终端可调用 lceda-pro。")
    elif not version:
        actions.append("让工作台 list_visible_eda_sessions 列出可见窗口，核对目标会话后在该编辑器的扩展管理器检查 ChatElectra 是否已启用。")
    if plugin_status == "version-mismatch":
        actions.append(f"在目标编辑器的扩展管理器安装或启用与当前工程匹配的 ChatElectra {expected}，然后重新检查。")
    if pcb["status"] == "NO_ACTIVE_PCB":
        actions.append("在所选会话打开目标工程的 PCB 标签页并切到该页，再用相同的 sessionId 检查。")
    elif pcb["status"] == "unconfirmed":
        actions.append("检查下方宿主错误以及目标 PCB 的活动标签页，再运行会话检查。")
    result = {"ok": passed and plugin_status == "matched" and pcb["status"] == "active",
              "transport": {"status": transport, "serverVersion": server.get("version")},
              "plugin": {"status": plugin_status, "expectedVersion": expected, "actualVersion": version,
                         "hostVersion": bridge.get("hostVersion")},
              "pcb": pcb, "actions": actions}
    if smoke.get("error"):
        result["error"] = smoke["error"]
    return {"ok": result["ok"], "checks": {"eda": result}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs",type=Path,default=default_runs(),help="local journal and evidence directory")
    sub = parser.add_subparsers(dest="action",required=True)
    run = sub.add_parser("run",help="create an isolated real EDA project and validate the case")
    run.add_argument("case",choices=CASES)
    run.add_argument("--native",action="store_true",help="also measure the native router in shared-corridor or eco-4l")
    run.add_argument("--model",action="store_true",help="use the default Codex decision harness")
    run.add_argument("--harness",choices=("codex","claude"),help="choose the decision harness for mcu-2l, blocked-channel or eco-4l-bank")
    run.add_argument("--evidence-mode", choices=("net-reads", "verified-enclosure"),
                     help="Claude Case C evidence: inspect two nets (default) or call the engineering enclosure verifier")
    sub.add_parser("list",help="show the latest 30 runs")
    check = sub.add_parser("verify",help="recheck archived results and digest without launching EDA")
    check.add_argument("id")
    check.add_argument("--compare-sources", action="store_true",
                       help="also compare recorded controller source bytes with this checkout")
    doctor = sub.add_parser("doctor",help="check local dependencies, or inspect a specific editor session")
    doctor.add_argument("--session",help="only inspect this editor's active plugin version and PCB over official MCP")
    args = parser.parse_args()
    if args.action == "doctor":
        if args.session is not None:
            return diagnose_session(args.session)
        caps = {}
        for name, command in {"node":["node","--version"],"knowledge":[sys.executable,str(ROOT/"knowledge/kb.py"),"index"],
                              "eda":["node",str(ROOT/"extension/scripts/smoke-mcp.mjs")]}.items():
            try:
                response = subprocess.run(command,capture_output=True,text=True,encoding="utf8",cwd=ROOT,timeout=65)
                stdout=response.stdout.strip()
                caps[name]={"ok":response.returncode==0,"report":stdout if name=="node" else json.loads(stdout)}
            except (OSError,ValueError,subprocess.TimeoutExpired) as exc:
                caps[name]={"ok":False,"reason":str(exc)}
        return {"ok":all(part["ok"] for part in caps.values()),"python":sys.version.split()[0],"checks":caps}
    if args.action == "run":
        return run_case(args)
    if not (args.runs / "runs.sqlite3").is_file():
        if args.action == "list":
            return []
        raise ValueError("no run journal at the requested path")
    with closing(journal(args.runs)) as db:
        if args.action == "list":
            return [dict(row) for row in db.execute("SELECT * FROM runs ORDER BY started DESC LIMIT 30")]
        row=db.execute("SELECT id,report_hash,status FROM runs WHERE id=?",(args.id,)).fetchone()
        ensure(row is not None, "unknown run ID")
        result=verify(args.runs / row["id"])
        ensure(row["status"]=="passed" and result["reportHash"]==row["report_hash"], "archived evidence differs from recorded completion")
        if args.compare_sources:
            manifest = json.loads((args.runs / row["id"] / "manifest.json").read_bytes())
            result["controllerFilesMatched"] = compare_controller_sources(
                manifest.get("controllerSourcesSha256"), controller_sources(ROOT))
        return {"id":row["id"],**result}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    try:
        value = main()
        print(json.dumps(value,ensure_ascii=False,indent=2))
        if isinstance(value,dict) and value.get("ok") is False:
            sys.exit(1)
    except (ValueError,KeyError,OSError,sqlite3.Error) as e:
        print(json.dumps({"status":"failed","reason":str(e)},ensure_ascii=False),file=sys.stderr)
        sys.exit(1)
