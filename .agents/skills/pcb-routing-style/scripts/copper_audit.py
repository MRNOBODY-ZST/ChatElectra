"""Review saved LCEDA copper coverage and registered Gerber via contacts (mil)."""

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import BadZipFile

from pcb_geometry import number, read_layout, rows_of
from plane_projection import solid_region
from shapely import LineString, Point, get_parts, union_all
from trace_style import read_board

TOL = 0.025
PROBE_MIL = 1


def read_fills(path, board):
    """Reconstruct solid pours with their plotted edge width, excluding thermal spokes."""
    member = board.member if path.suffix.lower() == ".epro" else None
    rows = rows_of(read_board(path, member)[1])
    pours = {}
    for row in rows:
        if row[0] != "POUR":
            continue
        if (
            row[1] in pours
            or row[9][0] != "SOLID"
            or row[4] not in (1, 2)
            or not row[3]
        ):
            raise ValueError(f"不支持或重复的铜区 {row[1]}")
        pours[row[1]] = (row[3], row[4], number(row[9][1], positive=True) / 2)
    seen = set()
    non_solid = 0
    fills = defaultdict(list)
    for row in rows:
        if row[0] != "POURED":
            continue
        if row[2] not in pours:
            raise ValueError(f"找不到 {row[1]} 的铺铜定义")
        if row[4] is False:
            non_solid += 1
            continue
        if row[4] is not True:
            raise ValueError(f"未知填充类型 {row[1]}")
        net, layer, radius = pours[row[2]]
        fills[net, layer].append(solid_region(row, board).buffer(radius, quad_segs=64))
        seen.add(row[2])
    if seen != set(pours):
        raise ValueError(f"缺少实填轮廓，请重铺并导出 {sorted(set(pours) - seen)}")
    return {key: union_all(parts) for key, parts in fills.items()}, non_solid


def line_review(board, line, fill, shapes):
    stroke = shapes[line.id]
    result = {
        "id": line.id,
        "net": line.net,
        "layer": line.layer,
        "locked": line.locked,
        "widthMil": line.radius * 2,
        "endsMil": list(map(list, line.geom.coords)),
    }
    if fill is None or not fill.intersects(stroke):
        return dict(result, status="outside")
    peers = [
        i
        for i in board.nearby(line.geom, line.radius + TOL)
        if i.id != line.id
        and i.layer in (0, line.layer)
        and i.net == line.net
        and i.kind != "hole"
        and shapes[i.id].intersects(stroke)
    ]
    terminals = union_all([shapes[i.id] for i in peers if i.kind in ("pad", "via")])
    if terminals.covers(stroke):
        return dict(result, status="inside-terminal")
    if fill.covers(stroke):
        return dict(result, status="covered")

    # Inspect the outward half-disk at each true end. Equal/wider adjoining
    # lines form a bend or branch, and land/via copper can mask the cap.
    caps = []
    for index, xy in enumerate(line.geom.coords):
        end = Point(xy)
        if not fill.covers(end):
            continue
        if any(
            i.kind == "line" and i.radius >= line.radius and i.geom.distance(end) < TOL
            for i in peers
        ):
            continue
        other = line.geom.coords[1 - index]
        scale = line.radius / line.geom.length
        tip = [x + (x - u) * scale for x, u in zip(xy, other)]
        half = LineString([xy, tip]).buffer(line.radius, cap_style="flat")
        cap = end.buffer(line.radius, quad_segs=64).intersection(half)
        visible = cap.difference(fill.buffer(TOL))
        for peer in peers:
            visible = visible.difference(shapes[peer.id].buffer(TOL))
        if visible.area > TOL**2:
            caps.append({"atMil": list(xy), "exposedMil2": round(visible.area, 4)})
    return dict(result, status="exposed-cap" if caps else "partial", caps=caps)


