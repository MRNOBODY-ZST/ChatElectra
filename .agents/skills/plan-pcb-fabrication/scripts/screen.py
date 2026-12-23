"""Read-only FR-4 prototype geometry triage, not a quote or a DRC pass."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from zipfile import BadZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pcb-routing-style/scripts"))
from pcb_geometry import EPS, read_layout

MM = 0.0254
PRICE_CHECK = 0.30 / MM
VIA_GAP = 0.20 / MM


def mm(mils):
    return round(mils * MM, 7)


def screen(board):
    vias = [i for i in board.items if i.kind == "via"]
    lines = [i for i in board.items if i.kind == "line"]
    sizes = Counter((v.drill, 2 * v.radius) for v in vias)
    result = {
        "board": board.summary(),
        "scope": "Two outer layers, design geometry only. Check mask, drill files, process and quote separately.",
        "outlineMm": None,
        "shortSideBelow10OrLongSideAbove100": None,
        "narrowestLine": None,
        "vias": [
            {"drillMm": mm(d), "outerMm": mm(o), "ringMm": mm((o - d) / 2), "count": count}
            for (d, o), count in sorted(sizes.items())
        ],
        "checkSmallHolePrice": [],
        "viaDiameterDifferenceBelow0_10mm": [],
        "viaEdgeGapBelow0_20mm": [],
        "drillTouchesSmd": [],
        "annulusOnlyTouchesSmd": [],
    }
    if board.outline is not None:
        x0, y0, x1, y1 = board.outline.bounds
        size = [x1 - x0, y1 - y0]
        result["outlineMm"] = list(map(mm, size))
        result["shortSideBelow10OrLongSideAbove100"] = (
            min(size) < 10 / MM - EPS or max(size) > 100 / MM + EPS
        )
    if lines:
        line = min(lines, key=lambda i: i.radius)
        result["narrowestLine"] = {"id": line.id, "net": line.net, "widthMm": mm(2 * line.radius)}
    for via in vias:
        if via.drill < PRICE_CHECK - EPS:
            result["checkSmallHolePrice"].append(via.id)
        if 2 * via.radius - via.drill < 0.10 / MM - EPS:
            result["viaDiameterDifferenceBelow0_10mm"].append(via.id)
        for obj in board.nearby(via.geom, via.radius + VIA_GAP):
            distance = via.geom.distance(obj.geom)
            if obj.kind == "via" and via.id < obj.id:
                gap = distance - (via.drill + obj.drill) / 2
                if gap < VIA_GAP - EPS:
                    result["viaEdgeGapBelow0_20mm"].append(
                        {"ids": [via.id, obj.id], "gapMm": mm(gap)}
                    )
            if obj.kind != "pad" or obj.layer not in (1, 2):
                continue
            # The geometry model represents round/oblong pads by a swept axis.
            edge = distance - obj.radius
            if edge > via.radius + EPS:
                continue
            key = "drillTouchesSmd" if edge <= via.drill / 2 + EPS else "annulusOnlyTouchesSmd"
            result[key].append({
                "via": via.id, "viaNet": via.net, "pad": obj.id, "padNet": obj.net,
                "layer": obj.layer, "centerMil": list(via.geom.coords[0]),
                "drillMm": mm(via.drill), "centerOnPad": edge <= EPS,
                "drillClearanceMm": mm(max(0, edge - via.drill / 2)),
            })
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("--pcb", help="Exact .epcb member within a multi-board archive")
    args = parser.parse_args()
    try:
        data = screen(read_layout(args.board, args.pcb))
    except (ValueError, OSError, BadZipFile) as exc:
        parser.error(str(exc))
    print(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))
