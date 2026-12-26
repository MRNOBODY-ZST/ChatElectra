"""Small read-only geometry checks for routed pad exits. Units follow the input.
Use one branch at a time in the pad's local axes, then check the actual union.
"""
from itertools import pairwise
from math import atan2, copysign, degrees, dist, hypot, inf, isclose, isfinite, sqrt


def _vertices(points):
    vs = []
    for x, y in points:
        if not (isfinite(x) and isfinite(y)):
            raise ValueError("non-finite coordinate")
        if not vs or vs[-1] != (x, y):
            vs.append((x, y))
    return vs


def pad_exit(points, size, *, round_pad=False):
    """First boundary crossing from inside an origin-centred rectangle or circle.

    Supply an ordered straight-segment centreline, with the copper pad's full
    width and height. An exact rectangular corner has no unique normal.
    The straight length ends at the next bend or the end of the supplied path.
    Use copper_notches separately for the angle of the merged copper boundary.
    """
    w, h = size
    if not (isfinite(w) and isfinite(h) and min(w, h) > 0):
        raise ValueError("expected positive, finite dimensions")
    if round_pad and not isclose(w, h, rel_tol=1e-12):
        raise ValueError("a circular pad needs equal diameters")
    path = _vertices(points)
    a, b = w / 2, h / 2

    def inside(x, y):
        return hypot(x, y) <= a if round_pad else abs(x) <= a and abs(y) <= b

    if not path or not inside(*path[0]):
        raise ValueError("start the path in the pad")
    for i, ((x, y), (u, v)) in enumerate(pairwise(path)):
        if inside(u, v):
            continue
        length = hypot(u - x, v - y)
        dx, dy = (u - x) / length, (v - y) / length
        if round_pad:
            offset = x * dy - y * dx
            t = sqrt(max(0, a * a - offset * offset)) - x * dx - y * dy
            nx, ny = (x + t * dx) / a, (y + t * dy) / a
            edge = "round"
        else:
            tx = (copysign(a, dx) - x) / dx if dx else inf
            ty = (copysign(b, dy) - y) / dy if dy else inf
            t = min(tx, ty)
            nx, ny = (copysign(1, dx), 0) if tx < ty else (0, copysign(1, dy))
            edge = "vertical" if tx < ty else "horizontal"
            if isclose(abs(x + t * dx), a, rel_tol=1e-12) and isclose(
                abs(y + t * dy), b, rel_tol=1e-12
            ):
                edge = "corner"
        angle = abs(degrees(atan2(dx * ny - dy * nx, dx * nx + dy * ny)))
        lead = length - t
        for (p, q), (r, s) in pairwise(path[i + 1:]):
            ux, uy = r - p, s - q
            if dx * ux + dy * uy <= 0 or abs(dx * uy - dy * ux) > hypot(ux, uy) * 1e-10:
                break
            lead += hypot(ux, uy)
        return dict(edge=edge, point=(x + t * dx, y + t * dy), straight=lead,
                    error_degrees=None if edge == "corner" else angle)
    raise ValueError("centreline does not leave the pad")


def copper_notches(ring, *, hole=False):
    """Yield acute void openings on a simple polygon ring of merged copper.

    Either winding is accepted. Supply each interior ring with hole=True.
    Angles on discretized curves depend on the chord tolerance.
    """
    vs = _vertices(ring)
    if vs and vs[0] == vs[-1]:
        vs.pop()
    area2 = sum(x * v - y * u for (x, y), (u, v) in pairwise(vs + vs[:1]))
    if not area2:
        raise ValueError("expected a simple ring of nonzero area")
    sign = 1 if (area2 > 0) != hole else -1
    for i, (x, y) in enumerate(vs):
        prev, nxt = vs[i - 1], vs[(i + 1) % len(vs)]
        dx, dy = x - prev[0], y - prev[1]
        ux, uy = nxt[0] - x, nxt[1] - y
        turn = sign * degrees(atan2(dx * uy - dy * ux, dx * ux + dy * uy))
        if turn < -90 - 1e-7:
            yield (x, y), 180 + turn, min(dist(prev, (x, y)), dist((x, y), nxt))
