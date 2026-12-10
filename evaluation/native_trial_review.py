"""Independently review a Key-Gle trial from pinned source bytes and saved host readbacks."""
import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
import re
import sys

from native_source_mask import CASE, build_mask, digest, load_sources


def fingerprints(snapshot):
    rows = {}
    for raw, sha in snapshot["recordHashes"].items():
        header = json.loads(raw)
        key = (header["type"], header["id"])
        if set(header) != {"type", "id"} or key in rows or not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise ValueError("Invalid normalized native record inventory")
        rows[key] = sha
    if not rows:
        raise ValueError("Empty normalized native inventory")
    lines = snapshot["lines"]
    if ({r["id"] for r in lines} != {uid for kind, uid in rows if kind == "LINE"}
            or len({r["id"] for r in lines}) != len(lines)):
        raise ValueError("SDK and normalized-source LINE inventories disagree")
    return rows


def as_multiset(rows):
    if not isinstance(rows, list):
        raise ValueError("Expected a host result array")
    return Counter(json.dumps(row, sort_keys=True, separators=(",", ":")) for row in rows)


def within(x, y):
    return all(type(n) in (int, float) and math.isfinite(n) for n in (x, y)) and abs(x-y) <= 0.001 + 1e-12


def matches_ends(a, b, reference):
    def same(x, y):
        return len(x) == len(y) == 2 and all(within(n, m) for n, m in zip(x, y))
    lo, hi = reference[5:7], reference[7:9]
    return same(a, lo) and same(b, hi) or same(a, hi) and same(b, lo)


def matches_line(line, reference):
    return (line["net"] == reference[3] and line["layer"] == reference[4]
            and within(line["width"], reference[9]) and matches_ends(line["a"], line["b"], reference))


def same_gap(a, b):
    if a["net"] != b["net"]:
        return False
    def endpoint(gap, side):
        return gap[side + "Id"], gap[side]["x"], gap[side]["y"]
    left = sorted(endpoint(a, side) for side in ("start", "end"))
    right = sorted(endpoint(b, side) for side in ("start", "end"))
    return all(i == j and within(x, u) and within(y, v) for (i, x, y), (j, u, v) in zip(left, right))