def terminal_review(board):
    """Find whole round-ended lines inside a single same-net land, before drilling."""
    hits, skipped, count = [], [], 0
    for line in board.items:
        if line.kind != "line":
            continue
        if not line.net:
            skipped.append(line.id)
            continue
        count += 1
        for land in board.nearby(line.geom, line.radius):
            if (land.kind not in ("pad", "via") or land.net != line.net
                    or land.layer not in (0, line.layer)):
                continue
            if land.radius:
                # A circle or capsule is convex. Its inner offset must contain
                # both endpoints of the centreline for the complete stroke to fit.
                reach = max(Point(p).distance(land.geom) for p in line.geom.coords)
                margin = land.radius - reach - line.radius
            else:
                # Even when both ends fit, a concave polygon may split the line.
                if not land.geom.covers(line.geom):
                    continue
                margin = line.geom.distance(land.geom.boundary) - line.radius
            if margin >= -TOL:
                hits.append({
                    "id": line.id, "net": line.net, "layer": line.layer,
                    "terminal": land.id, "kind": land.kind,
                    "locked": line.locked, "terminalLocked": land.locked,
                    "widthMil": 2 * line.radius, "lengthMil": line.geom.length,
                    "endsMil": list(map(list, line.geom.coords)),
                    "marginMil": margin,
                    "status": "inside" if margin > TOL else "boundary",
                })
    return {
        "checkedLines": count, "unnamedLines": skipped, "toleranceMil": TOL,
        "candidateLines": len({r["id"] for r in hits if r["status"] == "inside"}),
        "matches": hits,
    }


def via_review(via, layers):
    """Probe only the local connected metal containing the flash, before drilling."""
    radius = via.radius + PROBE_MIL
    ring = via.geom.buffer(radius, quad_segs=64).boundary
    window = via.geom.buffer(radius + PROBE_MIL, quad_segs=64)
    reach = []
    for layer in (1, 2):
        local = layers[layer].intersection(window)
        hits = [g for g in get_parts(local) if g.covers(via.geom)]
        if len(hits) != 1:
            raise ValueError(f"第 {layer} 层孔盘缺失或不唯一 {via.id}")
        reach.append(hits[0].intersection(ring).length / ring.length * 100)
    return {
        "id": via.id,
        "net": via.net,
        "centerMil": list(via.geom.coords[0]),
        "diameterMil": 2 * via.radius,
        "locked": via.locked,
        "topPercent": round(reach[0], 3),
        "bottomPercent": round(reach[1], 3),
        "reviewLayers": [layer for layer, value in enumerate(reach, 1) if value < 1],
    }


def audit(path, gerber=None, member=None, *, terminals=False):
    path = Path(path)
    board = read_layout(path, member)
    errors = set(board.issues) - {"missing-clearance-or-edge-rule"}
    if errors:
        raise ValueError(f"PCB 几何不完整 {sorted(errors)}")
    fills, skipped = read_fills(path, board)
    shapes = {
        i.id: i.geom.buffer(i.radius, quad_segs=64) if i.radius else i.geom
        for i in board.items
    }
    lines = [
        line_review(board, i, fills.get((i.net, i.layer)), shapes)
        for i in board.items
        if i.kind == "line" and i.net in board.pours
    ]
    report = {
        "board": board.summary(),
        "skippedNonSolid": skipped,
        "lineCounts": dict(Counter(r["status"] for r in lines)),
        "linesOnPourNets": lines,
        "viaCheck": None,
    }
    if terminals:
        report["terminalReview"] = terminal_review(board)
    if gerber:
        from gerber_copper import registered_layers

        if skipped:
            raise ValueError(
                "含热连接等非实填图元，无法逐组核对 Gerber，可省略 --gerber 单查实填铜"
            )
        layers = registered_layers(gerber, board, fills, shapes)
        vias = [via_review(i, layers) for i in board.items if i.kind == "via"]
        report["viaCheck"] = {
            "gerberSha256": hashlib.sha256(Path(gerber).read_bytes()).hexdigest(),
            "probeOutsideMil": PROBE_MIL,
            "viaCount": len(vias),
            "reviewIds": [row["id"] for row in vias if row["reviewLayers"]],
            "vias": vias,
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("--pcb", help="PCB member in a multi-board .epro")
    parser.add_argument(
        "--gerber", type=Path, help="also check via rings on both plotted layers"
    )
    parser.add_argument(
        "--terminals", action="store_true",
        help="also screen all named nets for whole strokes inside one pad or via (before drilling)",
    )
    args = parser.parse_args()
    try:
        report = audit(args.board, args.gerber, args.pcb, terminals=args.terminals)
    except (
        OSError,
        BadZipFile,
        ValueError,
        TypeError,
        IndexError,
        ImportError,
        SyntaxError,
        Warning,
    ) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
