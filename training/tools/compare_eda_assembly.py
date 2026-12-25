"""Compare LCEDA BOM and pick-and-place footprints plus actual PCB poses.

Use the same revision and rotation convention. Supply the verified placement
origin in board mil if it differs from (0,0). Placement
Ref X/Y must be in mm and initial.components in mil. No implicit mirroring,
rotation or DNP exemptions. Exit 0 for agreement in these fields, 1 for
review and 2 for incomplete evidence. Keep reports local.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
from pathlib import Path
import sys

try:
    from .compare_eda_boms import load_bom
except ImportError:
    from compare_eda_boms import load_bom


def _table(raw: bytes) -> list[dict[str, str]]:
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    text = raw.decode(encoding)
    if "\0" in text:
        raise ValueError("unexpected NUL in placement table")
    first = text.partition("\n")[0]
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter="\t" if "\t" in first else ",", strict=True)
    if (not reader.fieldnames or not all(k.strip() for k in reader.fieldnames)
            or len(set(reader.fieldnames)) != len(reader.fieldnames)):
        raise ValueError("missing or duplicate placement columns")
    rows = list(reader)
    if not rows or any(None in row or None in row.values() for row in rows):
        raise ValueError("empty placement table or incorrect number of fields")
    return rows


def _ref(text, seen, source):
    if not isinstance(text, str) or not re.fullmatch(r"[^,\s;?]+", text) or text in seen:
        raise ValueError(f"invalid or duplicate {source} designator: {text!r}")
    return text


def _placement(raw: bytes) -> dict[str, dict]:
    rows = _table(raw)
    result = {}
    required = {"Designator", "Footprint", "Ref X", "Ref Y", "Layer", "Rotation"}
    if not required <= set(rows[0]):
        raise ValueError(f"placement table needs {sorted(required)}")
    for row in rows:
        ref = _ref(row["Designator"].strip(), result, "placement")
        if row["Layer"].strip() not in ("T", "B") or not row["Footprint"].strip():
            raise ValueError(f"{ref} needs a T/B layer and a footprint")

        def mm(field: str) -> float:
            value = row[field].strip()
            if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)mm", value):
                raise ValueError(f"{ref} {field} needs a decimal number in mm")
            number = float(value[:-2])
            if not math.isfinite(number):
                raise ValueError(f"{ref} {field} is not finite")
            return number
        if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", row["Rotation"].strip()):
            raise ValueError(f"{ref} needs a rotation in decimal degrees")
        angle = float(row["Rotation"])
        if not math.isfinite(angle):
            raise ValueError(f"{ref} rotation is not finite")
        result[ref] = {"footprint": row["Footprint"].strip(), "x": mm("Ref X"),
                       "y": mm("Ref Y"), "layer": row["Layer"].strip(),
                       "rotation": angle}
    return result


def _components(raw: bytes) -> dict[str, dict]:
    value = json.loads(raw.decode("utf-8-sig"))
    initial = value.get("initial") if isinstance(value, dict) else None
    if not isinstance(initial, dict) or initial.get("unit") != "mil":
        raise ValueError("expected LCEDA initial.unit = mil")
    rows = initial.get("components")
    counts = initial.get("counts")
    if (not isinstance(rows, list) or not rows or not isinstance(counts, dict)
            or type(counts.get("components")) is not int or counts["components"] != len(rows)
            or initial.get("componentsTruncated") is not False
            or type(initial.get("offset")) is not int or initial["offset"] != 0):
        raise ValueError("incomplete board component inventory")
    result = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("expected board component object")
        ref = _ref(row.get("designator"), result, "board")
        if type(row.get("layer")) is not int or row["layer"] not in (1, 2):
            raise ValueError(f"invalid board layer for {ref}")
        coords = (row.get("x"), row.get("y"), row.get("rotation"))
        if not all(type(x) in (int, float) and math.isfinite(x) for x in coords):
            raise ValueError(f"missing or non-finite board placement for {ref}")
        result[ref] = {"x": float(row["x"]) * 0.0254,
                       "y": float(row["y"]) * 0.0254,
                       "layer": {1: "T", 2: "B"}.get(row.get("layer")),
                       "rotation": float(row["rotation"])}
    return result


def compare(bom_path: Path, placement_path: Path, board_path: Path,
            *, coordinate_tolerance_mm: float = 0.001,
            rotation_tolerance_deg: float = 0.01, origin_mil=(0, 0)) -> dict:
    """Report assembly-set and pose differences without assuming DNP intent."""
    if not all(type(v) in (float, int) and math.isfinite(v) and v >= 0
               for v in (coordinate_tolerance_mm, rotation_tolerance_deg)):
        raise ValueError("tolerances must be finite and non-negative")
    if (not isinstance(origin_mil, (list, tuple)) or len(origin_mil) != 2 or
            not all(type(v) in (float, int) and math.isfinite(v) for v in origin_mil)):
        raise ValueError("expected two finite placement origin coordinates in mil")
    ox, oy = (v * .0254 for v in origin_mil)
    bom, bom_info = load_bom(bom_path)
    placement_raw, board_raw = placement_path.read_bytes(), board_path.read_bytes()
    placed = _placement(placement_raw)
    board = _components(board_raw)
    expected, pnp, pcb = set(bom), set(placed), set(board)
    footprints = {}
    for ref in sorted(expected & pnp):
        approved = bom[ref]["Footprint"].strip()
        if not approved:
            raise ValueError(f"missing BOM footprint for {ref}")
        if approved != placed[ref]["footprint"]:
            footprints[ref] = {"bom": approved, "placement": placed[ref]["footprint"]}
    pose_differences = {}
    for ref in sorted(pcb & pnp):
        p, b = placed[ref], board[ref]
        delta_angle = (p["rotation"] % 360 - b["rotation"] % 360 + 180) % 360 - 180
        delta = {"x_mm": p["x"] - (b["x"] - ox), "y_mm": p["y"] - (b["y"] - oy),
                 "rotation_deg": delta_angle, "layer": {"placement": p["layer"], "board": b["layer"]}}
        if (abs(delta["x_mm"]) > coordinate_tolerance_mm or
                abs(delta["y_mm"]) > coordinate_tolerance_mm or
                abs(delta_angle) > rotation_tolerance_deg or
                p["layer"] != b["layer"]):
            pose_differences[ref] = delta
    issues = {
        "bom_missing_from_placement": sorted(expected - pnp),
        "placement_missing_from_bom": sorted(pnp - expected),
        "bom_missing_from_board": sorted(expected - pcb),
        "board_missing_from_bom": sorted(pcb - expected),
        "placement_missing_from_board": sorted(pnp - pcb),
        "board_missing_from_placement": sorted(pcb - pnp),
        "pose_differences": pose_differences,
        "footprint_differences": footprints,
    }
    clean = not any(issues.values())
    return {"status": "passed" if clean else "review",
            "counts": {"bom": len(expected), "placement": len(pnp), "board": len(pcb)},
            "bom_sha256": bom_info["sha256"], "issues": issues,
            "placement_sha256": hashlib.sha256(placement_raw).hexdigest(),
            "board_sha256": hashlib.sha256(board_raw).hexdigest(),
            "origin_mil": list(origin_mil),
            "tolerance": {"coordinate_mm": coordinate_tolerance_mm,
                          "rotation_deg": rotation_tolerance_deg},
            "scope": "BOM vs placement footprint text, three designator sets, placement vs PCB pose only. No library, fitted part, origin or polarity verification.",
            "policy": "An unlisted placement is an assembly discrepancy until an approved variant or DNP rule explains it. This check does not infer intent."}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bom", type=Path, required=True)
    parser.add_argument("--placement", type=Path, required=True)
    parser.add_argument("--board", type=Path, required=True, help="LCEDA readback JSON with initial.components")
    parser.add_argument("--origin-mil", type=float, nargs=2, metavar=("X", "Y"), default=(0, 0),
                        help="verified placement origin in PCB mil, subtracted from board coordinates")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        result = compare(args.bom, args.placement, args.board, origin_mil=args.origin_mil)
        rendered = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.output:
            with args.output.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(rendered)
        else:
            print(rendered, end="")
    except (OSError, ValueError, KeyError, TypeError, OverflowError, csv.Error) as exc:
        print(json.dumps({"status": "incomplete", "reason": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    return int(result["status"] != "passed")


if __name__ == "__main__":
    raise SystemExit(main())
