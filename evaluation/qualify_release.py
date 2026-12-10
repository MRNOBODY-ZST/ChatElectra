"""Qualify archived model-driven A/B/C runs against one clean ChatElectra checkout and EEXT."""
import argparse
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from zipfile import BadZipFile, ZipFile


CASES = {
    "mcu-2l": ("tests/cases/mcu-2l/board.json", ["input/case-input.json", "report.json"]),
    "eco-4l-bank": ("tests/cases/eco-4l/bank/contract.json", ["output/bank-report.json", "reopened/reopen-report.json"]),
    "blocked-channel": ("tests/cases/blocked-channel/board.json", ["report.json"]),
}
ERRORS = (OSError, ValueError, TypeError, KeyError, IndexError, sqlite3.Error, BadZipFile, subprocess.SubprocessError)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read(path):
    return json.loads(path.read_bytes())


def digest(data):
    return sha256(data).hexdigest()


def fixture_digest(path):
    return digest(path.read_bytes().replace(b"\r\n", b"\n"))


def command(checkout, *args):
    result = subprocess.run(args, cwd=checkout, capture_output=True, text=True, encoding="utf8", timeout=120)
    if result.returncode:
        raise ValueError((result.stderr.strip() or result.stdout.strip() or f"exit {result.returncode}")[-1600:])
    return result.stdout.strip()


def release_identity(checkout, revision, expected):
    def git(*args):
        return command(checkout, "git", *args)
    require(Path(git("rev-parse", "--show-toplevel")).resolve() == checkout, "expected the checkout root")
    commit = git("rev-parse", "--verify", "--end-of-options", revision+"^{commit}")
    require(git("rev-parse", "HEAD") == commit, "requested revision differs from checkout HEAD")
    require(not git("status", "--porcelain", "--untracked-files=all"), "checkout contains uncommitted files")
    package = read(checkout/"extension/package.json")
    manifest = read(checkout/"extension/extension.json")
    name, version = package["name"], package["version"]
    require((name, version) == (manifest["name"], manifest["version"]), "checkout package version differs")
    path = checkout/"extension/build"/f"{name}-{version}.eext"
    require(re.fullmatch("[0-9a-f]{64}", expected) and digest(path.read_bytes()) == expected, "EEXT SHA-256 differs")
    with ZipFile(path) as archive:
        entry = manifest["entry"].removeprefix("./") + ".js"
        require(archive.namelist().count("extension.json") == archive.namelist().count(entry) == 1
                and json.loads(archive.read("extension.json")) == manifest and archive.read(entry), "EEXT entry or manifest differs")
    # Read the capability from the pinned implementation. Semantic package
    # versions can span several revisions of the local benchmark driver.
    driver = git("show", "HEAD:extension/scripts/routing-benchmark.mjs")
    return {"revision":commit, "name":name, "version":version, "eextSha256":expected,
            "runtimeDigestRequired":bool(re.search(r"\bpackageSha256\b", driver))}


def bridges(work, paths, release):
    evidence = []
    for relpath in paths:
        row = read(work/relpath)["bridge"]
        require(row["source"] == "packaged-entry" and row["version"] == release["version"]
                and isinstance(row["host"],str) and row["host"].strip(), f"unverified packaged-entry identity in {relpath}")
        if release["runtimeDigestRequired"] or "packageSha256" in row:
            require(row.get("packageSha256") == release["eextSha256"], f"loaded EEXT digest missing or different in {relpath}")
        evidence.append({"file":relpath, **row})
    return evidence


def mcu_decisions(host):
    decisions = []
    candidates = host["candidates"]
    require(len(host["modelDecisions"]) == len(candidates) > 0, "missing A model decisions or candidates")
    for model, candidate in zip(host["modelDecisions"], candidates):
        observed, answer = model["observation"], model["decision"]
        offset = answer["offsetMil"]
        require(observed["sourceBoardId"] == host["sourceBoardId"] and offset in observed["remaining"]
                and offset == candidate["offsetMil"] and answer["milliseconds"] > 0, "A model action differs from tested candidate")
        decisions.append({"sourceBoardId":observed["sourceBoardId"], "model":answer.get("configuredModel"),
                          "offeredOffsetsMil":observed["remaining"], "selectedOffsetMil":offset,
                          "testedCopyId":candidate["copyId"], "conflicts":len(candidate["conflicts"]), "milliseconds":answer["milliseconds"]})
    require(candidates[-1]["copyId"] == host["layoutBoardId"] and not candidates[-1]["conflicts"], "A selected layout did not pass")
    return decisions


