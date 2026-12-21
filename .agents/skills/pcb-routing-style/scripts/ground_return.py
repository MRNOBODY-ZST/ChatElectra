"""Estimate a bypass return path on saved two-layer copper, in mil. No field solving."""

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path
from zipfile import BadZipFile

import numpy as np
import shapely as sh
from copper_audit import read_fills
from pcb_geometry import number, read_layout
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra
from trace_style import MM_PER_MIL

GUARD = 0.025  # exclude tangencies and ambiguous polygon boundaries


def copper(path, board, ground):
    fills, skipped = read_fills(path, board)
    if skipped:
        raise ValueError("含未建模的热连接，需另核制造图")
    holes = [
        i.geom.buffer(i.radius, quad_segs=64) for i in board.items if i.kind == "hole"
    ]
    substrate = board.outline.difference(sh.union_all(holes))
    result = []
    for layer in (1, 2):
        pieces = [fills.get((ground, layer), sh.Polygon())]
        for obj in board.by_net[ground]:
            if obj.kind in ("line", "pad", "via") and obj.layer in (0, layer):
                pieces.append(
                    obj.geom.buffer(obj.radius, quad_segs=64)
                    if obj.radius
                    else obj.geom
                )
        result.append(sh.union_all(pieces).intersection(substrate).buffer(-GUARD))
    return result


def grid_graph(layers, bounds, through, pitch, vertical):
    """No edge wrap, no diagonal corner cutting, no jumping sub-grid slits."""
    left, bottom, right, top = bounds
    nx, ny = (
        math.floor((right - left) / pitch) + 1,
        math.floor((top - bottom) / pitch) + 1,
    )
    if nx * ny > 2000000:
        raise ValueError("单层超过 200 万个栅格点，请增大 --grid-mil")
    x = left + pitch * np.arange(nx)
    y = bottom + pitch * np.arange(ny)
    for region in layers:
        sh.prepare(region)
    mask = np.array(
        [sh.contains_xy(region, x[None, :], y[:, None]) for region in layers]
    )
    if not mask.any():
        raise ValueError("栅格没有落入铜内，请核对网络和步长")
    ids = np.full(mask.shape, -1, dtype=np.int32)
    ids[mask] = np.arange(mask.sum(), dtype=np.int32)
    edges = []

    def add(a, b, length):
        edges.append((a, b, np.full(len(a), length)))

    for layer, region in enumerate(layers):
        # A disk at either endpoint covering the entire step certifies its
        # segment. Test all other edges against the actual polygon with holes.
        inner = region.buffer(-1.5 * pitch)
        deep = sh.contains_xy(inner, x[None, :], y[:, None])
        for dx, dy in ((1, 0), (0, 1), (1, 1), (-1, 1)):
            xa, xb = max(0, -dx), nx - max(0, dx)
            p = np.s_[: ny - dy, xa:xb]
            q = np.s_[dy:, xa + dx : xb + dx]
            ok = mask[layer][p] & mask[layer][q]
            if dy and dx:
                ok &= mask[layer][p[0], q[1]] & mask[layer][q[0], p[1]]
            j, i = np.where(ok & ~deep[p] & ~deep[q])
            if len(j):
                a = np.column_stack((x[i + xa], y[j]))
                lines = sh.linestrings(
                    np.stack((a, a + [dx * pitch, dy * pitch]), axis=1)
                )
                ok[j, i] = sh.contains(region, lines)
            add(ids[layer][p][ok], ids[layer][q][ok], pitch * math.hypot(dx, dy))

    def node(obj, layer):
        center = obj.geom.centroid
        i, j = round((center.x - left) / pitch), round((center.y - bottom) / pitch)
        if 0 <= i < nx and 0 <= j < ny and ids[layer, j, i] >= 0:
            point = sh.Point(x[i], y[j])
            join = point if point.equals(center) else sh.LineString([center, point])
            if obj.at((point.x, point.y)) and sh.contains(layers[layer], join):
                return int(ids[layer, j, i])
        raise ValueError(f"无法将 {obj.id} 中心映射到铜内，请减小 --grid-mil")

    bridges = {}
    for item in through:
        k = (node(item, 0), node(item, 1))
        if k in bridges:
            raise ValueError("多孔落在同一节点，请减小 --grid-mil")
        bridges[k] = item
    if bridges:
        a, b = zip(*bridges)
        add(a, b, vertical)
    src, dst, weight = [np.concatenate(col) for col in zip(*edges)]
    graph = coo_matrix((weight, (src, dst)), shape=(mask.sum(),) * 2).tocsr()
    return graph, node, bridges, np.argwhere(mask)


