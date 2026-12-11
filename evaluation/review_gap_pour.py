"""Measure the projected straight capsule of a native unrouted gap against a bound bottom-pour export."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

from gerber_pour import check
from gerber_pour_distance import find_plotted_track, matching_plotted_tracks, measure, pour_geometry, read_exports
from review_pour_distance import (
    MAX_NATIVE_BYTES, MATCH_TOLERANCE_NM, bound_frames, capture_identity, identifier, inventory_digest, native_trace,
)


KIND = "unrouted-bottom-gap/v1"


def mil_point(values):
    check(isinstance(values, list) and len(values) == 2 and all(
        type(v) in (int, float) and abs(v) <= 100_000_000 for v in values), "invalid-gap-coordinate")
    return tuple(Fraction(str(v)) * 25_400 for v in values)


def projected_anchors(native, full, *, layer_id=2):
    gap = native["gap"]
    ids = (gap["startId"], gap["endId"])
    ends = tuple(mil_point(gap[k]) for k in ("start", "end"))
    check(ends[0] != ends[1], "degenerate-gap")
    anchors = gap["anchors"]
    check(isinstance(anchors, list) and len(anchors) == 2 and {a["id"] for a in anchors} == set(ids),
          "gap-needs-two-distinct-native-line-anchors")
    check(type(gap["widthMil"]) in (int, float) and 0 < gap["widthMil"] <= 100_000_000, "invalid-gap-width")
    observations, targets, native_points, plotted_points, errors = [], [], [], [], []
    by_id = {a["id"]: a for a in anchors}
    for i, (uid, target) in enumerate(zip(ids, ends)):
        anchor = by_id[uid]
        a,b,width = native_trace({"trace": anchor, "unit": native["unit"]}, uid, gap["net"], layer_id=layer_id)
        check(width == Fraction(str(gap["widthMil"])) * 25_400 and target in (a, b), "gap-not-at-equal-width-anchor")
        far, opposite = (b if a == target else a), ends[1-i]
        check(sum((outside-tip)*(across-tip) for outside, tip, across in zip(far, target, opposite)) <= 0,
              "candidate-backtracks-over-anchor")
        plotted = find_plotted_track(full, a, b, width, MATCH_TOLERANCE_NM, expected_net=gap["net"], layer_id=layer_id)
        p, q = plotted["startNm"], plotted["endNm"]
        orientations = [pair for pair in ((p, q), (q, p))
                        if all(abs(actual - expected) <= MATCH_TOLERANCE_NM
                               for native_point, plotted_point in zip((a, b), pair)
                               for expected, actual in zip(native_point, plotted_point))]
        check(len(orientations) == 1, "ambiguous-anchor-endpoint-orientation")
        ordered = orientations[0]
        native_points.extend((a, b))
        plotted_points.extend(ordered)
        endpoint = ordered[0 if a == target else 1]
        targets.append(endpoint)
        errors.append([float(abs(x-y)) for x,y in zip(target, endpoint)])
        observations.append({"id": uid, **plotted})
    check(observations[0]["line"] != observations[1]["line"] and targets[0] != targets[1],
          "gap-anchors-refer-to-same-stroke-or-endpoint")
    diameter = observations[0]["diameterNm"]
    check(diameter == observations[1]["diameterNm"], "unequal-plotted-anchor-diameters")
    # Three points must distinguish the 2-D frame even after half-grid rounding. Bound the
    # determinant perturbation from two difference vectors (each axis can move by a full grid).
    def area(a, b, c):
        return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])
    grid = 2 * MATCH_TOLERANCE_NM
    for i, j, k in combinations(range(len(native_points)), 3):
        a, b, c = native_points[i], native_points[j], native_points[k]
        twice_area = area(a, b, c)
        bound = grid * sum(abs(p[axis] - a[axis]) for p in (b, c) for axis in (0, 1)) + 2 * grid**2
        if abs(twice_area) > bound and twice_area * area(plotted_points[i], plotted_points[j], plotted_points[k]) > 0:
            return observations, targets, diameter, errors
    raise ValueError("anchors-do-not-establish-noncollinear-registration")


def review_gap_capture(directory, *, board_id, design_sha256, net, start_id, end_id, pour_net, additional_pour_nets=()):
    try:
        names = [pour_net, *additional_pour_nets]
        check(isinstance(additional_pour_nets, (list, tuple)) and all(
              identifier(s) for s in (board_id, design_sha256, net, start_id, end_id, *names)) and
              start_id != end_id and len(set([net, *names])) == len(names) + 1, "invalid-gap-query")
        directory = Path(directory)
        with (directory / "native.json").open("rb") as stream:
            raw = stream.read(MAX_NATIVE_BYTES + 1)
        check(0 < len(raw) <= MAX_NATIVE_BYTES, "empty-or-oversized-native-capture")
        native = json.loads(raw)
        check(native.get("kind") == KIND and "trace" not in native, "expected-an-unrouted-gap-capture")
        board, session, design, inventory = capture_identity(native)
        check(board == board_id and design == design_sha256 and identifier(native["projectId"]), "gap-board-or-revision-mismatch")
        start, end = native["captureStart"], native["captureEnd"]
        rat_id = native["ratlineId"]
        check(identifier(rat_id) and identifier(start["tabId"]) and end["tabId"] == start["tabId"] and
              all(w["ratlineId"] == rat_id and w["projectId"] == native["projectId"] and w["sessionId"] == session
                  for w in (start, end)), "gap-window-ratline-project-tab-or-session-mismatch")
        check(native["unit"] == "mil" and native["ratlineCalculation"] == "active" and
              type(native["ratlineCount"]) is int and native["ratlineCount"] == 1, "missing-single-active-ratline")
        gap = native["gap"]
        check((gap["net"],gap["layer"],gap["startId"],gap["endId"]) == (net,2,start_id,end_id), "gap-query-mismatch")
        check(native["pourNet"] == pour_net and sorted(native.get("additionalPourNets", [])) == sorted(additional_pour_nets),
              "gap-pour-scope-mismatch")
        check(inventory_digest(native["frames"],gap) == inventory, "saved-gap-or-pour-inventory-differs")
        frames = bound_frames(native, set(names))
        # Without a linked fill, the candidate review cannot claim complete coverage of this source layer.
        check(all(f["linked"] is not None for f in native["frames"]), "incomplete-source-bottom-pour")
        contents = read_exports(directory, native)
        geometry, full = pour_geometry(contents)
        check(all(o["net"] is None or o["net"] in names for o in geometry["objects"]), "plotted-pour-net-outside-union")
        anchors, (a, b), diameter, errors = projected_anchors(native, full)
        check(not matching_plotted_tracks(full, a, b, diameter, 0), "identical-plotted-gap-stroke-already-exists")
        bounds = measure(geometry, a, b, diameter, refine_arc_upper=True)
        return {"status": "bounded", "kind": KIND, "boardId": board, "sessionId": session, "projectId": native["projectId"],
                "designSha256": design, "fillInventorySha256": inventory, "net": net, "layer": 2,
                "ratlineId": rat_id, "tabId": start["tabId"],
                "startId": start_id, "endId": end_id, "pourNets": names, "pourFrames": frames,
                "anchors": anchors, "gap": gap, "projectedCandidate": {"startNm": a, "endNm": b, "diameterNm": diameter},
                "coordinateGridNm": geometry["coordinateGridNm"], "endpointAbsErrorPerAxisNm": errors,
                "diameterAbsErrorNm": float(abs(Fraction(str(gap["widthMil"]))*25_400 - diameter)),
                "registrationTolerancePerCoordinateAndDiameterNm": MATCH_TOLERANCE_NM,
                "identicalPlottedStraightStrokeCount": 0, "nativeSha256": sha256(raw).hexdigest(),
                "gerberSha256": {k: sha256(v).hexdigest() for k,v in contents.items()},
                "objectCounts": dict(Counter(o["shape"] for o in geometry["objects"])), **bounds}
    except KeyError as error:
        return {"status": "unknown", "reason": "missing-gap-field:" + str(error.args[0])}
    except (AttributeError, IndexError, TypeError, ValueError, OSError, OverflowError, RecursionError) as error:
        return {"status": "unknown", "reason": str(error)}