def mcu_case(checkout, work):
    host, seed = read(work/"report.json"), read(work/"input/case-input.json")
    require(digest((work/"report.json").read_bytes()) == digest((work/"output/report.json").read_bytes()), "A report copies differ")
    targets = host["targetCopper"]
    require(seed["pcbId"] == host["sourceBoardId"] and len(set(seed["targets"])) == len(seed["targets"]) == len(targets)
            and set(seed["targets"]) == {r["net"] for r in targets}
            and Counter(seed["sourceRats"]) == Counter(host["sourceRatlines"]), "A physical target nets differ from the input")
    output = work/"output"
    manufacture = json.loads(command(checkout, sys.executable, "-B", "companion/manufacturing.py", str(output),
                             "--bom", str(work/"input/bom.csv"), "--board", str(output/"assembly-board.json")))
    require(manufacture == host["manufacturingReview"] and manufacture["boardId"] == host["routedBoardId"],
            "A manufacturing replay differs")
    drc_before, drc_after = host["drcBefore"], host["drcAfter"]
    def import_errors(rows):
        return sum(r["rule"] == "Import Changes" and r["kind"] == "Netlist Error" for r in rows)
    manifests = list((work/"input").glob("*.eprj3"))
    require(len(manifests) == 1, "missing or ambiguous A saved project")
    profile = read(manifests[0])["profile"]
    roles = {}
    for role, key in (("source","sourceBoardId"), ("routedCopy","routedBoardId")):
        board = profile["pcbs"][host[key]]["board"]
        roles[role] = {"pcb":host[key], "physicalBoard":board or None,
                       "schematics":[s["uuid"] for s in profile["schematics"].values() if board and s["board"] == board]}
    return {"modelDecisions":mcu_decisions(host), "ratlinesBefore":len(host["sourceRatlines"]), "ratlinesAfter":len(host["remainingRatlines"]),
            "movedComponents":len(host["moved"]), "physicalTargetCopper":targets, "targetNetCount":len(targets),
            "sourceProtectedCopperCounts":seed["protectedCopper"], "verifiedDesignators":host["verifiedRefs"],
            "totalTargetLengthMil":sum(r["lengthMil"] for r in targets), "targetVias":sum(r["vias"] for r in targets),
            "protectedRecordsSha256":host["protectedHash"], "sourceUnchanged":host["sourceUnchanged"], "manufacturing":manufacture,
            "drc":{"before":len(drc_before), "after":len(drc_after), "introduced":len(host["introducedViolations"]),
                   "importChangesNetlistError":{"before":import_errors(drc_before), "after":import_errors(drc_after),
                     "repairCredit":"not-established-by-PCB-DRC", "savedProjectMembership":roles}}}


