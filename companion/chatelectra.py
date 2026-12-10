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
}


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def digest(data):
    return hashlib.sha256(data).hexdigest()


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


def verify(run_dir):
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf8"))
    name = manifest["fixture"]
    ensure(name in CASES, "unknown fixture")
    report_bytes = (run_dir / "report.json").read_bytes()
    result = json.loads(report_bytes)
    ensure(result["ok"] is True and result["fixture"] == name, "host case rejected")
    frozen = (run_dir / "fixture.json").read_bytes().replace(b"\r\n", b"\n")
    ensure(digest(frozen) == result["fixtureSha256"] == manifest["fixtureSha256"], "fixture digest differs")
    if name == "blocked-channel":
        proof = result["certificate"]
        ensure(proof["status"] == "unreachable" and result["search"]["status"] == "blocked", "missing failure evidence")
        ensure(sorted(w["layer"] for w in proof["witnesses"]) == sorted(result["layers"]) and
               all(len(set(w["blockerIds"])) == 4 for w in proof["witnesses"]), "missing barrier witness")
        ensure(result["restored"] and result["restoredDesignHash"] == result["sourceDesignHash"] and
               result["copyDrcMatches"] and result["restoredDrcMatches"] and result["targetNewCopper"] == 0 and
               result["afterRatlines"] == result["beforeRatlines"] == 1, "baseline recovery differs")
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
    ensure(not args.native or name == "shared-corridor", "--native applies to shared-corridor")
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
    if args.native:
        command.append("--native")
    git = subprocess.run(["git","-C",str(ROOT),"rev-parse","HEAD"], capture_output=True,text=True)
    manifest = {"id": job, "fixture": name, "fixtureSha256": digest(fixture.replace(b"\r\n", b"\n")),
                "gitCommit": git.stdout.strip() if git.returncode == 0 else None, "native": args.native,
                "started": timestamp(), "bridgeVersion": json.loads((ROOT / "extension/package.json").read_bytes())["version"]}
    (work / "manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf8")
    with closing(journal(runs)) as db:
        with db:
            db.execute("INSERT INTO runs(id,fixture,status,started) VALUES(?,?,?,?)", (job,name,"running",manifest["started"]))
        print(json.dumps({"id":job,"directory":str(work)},ensure_ascii=False),file=sys.stderr,flush=True)
        try:
            with (work/"stdout.log").open("wb") as out, (work/"stderr.log").open("wb") as err:
                child = subprocess.run(command,cwd=ROOT,stdout=out,stderr=err)
            ensure(child.returncode == 0, f"host exit {child.returncode}, see stderr.log and report.json")
            evidence = verify(work)
        except (Exception, KeyboardInterrupt) as exc:
            status = "interrupted" if isinstance(exc,KeyboardInterrupt) else "failed"
            with db:
                db.execute("UPDATE runs SET status=?,finished=?,reason=? WHERE id=?", (status,timestamp(),str(exc),job))
            raise
        with db:
            db.execute("UPDATE runs SET status='passed',finished=?,report_hash=? WHERE id=?", (timestamp(),evidence["reportHash"],job))
        return {"id":job,"directory":str(work),**evidence}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs",type=Path,default=default_runs(),help="local journal and evidence directory")
    sub = parser.add_subparsers(dest="action",required=True)
    run = sub.add_parser("run",help="create an isolated real EDA project and validate the case")
    run.add_argument("case",choices=CASES)
    run.add_argument("--native",action="store_true",help="also measure the native router in shared-corridor")
    sub.add_parser("list",help="show the latest 30 runs")
    check = sub.add_parser("verify",help="recheck archived results and digest without launching EDA")
    check.add_argument("id")
    sub.add_parser("doctor",help="check Python, Node, SQLite FTS5, the knowledge index and official MCP")
    args = parser.parse_args()
    if args.action == "doctor":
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
