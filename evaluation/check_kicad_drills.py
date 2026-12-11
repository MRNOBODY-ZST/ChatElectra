"""Compare a KiCad legacy PCB or two-layer EAGLE XML board with a primary PTH + NPTH Excellon pair."""
import argparse
import json
import math
from pathlib import Path
import sys

from drill_excellon import read_drills
from drill_match import compare_holes
from drill_source_eagle import extract_holes as eagle_holes
from drill_source_kicad import extract_holes
from holdout import digest


def source_to_cam(rows, offset):
    """Convert downward legacy KiCad board Y to the declared CAM origin in mm."""
    return [{**row, **{k:[row[k][0]-offset[0],offset[1]-row[k][1]] for k in ("pointMm","endMm") if k in row}}
            for row in rows]


def audit(board, programs, origin, tolerance):
    if origin not in {"board", "aux"}:
        raise ValueError("Expected a board or auxiliary CAM origin")
    if not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("Tolerance must be finite and nonnegative")
    raw = board.read_bytes()
    eagle = board.suffix.lower() == ".brd"
    if eagle and origin != "board":
        raise ValueError("EAGLE requires the board-space CAM origin for this comparison")
    source = eagle_holes(raw) if eagle else extract_holes(raw)
    if source["status"] != "observed":
        raise ValueError("Unsupported PCB drill geometry: "+str(source["unmodeled"]))
    offset = [0.0,0.0] if origin == "board" else source["auxOriginMm"]
    if offset is None:
        raise ValueError("Board has no declared auxiliary origin")
    expected = source["rows"] if eagle else source_to_cam(source["rows"], offset)
    observed, files = [], []
    for file in programs:
        payload = file.read_bytes()
        drilled = read_drills(payload, file.name)
        if drilled["role"] != "primary":
            raise ValueError(f"{file.name}: supplemental via program supplied as a primary drill file")
        observed.extend(drilled["rows"])
        files.append({"name":file.name,"sha256":digest(payload),"hits":len(drilled["rows"]),
                      "plating":drilled["plating"],"dialect":drilled["dialect"]})
    if sorted(x["plating"] for x in files) != ["NPTH","PTH"] or len(set(x["dialect"] for x in files)) != 1:
        raise ValueError("Supply a PTH and NPTH primary drill pair from one fabrication export")
    return {"boardSha256":digest(raw),"programs":files,"camOrigin":origin,"originInBoardMm":offset,
            "axisAndDiameterToleranceMm":tolerance, **compare_holes(expected, observed, tolerance, tolerance)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("drills", type=Path, nargs=2)
    parser.add_argument("--origin", required=True, choices=["board","aux"], help="origin selected at CAM export")
    parser.add_argument("--tolerance-mm", required=True, type=float, help="per-axis and diameter comparison tolerance")
    parser.add_argument("--detail", action="store_true", help="also print each successful match")
    args = parser.parse_args()
    try:
        result = audit(args.board, args.drills, args.origin, args.tolerance_mm)
        if not args.detail:
            result.pop("matches",None)
    except (OSError, TypeError, ValueError, KeyError) as exc:
        result = {"status":"unknown","reason":str(exc)}
    print(json.dumps(result, indent=2, ensure_ascii=False))
    sys.exit(0 if result["status"] == "matched" else 1)