def bank_case(work):
    host, fresh = read(work/"output/bank-report.json"), read(work/"reopened/reopen-report.json")
    variants = []
    for variant in host["variants"]:
        model, rep = variant["modelDecision"], variant["replacement"]
        variants.append({"variant":variant["alternate"], "model":model.get("configuredModel"), "cli":model["cli"],
            "seconds":model["seconds"], "observations":[{"tool":r["tool"], "boardId":r["observation"]["boardId"],
            "refs":r["requestedRefs"]} for r in model["reads"]], "answer":model["answer"],
            "layoutId":variant["placementBoardId"], "copyId":rep["copyId"], "layoutViolations":variant["placedDrc"]["remaining"],
            "finalViolations":len(rep["remainingDrc"]), "removedLines":len(rep["removedLineIds"]),
            "replacementNets":[p["net"] for p in rep["paths"]], "replacementSegments":sum(len(p["points"])-1 for p in rep["paths"]),
            "addedVias":variant["newVias"]})
    profiles = list((work/"reopened").glob("*.eprj3"))
    require(len(profiles) == 1, "missing or ambiguous B reopened project")
    profile = read(profiles[0])["profile"]
    memberships = {b["boardId"]:profile["pcbs"][b["boardId"]]["board"] or None for b in fresh["boards"]}
    return {"sourceBoardId":host["sourceBoardId"], "schematicId":host["schematicId"], "sheetId":host["sheetId"],
            "mappedEndpointSha256":host["mappedEndpointDigest"], "netCount":host["netCount"], "variants":variants,
            "reopened":fresh["boards"], "schematicDrc":fresh["schematicDrc"], "savedPhysicalBoardsByPcb":memberships,
            "evidenceSha256":{path:digest((work/path).read_bytes()) for path in
                              ("output/bank-report.json","output/schematic-readback.json","reopened/reopen-report.json")}}


def blocked_case(work):
    host = read(work/"report.json")
    model = host["model"]
    return {"sourceBoardId":host["sourceBoardId"], "copyBoardId":host["copyBoardId"], "net":host["net"], "layers":host["layers"],
            "provider":model.get("provider","codex"), "configuredModel":model.get("configuredModel"),
            "reportedModel":model.get("reportedModel"), "modelDecision":model["answer"], "milliseconds":model["milliseconds"],
            "evidenceMode":model.get("evidenceMode","controller-supplied-geometry"), "certificate":host["certificate"], "search":host["search"],
            "beforeRatlines":host["beforeRatlines"], "afterRatlines":host["afterRatlines"], "targetNewCopper":host["targetNewCopper"],
            "lockedTracks":host["lockedTracks"], "baselineDrc":len(host["drc"]), "copyDrcMatches":host["copyDrcMatches"],
            "restoredDrcMatches":host["restoredDrcMatches"], "sourceDesignSha256":host["sourceDesignHash"],
            "restoredDesignSha256":host["restoredDesignHash"], "restored":host["restored"]}


def qualify_run(checkout, runs, row, release):
    fixture = row["fixture"]
    run_id = row["id"]
    require(re.fullmatch("[a-f0-9]{32}",run_id), "invalid companion run ID")
    work = runs/run_id
    manifest = read(work/"manifest.json")
    require(manifest["id"] == run_id and manifest["fixture"] == fixture and manifest["model"] is True
            and manifest["native"] is False and manifest.get("harness","codex") == "codex", "expected a bound --model Codex run")
    require(manifest["gitCommit"] == release["revision"] and manifest["bridgeVersion"] == release["version"],
            "run revision or bridge version differs")
    require(manifest["started"] == row["started"], "manifest start time differs from journal")
    fixture_path, bridge_files = CASES[fixture]
    require(fixture_digest(checkout/fixture_path) == manifest["fixtureSha256"] == fixture_digest(work/"fixture.json"),
            "fixture bytes differ from the checkout or run manifest")
    verified = json.loads(command(checkout, sys.executable, "-B", "companion/chatelectra.py", "--runs", str(runs), "verify", run_id))
    require(verified["id"] == run_id and verified["fixture"] == fixture and verified["status"] == "passed"
            and verified["reportHash"] == row["report_hash"] == digest((work/"report.json").read_bytes()), "report replay or digest differs")
    elapsed = (datetime.fromisoformat(row["finished"]) - datetime.fromisoformat(row["started"])).total_seconds()
    require(elapsed >= 0, "invalid journal time window")
    witness = bridges(work, bridge_files, release)
    if fixture == "mcu-2l":
        observed = mcu_case(checkout,work)
    elif fixture == "eco-4l-bank":
        observed = bank_case(work)
    else:
        observed = blocked_case(work)
    return {"fixtureSha256":manifest["fixtureSha256"], "manifestSha256":digest((work/"manifest.json").read_bytes()),
            "reportSha256":verified["reportHash"], "elapsedSecondsIncludingInput":elapsed,
            "packagedEntries":witness, "observations":observed}