def audit(path, pairs, ground="GND", grid=2.5, vertical=61, member=None):
    number(grid, positive=True)
    number(vertical, positive=True)
    path = Path(path)
    board = read_layout(path, member)
    errors = set(board.issues) - {"missing-clearance-or-edge-rule"}
    if errors or not ground or ground not in board.by_net or not pairs:
        raise ValueError(f"需完整双层几何、有效回流网及端点 {sorted(errors)}")
    for a, b in pairs:
        for pin in (a, b):
            o = board.by_id.get(pin)
            if not o or o.kind != "pad" or o.net != ground or not o.layer or a == b:
                raise ValueError(f"需两个不同的 {ground} 贴片焊盘，检查 {pin}")
    layers = copper(path, board, ground)
    through = [
        i for i in board.by_net[ground] if not i.layer and i.kind in ("pad", "via")
    ]
    bounds = board.outline.bounds
    graph, node, bridges, points = grid_graph(layers, bounds, through, grid, vertical)
    paths = []
    targets = defaultdict(list)
    for a, b in pairs:
        row = {"pins": [a, b], "status": "no-grid-path"}
        paths.append(row)
        targets[b].append(row)

    def terminal(pin):
        obj = board.by_id[pin]
        return node(obj, obj.layer - 1)

    for end, rows in targets.items():
        target = terminal(end)
        dist, prev = dijkstra(
            graph, directed=False, indices=target, return_predecessors=True
        )
        for row in rows:
            current = terminal(row["pins"][0])
            if not np.isfinite(dist[current]):
                continue
            total = float(dist[current])
            switches = []
            walk = [current]
            while current != target:
                nxt = int(prev[current])
                item = bridges.get(tuple(sorted((current, nxt))))
                if item:
                    switches.append(
                        {"id": item.id, "atMil": list(item.geom.centroid.coords[0])}
                    )
                walk.append(nxt)
                current = nxt
            # Check the final polyline independently of the edge prefilter.
            coords = points[walk]
            for run in np.split(coords, np.where(np.diff(coords[:, 0]))[0] + 1):
                xy = run[:, [2, 1]] * grid + bounds[:2]
                if len(xy) > 1 and not sh.contains(
                    layers[run[0, 0]], sh.LineString(xy)
                ):
                    raise ValueError("栅格路径跨越铜边界，需复查原始几何")
            row.update(
                status="estimated",
                planarMm=round((total - vertical * len(switches)) * MM_PER_MIL, 6),
                estimateMm=round(total * MM_PER_MIL, 6),
                transitions=switches,
            )
    return {
        "board": board.summary(),
        "ground": ground,
        "gridMil": grid,
        "verticalTransitionMil": vertical,
        "boundaryGuardMil": GUARD,
        "paths": paths,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("--pcb")
    parser.add_argument("--pair", nargs=2, action="append", required=True)
    parser.add_argument("--grid-mil", type=float, default=2.5)
    parser.add_argument("--vertical-mil", type=float, default=61)
    parser.add_argument("--ground", default="GND")
    args = parser.parse_args()
    try:
        report = audit(
            args.board,
            args.pair,
            args.ground,
            args.grid_mil,
            args.vertical_mil,
            args.pcb,
        )
    except (ValueError, TypeError, IndexError, BadZipFile, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
