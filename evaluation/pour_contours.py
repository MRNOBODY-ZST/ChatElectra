"""Measure round-ended PCB traces against filled, straight-edged SDK contours.

Caller selects the same native copper layer and supplies the complete set of
relevant fills already registered in SVG mil. Their Y is negated once into PCB mil. This diagnostic
does not establish fill freshness, connectivity, or clearance to other objects.
"""
from fractions import Fraction
from math import isfinite, isqrt, sqrt


# Preserve ordinary binary64 board coordinates exactly, including importer
# tails such as 765.0000000000001. The integer grid is never used for snapping.
SCALE = 1 << 80
MAX_EDGES = 50_000
MAX_RINGS = 2048
MAX_TRACES = 64
MAX_WORK = 3_000_000
MICRO = 1_000_000


def coordinate(value):
    if type(value) not in (int, float) or abs(value) > 100_000_000 or not isfinite(value):
        raise ValueError("invalid-coordinate-or-width")
    numerator, denominator = value.as_integer_ratio()
    if denominator > SCALE:
        raise ValueError("coordinate-exceeds-supported-precision")
    return numerator * (SCALE // denominator)


def orient(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def parse_ring(path):
    if not isinstance(path, list) or len(path) < 3 or path[2] != "L":
        raise ValueError("requires-explicit-L-contours")
    if len(path) > 3 * (MAX_EDGES + 1):
        raise ValueError("contour-budget-exhausted")
    points = [(coordinate(path[0]), -coordinate(path[1]))]
    i = 2
    while i < len(path):
        if isinstance(path[i], str):
            if path[i] != "L":
                raise ValueError("unmodeled-contour-command")
            i += 1
        if i + 1 >= len(path):
            raise ValueError("incomplete-coordinate-pair")
        point = (coordinate(path[i]), -coordinate(path[i + 1]))
        if point != points[-1]:
            points.append(point)
        i += 2
    if len(points) < 4 or points[-1] != points[0]:
        raise ValueError("open-or-degenerate-contour")
    vertices = points[:-1]
    for i, b in enumerate(vertices):
        a, c = vertices[i - 1], points[i + 1]
        if orient(a, b, c) == 0 and (b[0]-a[0])*(c[0]-b[0]) + (b[1]-a[1])*(c[1]-b[1]) < 0:
            raise ValueError("backtracking-contour")
    edges = list(zip(vertices, points[1:]))
    area2 = sum(a[0]*b[1] - a[1]*b[0] for a, b in edges)
    if not area2:
        raise ValueError("degenerate-contour")
    xs, ys = zip(*vertices)
    return {"edges": edges, "bounds": (min(xs), min(ys), max(xs), max(ys)), "sign": 1 if area2 > 0 else -1}


def intersects(a, b, c, d):
    for axis in (0, 1):
        if max(a[axis], b[axis]) < min(c[axis], d[axis]) or max(c[axis], d[axis]) < min(a[axis], b[axis]):
            return False
    return orient(a, b, c)*orient(a, b, d) <= 0 and orient(c, d, a)*orient(c, d, b) <= 0


def winding(point, ring):
    x, y = point
    left, bottom, right, top = ring["bounds"]
    if not (left <= x <= right and bottom <= y <= top):
        return 0
    count = 0
    for a, b in ring["edges"]:
        if a[1] <= y < b[1] and orient(a, b, point) > 0:
            count += 1
        elif b[1] <= y < a[1] and orient(a, b, point) < 0:
            count -= 1
    return count


class Budget:
    def __init__(self):
        self.used = 0

    def charge(self, count):
        self.used += count
        if self.used > MAX_WORK:
            raise ValueError("geometry-work-budget-exhausted")


def validate_boundaries(rings, budget):
    # A simple ring may meet itself only at neighboring edge endpoints.
    # Distinct subpaths of a fill may nest but must not cross, touch, or coincide.
    sweep = [(min(a[0], b[0]), max(a[0], b[0]), path, i, a, b)
             for path, ring in enumerate(rings) for i, (a, b) in enumerate(ring["edges"])]
    active = []
    for item in sorted(sweep):
        xmin, _, path, i, a, b = item
        budget.charge(len(active))
        active = [other for other in active if other[1] >= xmin]
        for _, _, other_path, j, c, d in active:
            if path == other_path and abs(i - j) in (1, len(rings[path]["edges"]) - 1):
                continue
            if intersects(a, b, c, d):
                raise ValueError("touching-or-intersecting-subpaths")
        active.append(item)


def read_fills(fills, budget):
    if not isinstance(fills, list) or not fills:
        raise ValueError("no-linked-fill-geometry")
    if len(fills) > MAX_RINGS:
        raise ValueError("contour-budget-exhausted")
    groups = []
    edge_count = ring_count = 0
    for fill_index, fill in enumerate(fills):
        if not isinstance(fill, dict) or fill.get("fill") is not True:
            raise ValueError("unmodeled-unfilled-path")
        if coordinate(fill.get("width")) != 0:
            raise ValueError("unmodeled-contour-stroke")
        paths = fill.get("paths")
        if not isinstance(paths, list) or not paths:
            raise ValueError("no-linked-fill-geometry")
        ring_count += len(paths)
        if ring_count > MAX_RINGS:
            raise ValueError("contour-budget-exhausted")
        rings = []
        for path_index, path in enumerate(paths):
            if isinstance(path, list):
                budget.charge(len(path))
            ring = parse_ring(path)
            edge_count += len(ring["edges"])
            if edge_count > MAX_EDGES:
                raise ValueError("contour-budget-exhausted")
            ring.update(fillIndex=fill_index, pathIndex=path_index)
            rings.append(ring)
        validate_boundaries(rings, budget)
        for ring in rings:
            point = ring["edges"][0][0]
            outside = 0
            budget.charge(len(rings))
            for other in rings:
                l, b, r, t = other["bounds"]
                if other is not ring and l <= point[0] <= r and b <= point[1] <= t:
                    budget.charge(len(other["edges"]))
                    outside += winding(point, other)
            inside = outside + ring["sign"]
            # Nested rings with equal winding can lie strictly within solid
            # copper. Their edges do not delimit copper and are not witnesses.
            ring["boundary"] = "outer" if outside == 0 else "hole" if inside == 0 else None
        groups.append(rings)
    return groups, ring_count, edge_count


def point_distance2(p, a, b):
    # Exact squared distance as an unreduced numerator and denominator.
    dx, dy = b[0] - a[0], b[1] - a[1]
    px, py = p[0] - a[0], p[1] - a[1]
    projection = px*dx + py*dy
    length2 = dx*dx + dy*dy
    if projection <= 0:
        return px*px + py*py, 1
    if projection >= length2:
        return (p[0]-b[0])**2 + (p[1]-b[1])**2, 1
    return (px*dy-py*dx)**2, length2


def segment_distance2(a, b, c, d):
    if intersects(a, b, c, d):
        return 0, 1
    best = point_distance2(a, c, d)
    for value in (point_distance2(b, c, d), point_distance2(c, a, b), point_distance2(d, a, b)):
        if value[0]*best[1] < best[0]*value[1]:
            best = value
    return best


def point_mil(p):
    return [v / SCALE for v in p]


def measure_trace(trace, groups, edge_count, budget):
    if not isinstance(trace, dict) or not isinstance(trace.get("id"), str) or not trace["id"].strip():
        raise ValueError("missing-trace-id")
    if any(not isinstance(trace.get(key), (tuple, list)) or len(trace[key]) != 2 for key in ("a", "b")):
        raise ValueError("invalid-trace-endpoints")
    a, b = [tuple(map(coordinate, trace[key])) for key in ("a", "b")]
    width = coordinate(trace.get("widthMil"))
    if a == b or width <= 0:
        raise ValueError("degenerate-trace")
    budget.charge(2 * edge_count)
    in_copper = any(sum(winding(a, ring) for ring in group) != 0 for group in groups)
    best = witness = None
    for rings in groups:
        for ring in rings:
            if not ring["boundary"]:
                continue
            for i, (c, d) in enumerate(ring["edges"]):
                value = segment_distance2(a, b, c, d)
                if best is None or value[0]*best[1] < best[0]*value[1]:
                    best = value
                    witness = {"fillIndex": ring["fillIndex"], "pathIndex": ring["pathIndex"], "edgeIndex": i,
                               "boundary": ring["boundary"], "a": point_mil(c), "b": point_mil(d)}
    if best is None:
        raise ValueError("no-modeled-fill-boundary")
    squared = Fraction(best[0], best[1]*SCALE*SCALE)
    radius = Fraction(width, 2*SCALE)
    outside = not in_copper and squared > radius**2
    center_to_boundary = sqrt(squared)
    # Stable even if the two lengths differ by less than a floating point ULP.
    clearance = float(squared - radius**2) / (center_to_boundary + float(radius)) if outside else 0.0
    scaled_lower = isqrt(squared.numerator * MICRO**2 // squared.denominator)
    return {"id": trace["id"], "a": point_mil(a), "b": point_mil(b), "widthMil": width / SCALE,
            "edgeClearanceMil": clearance,
            "edgeClearanceLowerBoundMicroMil": max(0, (scaled_lower - radius * MICRO) // 1) if outside else 0,
            "centerlineToNearestContourMil": center_to_boundary, "nearestContourEdge": witness,
            "centerlineTouchesContour": best[0] == 0, "startHasNonzeroWinding": in_copper}


def measure_trace_clearances(fills, traces, *, source_frame=None):
    """Return same-layer trace-to-fill set distances in mil, or an explicit unknown.

    Fills are independent solids. Winding combines subpaths only within the same
    fill. Edge clearance is zero both at contact and inside the filled copper.
    The integer lower bound can be compared directly to a threshold in micro-mil.
    """
    if source_frame != "registered-svg-mil":
        return {"status":"unknown","reason":"unregistered-contour-coordinate-frame","traces":[]}
    try:
        budget = Budget()
        groups, ring_count, edge_count = read_fills(fills, budget)
        if not isinstance(traces, list) or not 1 <= len(traces) <= MAX_TRACES:
            raise ValueError("invalid-trace-count")
        measured = [measure_trace(trace, groups, edge_count, budget) for trace in traces]
        if len({row["id"] for row in measured}) != len(measured):
            raise ValueError("nonunique-trace-id")
    except ValueError as exc:
        return {"status": "unknown", "reason": str(exc), "traces": []}
    boundaries = [ring["boundary"] for rings in groups for ring in rings]
    return {"status": "measured", "coordinateFrame": "PCB Cartesian mil (negated SDK contour Y)",
            "fillCount": len(groups), "contourCount": ring_count, "edgeCount": edge_count,
            "outerContourCount": boundaries.count("outer"), "holeContourCount": boundaries.count("hole"),
            "internalContourCount": boundaries.count(None), "traces": measured}
