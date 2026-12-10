"""Compare original-rebuild and masked-ratline-repair-rebuild on independent native project copies."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from holdout import ROOT, MANIFEST, digest, get_board, inspect_eagle
from import_live import hidden, import_project
from probe_poured import copy_native_project, directory_digest
from run_native import eagle_import_rules


FRESH_FIELDS = ("boardId", "allRatlines", "byNet", "pours", "pouredInventory", "ruleSha256",
                "targetRatlines", "drc", "normalizedRecordCount", "normalizedRecordSha256", "fillInventoryCheck")


def compare_fresh(previous, fresh):
    matches = {key: key in fresh and key in previous and fresh[key] == previous[key] for key in FRESH_FIELDS}
    unexpected = sorted(set(fresh).difference(FRESH_FIELDS))
    return {"freshMatchesDocumentReadback": matches, "unexpectedFreshFields": unexpected,
            "freshReadVerified": all(matches.values()) and not unexpected}


def launch(work, project, config):
    with hidden(project) as session:
        config = {**config, "directory": str(work), "session": session}
        args = work / "control.json"
        args.write_text(json.dumps(config), encoding="utf8")
        process = subprocess.run(["node", str(ROOT / "native_baseline.mjs"), str(args)], capture_output=True,
                                 encoding="utf8", errors="replace", timeout=240, check=True)
        result = json.loads(process.stdout)
        if result["status"] != "diagnostic":
            raise RuntimeError(f"Native control failed: {result}")
        return result


def experiment(work, board, cache, report):
    source = get_board(board, cache, False)
    masked = inspect_eagle(source, board["targetNet"])[2].encode()
    preflight = json.loads((ROOT / "holdout-native-import.json").read_text(encoding="utf8"))
    frozen = next(row for row in preflight["boards"] if row["id"] == board["id"])
    if digest(masked) != frozen["maskedSha256"] or digest(source) != board["sourceSha256"]:
        raise ValueError("Control input differs from frozen board")
    report.update(maskedSha256=digest(masked), sourceSha256=digest(source))
    # Both arms get exactly the same settings derived from remaining masked copper.
    settings = {"net": "CS", "layer": 2, "sourceAnnulus": eagle_import_rules(masked, "CS"),
                "mode": "R&D-manual-fill-control"}
    seed = json.loads(subprocess.check_output(["node", str(ROOT.parent / "extension/scripts/routing-benchmark.mjs"),
                                               "--export", str(work / "seed")], encoding="utf8"))
    projects = {}
    with hidden(Path(seed["projectPath"])) as converter:
        for arm, payload in [("original", source), ("masked", masked)]:
            projects[arm] = import_project(work, converter, work / arm, payload, ".brd")
    for arm, project in projects.items():
        row = report["arms"][arm] = {"phase": "copy-closed-project"}
        clone, fingerprint = copy_native_project(work / arm, project, work / (arm + "-copy"))
        row["sourceDirectorySha256"] = fingerprint
        try:
            row["phase"] = "run-on-isolated-copy"
            first = row["control"] = launch(work, clone, {**settings, "controlArm": arm})
            row["phase"] = "reopen-project-in-new-hidden-session"
            fresh = row["fresh"] = launch(work, clone, {**settings, "controlReopen": first["sourceBoardId"]})["read"]
            previous = first["observed"]["reopened"]
            row.update(compare_fresh(previous, fresh))
            if not row["freshReadVerified"]:
                raise ValueError("Fresh project readback differs from the required saved-document fields")
            row["phase"] = "completed"
        except (RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            row.update(failedAt=row["phase"], phase="failed", error=str(exc))
        finally:
            row["sourceDirectoryAfterSha256"] = directory_digest(work / arm)[0]
            if row["sourceDirectoryAfterSha256"] != fingerprint:
                raise ValueError("Source project changed during independent copy experiment")
    if any(row["phase"] != "completed" for row in report["arms"].values()):
        raise ValueError("One or more independent control arms failed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--cache-dir", type=Path, default=Path(os.environ.get("LOCALAPPDATA", Path.home()/".cache"))/"ChatElectra"/"holdout-v1")
    args = parser.parse_args()
    if args.report.exists():
        raise FileExistsError(args.report)
    report = {"board": "bmp280", "scope": "isolated research controls outside frozen scoring",
              "runnerRevision": subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(), "arms": {}}
    board = next(b for b in MANIFEST["boards"] if b["id"] == report["board"])
    try:
        with tempfile.TemporaryDirectory(prefix="ce-holdout-native-") as temp:
            experiment(Path(temp), board, args.cache_dir, report)
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        report["error"] = str(exc)
    with args.report.open("x", encoding="utf8", newline="\n") as output:
        json.dump(report, output, indent=2, ensure_ascii=False)
        output.write("\n")
    print(json.dumps({"arms": {k: v["phase"] for k,v in report["arms"].items()}, "error": report.get("error")}))
    return int("error" in report)


if __name__ == "__main__":
    raise SystemExit(main())
