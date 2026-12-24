"""Read-only LCEDA assembly-variant audit for native, all-component placement exports."""

import argparse
import csv
import hashlib
from importlib.util import module_from_spec, spec_from_file_location
import json
import math
from pathlib import Path
import zipfile


_source = Path(__file__).resolve().parents[4] / "companion/manufacturing.py"
_spec = spec_from_file_location("chatelectra_manufacturing", _source)
native = module_from_spec(_spec)
_spec.loader.exec_module(native)
require = native.require


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unique(rows, key):
    output = {}
    for row in rows:
        ref = row[key]
        require(isinstance(ref, str) and ref and ref.strip() == ref and ref not in output,
                f"Missing, padded or duplicate designator {ref!r}")
        output[ref] = row
    return output


def checked_object(fields):
    result = dict(fields)
    require(len(fields) == len(result), "Duplicate JSON field")
    return result


def audit(folder, assembly, variant, smt=None):
    raw_board, raw_intent = assembly.read_bytes(), variant.read_bytes()
    board = json.loads(raw_board, object_pairs_hook=checked_object)
    intent = json.loads(raw_intent, object_pairs_hook=checked_object)
    require(board["schema"] == "chatelectra.assembly/1" and board["unit"] == "mil"
            and board["copperLayerIds"] == [1, 2], "Expected two-layer assembly snapshot in mil")
    require(intent["schema"] == "chatelectra.variant/1", "Unexpected variant schema")
    for key in ("projectId", "boardId", "revision"):
        require(isinstance(board[key], str) and board[key].strip() and board[key] == intent[key],
                f"Variant does not match snapshot {key}")

    paths = {"snapshot": assembly, "variant": variant, "placement": folder / "pick-and-place.csv",
             "bom": folder / "eda-bom.csv", "gerber": folder / "gerber.zip"}
    if smt is not None:
        paths["smt"] = smt
    source = {key: digest(path) for key, path in paths.items()}
    require(hashlib.sha256(raw_board).hexdigest() == source["snapshot"]
            and hashlib.sha256(raw_intent).hexdigest() == source["variant"],
            "Inputs changed during read")
    actual = unique(board["components"], "designator")
    design = unique(intent["parts"], "designator")
    placement = unique(native.table(paths["placement"]), "Designator")
    bill = native.inventory(native.table(paths["bom"]), grouped=True)
    require(actual and actual.keys() == design.keys() == placement.keys(),
            "Snapshot, process list and unfiltered placement must cover the same board")
    groups = {"SMT": [], "THT": [], "DNP": []}
    for ref, part in design.items():
        process = part["process"]
        require(process in groups, "Unknown assembly process for " + ref)
        groups[process].append(ref)
    require(set(bill) == set(groups["SMT"] + groups["THT"]),
            "Native BOM differs from approved fitted set")
    for ref, item in actual.items():
        expected, row = design[ref], placement[ref]
        require(None not in row and None not in row.values(), "Malformed placement row " + ref)
        require(expected["device"].strip() and expected["device"] == row["Device"]
                and expected["footprint"].strip() and expected["footprint"] == row["Footprint"],
                "Device or footprint differs for " + ref)
        require(row["SMD"] in ("Yes", "No"), "Unsupported SMD flag for " + ref)
        if ref in bill:
            require(bill[ref]["Manufacturer Part"] == expected["device"]
                    and bill[ref]["Footprint"] == expected["footprint"], "BOM differs for " + ref)
            require((expected["process"] == "SMT") == (row["SMD"] == "Yes"), "SMD differs for " + ref)
        require(item["layer"] in (1, 2) and row["Layer"] == {1: "T", 2: "B"}[item["layer"]],
                "Wrong face for " + ref)
        delta = (float(row["Rotation"]) - item["rotation"] + 180) % 360 - 180
        require(abs(delta) <= .01, "Rotation differs for " + ref)
        for axis in ("x", "y"):
            mm = native.millimetres(row["Ref " + axis.upper()])
            require(math.isfinite(item[axis]) and abs(item[axis] * .0254 - mm) <= .001,
                    "Reference coordinate differs for " + ref)
    if smt is not None:
        subset = unique(native.table(smt), "Designator")
        require(subset == {ref: placement[ref] for ref in groups["SMT"]},
                "SMT rows differ from the approved subset of native placement")
    fab = native.fabrication(paths["gerber"], board["nonPlatedRoundHolesMil"])
    require(all(digest(paths[k]) == v for k, v in source.items()), "Files changed during audit")
    return {"status": "matched", "boardId": board["boardId"], "revision": board["revision"],
            "sha256": source, "boardCount": len(actual), "bomCount": len(bill),
            "process": {key: sorted(refs) for key, refs in groups.items()},
            "excludeFromSMT": sorted(groups["THT"] + groups["DNP"]),
            "smtSubsetChecked": smt is not None, "fabrication": fab,
            "scope": "Native placement, fitted BOM, NPTH and layer inventory only. Verify paste and assembly separately."}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Exports with native placement, BOM and Gerber zip")
    parser.add_argument("assembly", type=Path, help="Reopened assembly-board.json in mil")
    parser.add_argument("variant", type=Path, help="Independent chatelectra.variant/1 plan for every board ref")
    parser.add_argument("--smt", type=Path, help="Optional unchanged SMT rows from native placement, in mm")
    args = parser.parse_args(argv)
    try:
        report = audit(args.folder, args.assembly, args.variant, args.smt)
    except (OSError, csv.Error, KeyError, TypeError, IndexError, AttributeError, ValueError,
            OverflowError, zipfile.BadZipFile) as exc:
        print(json.dumps({"status": "review", "reason": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
