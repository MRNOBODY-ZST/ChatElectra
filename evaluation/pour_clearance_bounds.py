"""Bound clearance from a round-ended PCB LINE to the union of one net's Poured fills.

The caller supplies a complete same-layer inventory and an independently read LINE.
Nonzero winding combines subpaths within each solid fill. Bounds are in integer
micro-mil, rounded outwards. They concern the supplied design geometry only.
"""

import argparse
import itertools
import json
from hashlib import sha256
from heapq import nsmallest
from math import isqrt
from pathlib import Path

from arc_chords import flatten_arc
from pour_contours import (
    MICRO,
    SCALE,
    Budget,
    coordinate,
    orient,
    point_distance2,
    point_mil,
    segment_distance2,
)

MAX_CHORDS = 50_000
MAX_TOKENS = 100_000


def root_bounds(ratio):
    n, d = ratio
    floor = isqrt(n // d)
    return floor, floor if floor * floor * d == n else floor + 1


def straight_or_arc(path, solid, tolerance, budget, y_sign, sweep_sign, path_scale):
    if not isinstance(path, list) or len(path) < 5 or len(path) > MAX_TOKENS:
        raise ValueError("invalid-path")
    budget.charge(len(path))

    def pt(i):
        if i + 1 >= len(path):
            raise ValueError("incomplete-coordinate-pair")
        return path_scale * coordinate(path[i]), path_scale * y_sign * coordinate(path[i + 1])

    first = previous = pt(0)
    i, command, edges = 2, None, []
    while i < len(path):
        if isinstance(path[i], str):
            command = path[i]
            i += 1
        if command == "L":
            end = pt(i)
            if previous != end:
                edges.append((previous, end, 0))
            i += 2
        elif command in ("ARC", "CARC"):
            if i + 2 >= len(path):
                raise ValueError("incomplete-arc")
            sweep, end = path[i], pt(i + 1)
            if type(sweep) not in (int, float):
                raise ValueError("invalid-sweep")
            points, error = flatten_arc(previous, end, sweep_sign * sweep, tolerance)
            budget.charge(len(points))
            edges.extend((a, b, error) for a, b in itertools.pairwise(points))
            i += 3
            command = None
        else:
            raise ValueError("unmodeled-path-command-" + str(command))
        if len(edges) > MAX_CHORDS:
            raise ValueError("flattening-budget-exhausted")
        previous = end
    if not edges:
        raise ValueError("empty-path")
    if solid and previous != first:
        # TPCB_PolygonSourceArray explicitly closes single polygons.
        edges.append((previous, first, 0))
    if solid and len(edges) < 3:
        raise ValueError("degenerate-solid")
    return edges


def inside(point, edges, budget):
    # If the arc-to-chord homotopy cannot sweep across the query point, its
    # winding number equals that of the directed chord chain, even for holes.
    budget.charge(len(edges))
    x, y = point
    winding = 0
    for a, b, error, _ in edges:
        if (
            min(a[0], b[0]) - error <= x <= max(a[0], b[0]) + error
            and min(a[1], b[1]) - error <= y <= max(a[1], b[1]) + error
        ):
            n, d = point_distance2(point, a, b)
            if n <= error * error * d:
                return None
        if a[1] <= y < b[1] and orient(a, b, point) > 0:
            winding += 1
        elif b[1] <= y < a[1] and orient(a, b, point) < 0:
            winding -= 1
    return winding != 0


def project(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dy * dy
    t = max(0, min(length, (p[0] - a[0]) * dx + (p[1] - a[1]) * dy))
    return a[0] + dx * t // length, a[1] + dy * t // length


def analyze_fill(
    fill, a, b, tolerance, stroke_caps, budget, y_sign, sweep_sign, path_scale, width_scale
):
    solid = fill["fill"]
    width = width_scale * coordinate(fill["width"])
    if type(solid) is not bool or (solid and width != 0) or (not solid and width <= 0):
        raise ValueError("unmodeled-fill-or-stroke")
    if not isinstance(fill["paths"], list) or not fill["paths"]:
        raise ValueError("missing-subpaths")
    edges = []
    for path_index, path in enumerate(fill["paths"]):
        piece = straight_or_arc(path, solid, tolerance, budget, y_sign, sweep_sign, path_scale)
        if len(edges) + len(piece) > MAX_CHORDS:
            raise ValueError("flattening-budget-exhausted")
        edges.extend((p, q, e, path_index) for p, q, e in piece)
    budget.charge(len(edges))
    candidates = []
    lower = upper = witness = None
    for i, (p, q, e, path_index) in enumerate(edges):
        lo, hi = root_bounds(segment_distance2(a, b, p, q))
        # Round Gerber apertures sweep a disk; other cap styles require
        # independent evidence before their painted extents can be bounded.
        if not solid:
            if stroke_caps == "round":
                lo, hi = lo - width // 2 - (width % 2), hi - width // 2
            else:
                lo = 0
            if upper is None or hi + e < upper:
                upper = max(0, hi + e)
                witness = {
                    "kind": "stroke",
                    "pathIndex": path_index,
                    "chord": [point_mil(p), point_mil(q)],
                }
        edge_min = max(0, lo - e)
        lower = edge_min if lower is None else min(lower, edge_min)
        if solid:
            candidates.append((edge_min, i))
    if not solid:
        return lower, upper, witness, len(edges)
    start_state = inside(a, edges, budget)
    if start_state is True:
        return 0, 0, {"kind": "inside-fill", "point": point_mil(a)}, len(edges)
    if start_state is None:
        lower = 0
    # An approximated contour can run inside copper, cancel another contour,
    # or have a small uncertainty band. An actual nonzero-winding point supplies
    # the upper witness regardless of these ambiguities. Limit trials; a missed
    # witness leaves the upper bound open and cannot produce a false pass.
    for _, i in nsmallest(12, candidates):
        p, q, e, path_index = edges[i]
        dx, dy = q[0] - p[0], q[1] - p[1]
        norm = max(abs(dx), abs(dy))
        step = max(4 * e + 2, SCALE // 10**9)
        for base in (project(a, p, q), project(b, p, q), ((p[0] + q[0]) // 2, (p[1] + q[1]) // 2), p, q):
            for sign in (1, -1):
                test = base[0] - sign * dy * step // norm, base[1] + sign * dx * step // norm
                hi = root_bounds(point_distance2(test, a, b))[1]
                if upper is not None and hi >= upper:
                    continue
                if inside(test, edges, budget) is True:
                    upper = hi
                    witness = {
                        "kind": "inside-fill",
                        "pathIndex": path_index,
                        "point": point_mil(test),
                        "pointGridNumerators": [str(v) for v in test],
                        "gridUnitsPerMil": str(SCALE),
                    }
    return lower, upper, witness, len(edges)


def clearance_bounds(
    fills,
    trace,
    *,
    path_frame,
    positive_sweep,
    mil_per_path_unit,
    mil_per_width_unit,
    tolerance_micro_mil=1000,
    stroke_caps="unknown",
):
    """Bound distance to all supplied same-layer fills; unknown painted caps give a zero lower bound."""
    try:
        if type(tolerance_micro_mil) is not int or not 1 <= tolerance_micro_mil <= MICRO:
            raise ValueError("invalid-tolerance")
        if stroke_caps not in ("round", "unknown"):
            raise ValueError("unsupported-stroke-caps")
        if path_frame not in ("pcb-y-up", "svg-y-down") or positive_sweep not in (
            "cartesian-ccw",
            "cartesian-cw",
        ):
            raise ValueError("unknown-coordinate-or-sweep-frame")
        if any(
            type(s) is not int or not 1 <= s <= 1000 for s in (mil_per_path_unit, mil_per_width_unit)
        ):
            raise ValueError("unknown-or-unsupported-path-scale")
        if not isinstance(fills, list) or not 1 <= len(fills) <= 2048:
            raise ValueError("missing-or-excessive-fills")
        if (
            not isinstance(trace, dict)
            or not isinstance(trace.get("id"), str)
            or not trace["id"].strip()
            or any(not isinstance(trace.get(k), (list, tuple)) or len(trace[k]) != 2 for k in ("a", "b"))
        ):
            raise ValueError("invalid-trace")
        a, b = [tuple(map(coordinate, trace[k])) for k in ("a", "b")]
        width = coordinate(trace["widthMil"])
        if a == b or width <= 0:
            raise ValueError("degenerate-trace")
        lower = upper = witness = None
        budget, chords = Budget(), 0
        for i, fill in enumerate(fills):
            lo, hi, at, count = analyze_fill(
                fill,
                a,
                b,
                tolerance_micro_mil * SCALE // MICRO,
                stroke_caps,
                budget,
                1 if path_frame == "pcb-y-up" else -1,
                1 if positive_sweep == "cartesian-ccw" else -1,
                mil_per_path_unit,
                mil_per_width_unit,
            )
            chords += count
            if chords > MAX_CHORDS:
                raise ValueError("flattening-budget-exhausted")
            lower = lo if lower is None else min(lower, lo)
            if hi is not None and (upper is None or hi < upper):
                upper, witness = hi, {**at, "fillIndex": i, "fillId": fill.get("id")}
        lower_micro = max(0, (2 * lower - width) * MICRO // (2 * SCALE))
        upper_micro = None if upper is None else max(0, -(-(2 * upper - width) * MICRO // (2 * SCALE)))
        return {
            "status": "bounded",
            "trace": trace["id"],
            "lowerMicroMil": lower_micro,
            "upperMicroMil": upper_micro,
            "upperWitness": witness,
            "chords": chords,
            "toleranceMicroMil": tolerance_micro_mil,
            "strokeCaps": stroke_caps,
            "pathFrame": path_frame,
            "positiveSweep": positive_sweep,
            "milPerPathUnit": mil_per_path_unit,
            "milPerWidthUnit": mil_per_width_unit,
        }
    except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
        return {"status": "unknown", "reason": str(exc)}


def measure_capture(capture, net, gerber_bytes, tolerance_micro_mil=1000):
    """Bind the selected net's fills to the fresh capture's independent layer inventory."""
    from register_pour_paths import register_pour_paths

    registration = register_pour_paths(capture, gerber_bytes)
    trace = capture["trace"]
    if capture.get("unit") != "mil" or trace.get("net") == net or not capture.get("boardId"):
        raise ValueError("unbound-capture-or-net")
    linked = []
    selected = []
    for frame in capture["frames"]:
        region = frame["linked"]
        if frame["layer"] != trace["layer"]:
            raise ValueError("mixed-capture-layers")
        if region is None:
            if frame["net"] == net:
                raise ValueError("ground-frame-without-linked-fill")
            continue
        if region["parent"] != frame["id"] or region["layer"] != frame["layer"]:
            raise ValueError("wrong-linked-region-identity")
        linked.append(
            (region["id"], region["parent"], region["layer"], frame["net"], len(region["fills"]))
        )
        if frame["net"] == net:
            selected.extend(region["fills"])
    inventory = [
        (r["id"], r["parent"], r["layer"], r["net"], r["fillCount"])
        for r in capture["globalBottomPoured"]
    ]
    if sorted(linked) != sorted(inventory) or len({x[:3] for x in linked}) != len(linked):
        raise ValueError("global-and-linked-copper-differ")
    result = clearance_bounds(
        selected,
        trace,
        path_frame=registration["pathFrame"],
        positive_sweep=registration["positiveSweep"],
        mil_per_path_unit=registration["milPerPathUnit"],
        mil_per_width_unit=registration["milPerWidthUnit"],
        stroke_caps="round",
        tolerance_micro_mil=tolerance_micro_mil,
    )
    return {
        **result,
        "boardId": capture["boardId"],
        "normalizedRecordSha256": capture["normalizedRecordSha256"],
        "scope": "native Poured fill interiors and native stroked subregions",
        "traceGeometry": trace,
        "obstacleNet": net,
        "selectedFillCount": len(selected),
        "registration": registration,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument(
        "copper_plot",
        type=Path,
        help="Matching CopperFilled-only bottom Gerber for coordinate registration",
    )
    parser.add_argument("--net", required=True)
    parser.add_argument("--tolerance-micro-mil", type=int, default=1000)
    args = parser.parse_args()
    raw = args.capture.read_bytes()
    try:
        result = measure_capture(
            json.loads(raw), args.net, args.copper_plot.read_bytes(), args.tolerance_micro_mil
        )
    except (ValueError, TypeError, KeyError) as exc:
        result = {"status": "unknown", "reason": str(exc)}
    print(json.dumps({**result, "captureSha256": sha256(raw).hexdigest()}, indent=2))
    raise SystemExit(int(result["status"] != "bounded"))
