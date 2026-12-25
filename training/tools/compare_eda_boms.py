"""Compare two LCEDA Pro BOM exports by designator without editing the originals.

Input is a UTF-16 (with BOM) or UTF-8 tab-separated LCEDA manufacturing
export. Exit 0 means the compared fields match, 1 signals differences and
2 means the evidence is incomplete or malformed. Keep reports local.
"""
import argparse
import csv
import hashlib
import io
import json
import re
import sys
from pathlib import Path

FIELDS = ("Comment", "Footprint", "Value", "Manufacturer Part",
          "Manufacturer", "Supplier Part", "Supplier")
COLUMNS = {"No.", "Quantity", "Designator", *FIELDS}


def load_bom(path):
    raw = Path(path).read_bytes()
    codec = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    text = raw.decode(codec)
    if "\0" in text:
        raise ValueError("unexpected NUL in BOM")
    rows = csv.reader(io.StringIO(text, newline=""), delimiter="\t", strict=True)
    keys = next(rows, [])
    if len(keys) != len(COLUMNS) or set(keys) != COLUMNS:
        raise ValueError("expected LCEDA Pro tab-separated BOM columns")
    parts = {}
    count = 0
    for values in rows:
        if not values:
            continue
        if len(values) != len(keys):
            raise ValueError(f"wrong number of fields on line {rows.line_num}")
        row = dict(zip(keys, values))
        refs = [s.strip() for s in row["Designator"].split(",")]
        if row["Quantity"] != str(len(refs)):
            raise ValueError(f"quantity does not match designators on line {rows.line_num}")
        for ref in refs:
            if not re.fullmatch(r"[^,\s;?]+", ref) or ref in parts:
                raise ValueError(f"missing, ambiguous or duplicate designator on line {rows.line_num}")
            parts[ref] = {key: row[key] for key in FIELDS}
        count += 1
    if not parts:
        raise ValueError("no populated BOM rows")
    return parts, {"sha256": hashlib.sha256(raw).hexdigest(),
                   "rows": count, "parts": len(parts)}


def compare(schematic, pcb):
    left, sch_info = load_bom(schematic)
    right, pcb_info = load_bom(pcb)
    changed = {}
    for ref in sorted(left.keys() & right.keys()):
        delta = {key: {"schematic": left[ref][key], "pcb": right[ref][key]}
                 for key in FIELDS if left[ref][key] != right[ref][key]}
        if delta:
            changed[ref] = delta
    only_sch = sorted(left.keys() - right.keys())
    only_pcb = sorted(right.keys() - left.keys())
    return {
        "status": "different" if changed or only_sch or only_pcb else "same-fields",
        "schematic": sch_info, "pcb": pcb_info, "fields": FIELDS,
        "onlySchematic": only_sch, "onlyPcb": only_pcb, "changed": changed,
        "scope": "Exact field text per exported designator. Excludes netlist, DNP, library and physical fit checks.",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("schematic", type=Path, help="schematic manufacturing BOM")
    parser.add_argument("pcb", type=Path, help="PCB manufacturing BOM")
    parser.add_argument("--output", type=Path, help="new local JSON file, fails if it exists")
    args = parser.parse_args(argv)
    try:
        result = compare(args.schematic, args.pcb)
        if args.output:
            with args.output.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        else:
            print(json.dumps(result, ensure_ascii=True, indent=2))
    except (OSError, ValueError, csv.Error) as exc:
        print(f"Cannot compare BOM exports: {exc}", file=sys.stderr)
        return 2
    return int(result["status"] == "different")


if __name__ == "__main__":
    sys.exit(main())