def review_trial(report, original, reference, manifest_proof):
    checks = {}
    result = {"status": "incomplete", "accepted": False, "mode": report.get("mode"), "checks": checks}
    try:
        line = reference["referenceRecord"]
        task = manifest_proof["solverInput"]
        before = report["maskedHost"]
        full = original["host"]
        full_records, before_records = fingerprints(full), fingerprints(before)
        removed_key = ("LINE", line[1])
        original_lines = [r for r in full["lines"] if r["id"] == line[1]]
        source_sha, masked_sha = manifest_proof["sourceSha256"], manifest_proof["maskedSha256"]
        checks["archives"] = (source_sha == original["sourceSha256"] == reference["sourceSha256"] == report["sourceSha256"]
                              and masked_sha == reference["maskedSha256"] == task["sha256"] == report["maskedSha256"]
                              == report["maskedAfterSha256"])
        checks["convertedSourceUnchanged"] = (bool(report["maskedConvertedDirectorySha256"]) and
                                              report["maskedConvertedDirectorySha256"] == report["maskedConvertedAfterSha256"])
        checks["target"] = report["net"] == task["net"] == line[3] and report["layer"] == task["layer"] == line[4]
        checks["originalAndMask"] = (bool(full["boardId"]) and before["boardId"] == full["boardId"]
                                     and before["ruleHash"] == full["ruleHash"] and removed_key in full_records
                                     and before_records == {k: v for k, v in full_records.items() if k != removed_key}
                                     and len(original_lines) == 1 and original_lines[0]["locked"] is False
                                     and matches_line(original_lines[0], line))
        gaps = before["rats"]
        checks["observedGap"] = (full["ratlineCalculation"] == before["ratlineCalculation"] == "active"
                                 and full["rats"] == [] and len(gaps) == 1 and gaps[0]["net"] == task["net"]
                                 and matches_ends([gaps[0]["start"][k] for k in ("x", "y")],
                                                  [gaps[0]["end"][k] for k in ("x", "y")], line))
        anchor_map = {r["id"]: r for r in before["lines"]}
        checks["distinctAnchors"] = False
        if checks["observedGap"]:
            gap = gaps[0]
            checks["distinctAnchors"] = gap["startId"] != gap["endId"] and all(
                anchor["net"] == line[3] and anchor["layer"] == line[4] and within(anchor["width"], line[9])
                and any(within(p[0], point["x"]) and within(p[1], point["y"]) for p in (anchor["a"], anchor["b"]))
                for anchor, point in ((anchor_map[gap["startId"]], gap["start"]), (anchor_map[gap["endId"]], gap["end"])))
        attempt = report["attempt"]
        checks["attemptIdentity"] = (attempt["boardId"] == before["boardId"] and attempt["net"] == task["net"]
                                     and attempt["layer"] == task["layer"] and len(gaps) == 1
                                     and same_gap(attempt["gap"], gaps[0]))
        limit = task["maxWallSeconds"]
        elapsed, candidates, replans = (report[k] for k in ("wallSeconds", "candidates", "replans"))
        checks["budget"] = (report["wallLimitSeconds"] == limit and type(elapsed) in (int, float)
                            and math.isfinite(elapsed) and 0 <= elapsed <= limit and type(candidates) is int
                            and 0 <= candidates <= task["maxCandidates"] and type(replans) is int
                            and 0 <= replans <= task["maxReplans"])
        plan = attempt["plan"]
        if plan["status"] != "planned":
            checks["noWrite"] = (report["status"] == plan["status"] and candidates == 0
                                 and "write" not in report["attempt"] and "verification" not in report)
            return {**result, "status": "no-route" if all(checks.values()) else "failed-verification",
                    "reason": plan.get("reason", plan["status"])}
        write = report["attempt"]["write"]
        verify = report["verification"]
        after, source = verify["copyHost"], verify["sourceHost"]
        checks["writeIdentity"] = (write["sourceBoardId"] == before["boardId"] and bool(attempt["requestId"])
                                   and write["requestId"] == attempt["requestId"] and write["net"] == task["net"]
                                   and write["layer"] == task["layer"] and within(write["widthMil"], line[9]))
        checks["savedAndReopened"] = (write["saved"] is True and write["state"] == "completed" and bool(write["copyId"])
                                      and write["copyId"] == verify["boardId"] == after["boardId"]
                                      and after["boardId"] != before["boardId"] == source["boardId"])
        checks["sourceUnchanged"] = (fingerprints(source) == before_records and source["ruleHash"] == before["ruleHash"]
                                     and all(as_multiset(source[k]) == as_multiset(before[k]) for k in ("rats", "drc", "lines")))
        after_records = fingerprints(after)
        added = after_records.keys() - before_records.keys()
        checks["protectedRecords"] = (len(added) == 1 and next(iter(added))[0] == "LINE"
                                      and all(after_records.get(k) == v for k, v in before_records.items()))
        new_lines = [r for r in after["lines"] if ("LINE", r["id"]) in added]
        retained = [r for r in after["lines"] if ("LINE", r["id"]) not in added]
        checks["exactCopper"] = (len(new_lines) == 1 and matches_line(new_lines[0], line)
                                 and as_multiset(retained) == as_multiset(before["lines"]))
        checks["writtenCopperReopened"] = (len(write["segments"]) == len(new_lines) == 1 and
                                           write["segments"][0]["id"] == new_lines[0]["id"])
        checks["connected"] = (after["ratlineCalculation"] == source["ratlineCalculation"] == "active"
                               and after["rats"] == [])
        checks["rulesAndDrc"] = (after["ruleHash"] == before["ruleHash"]
                                 and not (as_multiset(after["drc"]) - as_multiset(before["drc"])))
        checks["completedCandidate"] = report["status"] == "passed" and candidates >= 1
        accepted = all(checks.values())
        return {**result, "status": "passed" if accepted else "failed-verification", "accepted": accepted}
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        return {**result, "reason": f"Missing or invalid evidence: {exc}"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    manifest = json.loads((CASE / "key-gle.json").read_bytes())
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    parser.add_argument("report", type=Path)
    parser.add_argument("--cache-dir", type=Path, default=Path(base) / "ChatElectra" / "native-holdout"
                        / manifest["id"] / manifest["revision"])
    args = parser.parse_args()
    report = json.loads(args.report.read_bytes())
    proof = json.loads((CASE / "mask-preflight.json").read_bytes())
    host_bytes = (CASE / proof["hostSourceEvidence"]).read_bytes()
    if digest(host_bytes) != report["originalEvidenceSha256"]:
        raise ValueError("Original-host readback digest differs from the supplied trial")
    original = json.loads(host_bytes)
    raw = load_sources(args.cache_dir, manifest, fetch=False)
    _, reference = build_mask(raw, manifest, original)
    result = review_trial(report, original, reference, proof)
    print(json.dumps(result, indent=2))
    return 0 if result["accepted"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyError, ValueError, OSError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
