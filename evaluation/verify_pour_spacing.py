"""Check the EAGLE polygon override and LCEDA's general track-to-zone spacing independently."""
import argparse
import json
import os
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree

from holdout import MANIFEST, ROOT, digest, get_board, inspect_eagle


def explicit_eagle_pours(raw):
    pours = []
    for signal in ElementTree.fromstring(raw).findall("./drawing/board/signals/signal"):
        for poly in signal.findall("polygon"):
            mm = Decimal(poly.get("isolate", "0"))
            pours.append({
                "net": signal.get("name"), "layer": poly.get("layer"), "isolateMm": poly.get("isolate"),
                "explicitIsolateMil": format(mm / Decimal("0.0254"), "f") if mm.is_finite() and mm > 0 else None,
                "widthMm": poly.get("width"), "rank": poly.get("rank"), "vertexCount": len(poly.findall("vertex")),
            })
    return pours


def track_to_pour(rule, table_name):
    row = rule["row"]
    column = rule["column"]
    table = rule["tables"][table_name]
    matrix = table["content"]
    cells = []
    for a, b in (("Copper/Plane Zone", "Track"), ("Track", "Copper/Plane Zone")):
        if row.count(a) != 1 or column.count(b) != 1:
            raise ValueError("Cannot identify unique track and zone labels")
        i, j = row.index(a), column.index(b)
        if i < len(matrix) and j < len(matrix[i]):
            value = matrix[i][j]
            if type(value) not in (int, float, Decimal) or not Decimal(str(value)).is_finite() or value < 0:
                raise ValueError("Invalid native clearance cell")
            cells.append((i, j, Decimal(str(value))))
    if not cells or len({v for _, _, v in cells}) != 1:
        raise ValueError("Missing or conflicting native track/zone cells")
    if rule["unit"] not in ("mm", "mil"):
        raise ValueError("Unknown native rule unit")
    mil = cells[0][2] / (Decimal("0.0254") if rule["unit"] == "mm" else Decimal(1))
    return {"table": table_name, "tableStatus": table.get("status"), "nativeUnit": rule["unit"],
            "cells": [{"row": i, "column": j, "value": str(v)} for i, j, v in cells], "clearanceMil": str(mil)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, default=Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache")
                        / "ChatElectra" / "holdout-v1")
    args = parser.parse_args()
    snapshot = json.loads((ROOT / "outline-regression/copper-gap/spacing-snapshot.json").read_text(encoding="utf8"),
                          parse_float=Decimal)
    board = next(b for b in MANIFEST["boards"] if b["id"] == "qwiic-twist")
    checked = get_board(board, args.cache_dir, False)
    mask = inspect_eagle(checked, board["targetNet"])[2].encode()
    if digest(mask) != snapshot["maskedSha256"]:
        raise ValueError("Mask differs from the native observation")
    print(json.dumps({"maskedSha256": digest(mask), "sourcePolygons": explicit_eagle_pours(mask),
                      "nativeGeneralTrackToZone": track_to_pour(snapshot["rule"], "1")}, indent=2))
