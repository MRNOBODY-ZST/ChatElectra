"""Screen projections against saved solid return copper in JLCEDA Pro PCB 1.8."""

import math
from pathlib import Path

from pcb_geometry import number, rows_of
from shapely import unary_union
from shapely.geometry import Polygon
from trace_style import read_board


def contour(values):
    """Decode a POURED centre contour. Its coordinates are in units of 10 mil."""
    x, y = map(number, values[:2])
    points = [(10 * x, 10 * y)]
    i = 2
    while i < len(values):
        if values[i] == "L":
            i += 1
        if values[i] == "ARC":
            a, u, v = map(number, values[i + 1 : i + 4])
            if not 0 < abs(a) < 360:
                raise ValueError("填充轮廓圆弧角度无效")
            i += 4
            theta = math.radians(a)
            t = 0.5 / math.tan(theta / 2)
            cx, cy = (x + u) / 2 - (v - y) * t, (y + v) / 2 + (u - x) * t
            # At most 2 degrees per chord, sagitta at most 0.01 mil.
            radius = math.hypot(x - cx, y - cy) * 10
            if radius == 0:
                raise ValueError("填充轮廓圆弧半径为零")
            steps = math.ceil(max(abs(a) / 2, abs(theta) * math.sqrt(radius / 0.08)))
            if steps > 100000:
                raise ValueError("填充圆弧需要过多采样点")
            for step in range(1, steps):
                angle = theta * step / steps
                dx, dy = x - cx, y - cy
                points.append(
                    (
                        10 * (cx + dx * math.cos(angle) - dy * math.sin(angle)),
                        10 * (cy + dx * math.sin(angle) + dy * math.cos(angle)),
                    )
                )
        else:
            u, v = map(number, values[i : i + 2])
            i += 2
        points.append((10 * u, 10 * v))
        x, y = u, v
    if len(points) < 4 or math.dist(points[0], points[-1]) > 0.001:
        raise ValueError("填充轮廓未闭合")
    points[-1] = points[0]
    return points


def solid_region(row, board):
    """Read a single closed POURED region, excluding its boundary stroke."""
    rings = [contour(loop) for loop in row[5]]
    geom = Polygon(rings[0], rings[1:])
    if not geom.is_valid or geom.is_empty or not board.outline.covers(geom):
        raise ValueError(f"填充轮廓无效或越界 {row[1]}")
    return geom


def read_plane(path, board, net, layer=2):
    path = Path(path)
    _, data = read_board(path, board.member if path.suffix.lower() == ".epro" else None)
    rows = rows_of(data)
    ids = {r[1] for r in rows if r[0] == "POUR" and r[3:5] == [net, layer] and r[9][0] == "SOLID"}
    parts = []
    seen = set()
    for row in rows:
        if row[0] != "POURED" or row[2] not in ids or row[4] is not True:
            continue  # thermal spokes are not solid regions
        parts.append(solid_region(row, board))
        seen.add(row[2])
    if not parts or seen != ids:
        raise ValueError(f"缺少第 {layer} 层 {net} 的实填轮廓，请重铺并导出")
    return unary_union(parts)


def projection(plane, geometry):
    """A gap is a review point. Saved geometry alone cannot prove a return path."""
    if geometry.is_empty:
        raise ValueError("空投影")
    margin = geometry.distance(plane.boundary) if plane.covers(geometry) else 0
    return {
        "status": "inside" if margin > 0.02 else "review",
        "marginMil": round(margin, 4),
    }