def qualify(checkout, runs, revision, sha):
    checkout, runs = Path(checkout).resolve(), Path(runs).resolve()
    report = {"status":"incomplete", "requestedRevision":revision, "requestedEextSha256":sha, "attempts":[]}
    try:
        con = sqlite3.connect((runs/"runs.sqlite3").as_uri()+"?mode=ro", uri=True)
        try:
            con.row_factory = sqlite3.Row
            rows = [dict(r) for r in con.execute("SELECT * FROM runs ORDER BY started,id")]
        finally:
            con.close()
    except ERRORS as exc:
        return {**report, "reason":str(exc)}
    try:
        release = report["release"] = release_identity(checkout,revision,sha)
    except ERRORS as exc:
        report["releaseError"] = str(exc)
        release = None
    verified = Counter()
    hosts = set()
    for row in rows:
        case = row["fixture"]
        item = {"runId":row["id"], "fixture":case, "journalStatus":row["status"],
                "started":row["started"], "finished":row["finished"], "journalReason":row["reason"]}
        report["attempts"].append(item)
        if case not in CASES or row["status"] != "passed":
            item["verification"] = "not-a-passed-qualification-run"
            # Initialization and model failures may have no report. Keep the
            # attempt's own revision and existing diagnostics when available.
            try:
                require(re.fullmatch("[a-f0-9]{32}",row["id"]), "invalid companion run ID")
                work = runs/row["id"]
                meta = read(work/"manifest.json")
                item["manifest"] = {k:meta.get(k) for k in ("gitCommit","bridgeVersion","fixtureSha256","model","native","harness")}
                if (work/"stderr.log").is_file():
                    with (work/"stderr.log").open("rb") as stream:
                        item["stderrExcerpt"] = stream.read(1200).decode("utf8",errors="replace").strip()
                if (work/"report.json").is_file():
                    item["unverifiedReportSha256"] = digest((work/"report.json").read_bytes())
            except ERRORS as exc:
                item["unverifiedManifestReason"] = str(exc)
            continue
        if release is None:
            item["verification"] = "release-identity-unverified"
            continue
        try:
            item.update(qualify_run(checkout,runs,row,release))
            item["verification"] = "passed"
            verified[case] += 1
            hosts.update(b["host"] for b in item["packagedEntries"])
        except ERRORS as exc:
            item.update(verification="failed", reason=str(exc))
    report["verifiedCounts"] = {case:verified[case] for case in CASES}
    report["journalCounts"] = dict(Counter(r["status"] for r in rows))
    if not release or len(hosts) > 1 or any(a["verification"] == "failed" or a["journalStatus"] == "failed" for a in report["attempts"]):
        report["status"] = "failed"
    elif all(report["verifiedCounts"].values()) and all(a["verification"] == "passed" for a in report["attempts"]):
        report["status"] = "passed"
    report["hostVersions"] = sorted(hosts)
    entries = [b for a in report["attempts"] for b in a.get("packagedEntries",[])]
    report["runtimePackageDigest"] = {"observedEntries":sum("packageSha256" in b for b in entries), "totalVerifiedEntries":len(entries)}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, required=True)
    parser.add_argument("--checkout", type=Path, required=True)
    parser.add_argument("--sha256", required=True, help="Expected SHA-256 of the frozen checkout's EEXT")
    parser.add_argument("--revision", required=True, help="Commit or tag at checkout HEAD")
    parser.add_argument("--out", type=Path, help="Write the JSON report to a new file")
    args = parser.parse_args()
    report = qualify(args.checkout,args.runs,args.revision,args.sha256)
    data = json.dumps(report, ensure_ascii=True, indent=2, allow_nan=False) + "\n"
    if args.out:
        try:
            with args.out.open("x",encoding="utf8",newline="\n") as out:
                out.write(data)
        except OSError as exc:
            print(json.dumps({"status":"failed","reason":str(exc)}),file=sys.stderr)
            return 1
    else:
        print(data,end="")
    return int(report["status"] != "passed")


if __name__ == "__main__":
    raise SystemExit(main())
