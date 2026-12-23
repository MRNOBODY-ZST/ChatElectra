"""Compare one LCEDA safeClearance result with a straight round-ended track and a circular NPTH.

Input JSON: boardId, unit "mil", copperLayerIds, track (inspectRegion Line in mil), hole (id, centerMm [x,y],
diameterMm, kind "round-npth"), ruleMil (independently resolved),
drc (boardId and violations). Use one saved board and coordinate frame.
The comparison never changes units in the source or certifies clearance.
"""
import argparse
import json
import math
from pathlib import Path


MIL_MM = 0.0254
# Diagnostic precision for this check only. Never apply to a fabrication limit.
TOLERANCE_MIL = 0.002


def require(test, reason):
    if not test:
        raise ValueError(reason)


def number(n):
    require(type(n) in (float, int) and math.isfinite(n), "finite number required")
    return n


def positive(n):
    require(number(n) > 0, "positive dimension required")
    return n


def point_mil(p):
    return number(p["x"]), number(p["y"])


def gap_mil(line, hole):
    """Shortest distance to a finite segment, minus the two radii."""
    require(line["kind"] == "line" and hole["kind"] == "round-npth",
            "expected straight line and independently verified round NPTH")
    x, y = point_mil(line["start"])
    x1, y1 = point_mil(line["end"])
    center = hole["centerMm"]
    require(isinstance(center, list) and len(center) == 2, "centerMm must be [x, y]")
    dx, dy = number(center[0]) / MIL_MM - x, number(center[1]) / MIL_MM - y
    u, v = x1 - x, y1 - y
    length = positive(math.hypot(u, v))
    u, v = u / length, v / length
    projection = max(0, min(length, number(dx * u + dy * v)))
    distance = math.hypot(dx - u * projection, dy - v * projection)
    return number(distance - (positive(line["widthMil"]) + positive(hole["diameterMm"]) / MIL_MM) / 2)


def compare(data):
    board, drc = data["boardId"], data["drc"]
    track, hole = data["track"], data["hole"]
    require(isinstance(board, str) and board.strip() and board == drc["boardId"], "board mismatch")
    copper = data["copperLayerIds"]
    require(isinstance(copper, list) and all(type(k) is int and k > 0 and k != 12 for k in copper),
            "supply inspectBoard copper layer IDs")
    require(data["unit"] == "mil" and track["type"] == "Line"
            and type(track["layer"]) is int and track["layer"] in data["copperLayerIds"],
            "expected copper Line in mil")
    ids = track["id"], hole["id"]
    require(all(isinstance(i, str) and i.strip() for i in ids) and ids[0] != ids[1], "invalid IDs")
    expected = {(ids[0], "Track"), (ids[1], "Slot Region")}
    hits = [v for v in drc["violations"] if v["ruleName"] == "safeClearance" and
            {(v["obj1"], v["obj1Type"]), (v["obj2"], v["obj2Type"])} == expected]
    require(len(hits) == 1, "need one matching Track / Slot Region safeClearance observation")
    hit = hits[0]
    require(sorted(hit["layerIds"]) == sorted([track["layer"], 12])
            and all(type(k) is int for k in hit["layerIds"]), "violation layer mismatch")
    gap = gap_mil(track["detail"], hole)
    limit = positive(data["ruleMil"])
    raw = positive(hit["minDistance"])
    raw_limit = positive(hit["clearance"])
    require(TOLERANCE_MIL < gap < limit and raw < raw_limit, "need a positive, resolved clearance violation")
    factor = positive(limit / raw_limit)
    # Derive a candidate scale from the rule, then test against independent geometry.
    matches = abs(number(raw * factor) - gap) <= TOLERANCE_MIL
    same = abs(limit - raw_limit) <= TOLERANCE_MIL and abs(gap - raw) <= TOLERANCE_MIL
    status = "consistent-mil" if same else "scale-suspect" if matches else "inconsistent"
    return {"status": status, "gapMil": gap, "gapMm": gap * MIL_MM, "ruleMil": limit,
            "minDistanceRaw": raw, "clearanceRaw": raw_limit, "ruleMilPerRaw": factor,
            "geometryMilPerRaw": positive(gap / raw), "toleranceMil": TOLERANCE_MIL,
            "scope": "one violation only, no automatic conversion or DRC approval"}


def distinct(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON key")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observation", type=Path)
    args = parser.parse_args()
    try:
        data = json.loads(args.observation.read_text(encoding="utf-8-sig"), object_pairs_hook=distinct)
        result = compare(data)
    except (ValueError, KeyError, TypeError, ArithmeticError, OSError, RecursionError) as exc:
        result = {"status": "incomplete", "reason": str(exc)}
    print(json.dumps(result, indent=2, allow_nan=False))
    return {"consistent-mil": 0, "incomplete": 2}.get(result["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
