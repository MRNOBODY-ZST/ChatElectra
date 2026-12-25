"""Measure signal copper by face over an opposite-face reference in a two-layer CAM.

Seeds name points strictly inside copper in the common absolute Gerber frame.
Connectivity uses plotted metal and PTH walls, not a netlist. A displacement
translates the signal projection only. This does not simulate drilling,
fabrication, field distribution, impedance or an electrical return path.
"""

import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
from zipfile import BadZipFile

from shapely import Point, STRtree, affinity, union_all
from shapely.errors import GEOSException
from shapely.ops import nearest_points

from barrel_paths import GUARD_MM, index_side, one, read_archive, require


def pair(value):
    require(isinstance(value, (list, tuple)) and len(value) == 2 and
            all(type(x) in (int, float) and math.isfinite(x) for x in value),
            "expected a finite [x, y] in mm")
    return Point(*value)


def seed(value, islands):
    require(isinstance(value, dict) and set(value) == {"side", "point_mm"} and
            value["side"] in ("top", "bottom"), "expected side and point_mm")
    side = value["side"]
    point = pair(value["point_mm"])
    found = [i for i, geom in enumerate(islands[side]) if geom.contains(point)
             and point.distance(geom.boundary) > GUARD_MM]
    return side, one(found, "island at seed away from edges and drills")


def component(start, graph):
    stack, seen = [start], {start}
    while stack:
        for other in graph.get(stack.pop(), ()):
            if other not in seen:
                stack.append(other)
                seen.add(other)
    return seen


def topology(plots, holes, cuts):
    """Reject even a nominally attached sliver if inset changes the island graph."""
    islands, walls = {}, {}
    for side, ext in (("top", ".GTL"), ("bottom", ".GBL")):
        plot = plots[ext]
        nominal, _, _, solids = index_side(side, plot, holes, cuts, 0)
        check, _, _, inner = index_side(side, plot, holes, cuts, GUARD_MM)
        tree = STRtree(solids)
        match = {i: int(one(tree.query(p.representative_point(), predicate="within"),
                            "parent copper")) for i, p in enumerate(inner)}
        require(len(inner) == len(solids) == len(set(match.values())),
                f"{side} copper splits or disappears on numerical inset")
        require(nominal == {k: (side, match[t[1]]) for k, t in check.items()},
                f"{side} barrel contact is sensitive to inset")
        islands[side], walls[side] = solids, nominal
    graph = defaultdict(set)
    for key, a in walls["top"].items():
        b = walls["bottom"][key]
        graph[a].add(b)
        graph[b].add(a)
    return islands, graph


def measure(signal, reference, shifts, directions=16):
    """Exact nominal coverage for supplied polygons, plus sampled translations."""
    require(type(directions) is int and 4 <= directions <= 360, "need 4 to 360 directions")
    require(isinstance(shifts, (list, tuple)) and len(shifts) <= 32 and
            all(type(x) in (int, float) and math.isfinite(x) and x > 0 for x in shifts)
            and len(set(shifts)) == len(shifts), "need unique positive displacements in mm")
    for geom in (signal, reference):
        require(geom.geom_type in ("Polygon", "MultiPolygon") and geom.is_valid and
                not geom.has_z and not geom.is_empty and math.isfinite(geom.area)
                and geom.area > 0, "need nonempty valid 2D polygonal copper")
    # Clip only for translated intersections. Keep true (including hole) edges
    # for nearest-point and nominal margin tests.
    covered = reference.covers(signal)
    margin = signal.distance(reference.boundary) if covered else 0.0
    a, b = nearest_points(signal, reference.boundary)
    gap = (signal - reference).area
    region = signal.envelope.buffer(max(shifts, default=0) + GUARD_MM, join_style="mitre")
    local = reference & region
    # A coincident circular boundary can give covers=False with zero area
    # difference after an overlay. Keep both raw observations and flag it.
    status = "inside"
    if margin <= 2 * GUARD_MM:
        status = "boundary-review" if local.buffer(2 * GUARD_MM).covers(signal) else "gap"
    samples = []
    for amount in shifts:
        values = []
        for i in range(directions):
            angle = math.tau * i / directions
            moved = affinity.translate(signal, amount * math.cos(angle), amount * math.sin(angle))
            values.append((moved - local).area)
        worst = max(values)
        samples.append({"shift_mm": amount, "missing_mm2_by_direction": values,
                        "worst_sample_deg": 360 * values.index(worst) / directions,
                        "worst_sample_pct": 100 * worst / signal.area})
    return {"signal_mm2": signal.area, "missing_mm2": gap, "missing_pct": 100 * gap / signal.area,
            "covers_predicate": covered, "margin_mm": margin, "status": status,
            "nearest_mm": [list(a.coords[0]), list(b.coords[0])], "samples": samples}


def audit(path, points, shifts=(), directions=16, no_npth=False):
    digest, plots, holes, cuts, _, _ = read_archive(path, no_npth)
    require(isinstance(points, dict) and set(points) == {"sha256", "reference", "signals"}
            and points["sha256"] == digest, "missing inputs or archive hash mismatch")
    signals = points["signals"]
    require(isinstance(signals, dict) and signals, "empty signal list")
    islands, graph = topology(plots, holes, cuts)
    group = component(seed(points["reference"], islands), graph)
    refs = {}
    results, used = {}, set()
    for name, pt in signals.items():
        require(isinstance(name, str) and name.strip(), "empty signal id")
        node = seed(pt, islands)
        require(node not in group, f"{name} is connected to the reference")
        require(node not in used, f"{name} repeats a previous signal component")
        nodes = component(node, graph)
        used.update(nodes)
        results[name] = {}
        for face, opposite in (("top", "bottom"), ("bottom", "top")):
            metal = [islands[f][i] for f, i in sorted(nodes) if f == face]
            if not metal:
                continue
            if opposite not in refs:
                ref = [islands[f][i] for f, i in sorted(group) if f == opposite]
                require(ref, f"reference has no copper on {opposite}")
                refs[opposite] = union_all(ref)
            results[name][face] = measure(union_all(metal), refs[opposite], shifts, directions)
    return {"scope": "fixed drilled copper, no net-name inference", "sha256": digest,
            "seeds": points, "reference_islands": len(group), "guard_mm": GUARD_MM,
            "directions": directions, "signals": results}


def unique(items):
    result = dict(items)
    require(len(result) == len(items), "duplicate JSON key")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="registered LCEDA 4.1 two-sided Gerber ZIP")
    parser.add_argument("seeds", type=Path, help="UTF-8 JSON with sha256, reference and signals")
    parser.add_argument("--shift-mm", action="append", default=[], type=float,
                        help="positive radial shift, repeat for more samples")
    parser.add_argument("--directions", type=int, default=16,
                        help="uniform angles from +X toward +Y per displacement (4..360)")
    parser.add_argument("--no-npth", action="store_true",
                        help="only with independent evidence for an absent NPTH table")
    args = parser.parse_args(argv)
    try:
        seeds = json.loads(args.seeds.read_text("utf-8-sig"), object_pairs_hook=unique)
        report = audit(args.archive, seeds, args.shift_mm, args.directions, args.no_npth)
        print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, KeyError, TypeError, OverflowError, OSError, BadZipFile,
            RuntimeError, GEOSException) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
