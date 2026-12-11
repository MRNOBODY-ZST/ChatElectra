"""Disambiguate through-hole header candidates from archived zero-distance DRC marker coordinates."""

import argparse
from collections import defaultdict
import json
from math import hypot, isfinite
import os
from pathlib import Path

from holdout import ROOT, digest, get_board
from tinyfpga_electrical import BOARD, board_tree, children, one, read_board


CASE = ROOT / "rule-regression"
STAGES = ("original", "before", "source", "copy")
# The KiCad input uses decimal mm; the native importer also rounds mil coordinates.
# 0.0001 mil is 2.54 nm and is recorded with every candidate comparison.
TOLERANCE_MIL = 0.0001


def read_frozen(path, expected):
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if digest(raw) != expected:
        raise ValueError("Frozen evidence checksum differs: " + path.name)
    return json.loads(raw)


def envelopes(raw):
    table = {}
    for module in children(board_tree(raw), "module"):
        (ref,) = [field[2] for field in children(module, "fp_text") if field[1] == "reference"]
        _, mx, my, *mr = one(module, "at")
        if one(module, "layer")[1] != "F.Cu" or any(float(r) % 360 != 0 for r in mr):
            continue
        for pad in children(module, "pad"):
            num, kind, shape = pad[1:4]
            _, dx, dy, *pr = one(pad, "at")
            if (
                kind != "thru_hole"
                or shape not in ("rect", "circle", "oval")
                or any(float(r) % 360 != 0 for r in pr)
                or children(pad, "offset")
            ):
                continue
            _, width, height = one(pad, "size")
            if float(width) != float(height) or float(width) <= 0 or "*.Cu" not in one(pad, "layers"):
                continue
            center = [(float(mx) + float(dx)) / 0.0254, -(float(my) + float(dy)) / 0.0254]
            key = (ref, num)
            # Keep duplicate pads ambiguous, even if their outlines coincide.
            table[key] = None if key in table else (shape, center, float(width) / 0.0508)
    return table


def signed_distance(point, envelope):
    shape, (cx, cy), radius = envelope
    dx, dy = abs(point["x"] - cx), abs(point["y"] - cy)
    if shape == "rect":
        x, y = dx - radius, dy - radius
        return hypot(max(0, x), max(0, y)) + min(max(x, y), 0)
    return hypot(dx, dy) - radius


def compare_markers(markers, candidates, table):
    candidates = sorted(candidates)
    if len(candidates) < 2 or len(set(candidates)) != len(candidates):
        raise ValueError("Expected distinct ambiguous reference candidates")
    checked, supported, excluded = {}, [], []
    for ref in candidates:
        distances = []
        for m in markers:
            envelope = table.get((ref, m["pin"]))
            if not envelope or not all(isfinite(m["pointMil"][k]) for k in ("x", "y")):
                distances.append(None)
            else:
                distances.append(signed_distance(m["pointMil"], envelope))
        checked[ref] = distances
        if any(n is None for n in distances):
            continue
        if any(d > TOLERANCE_MIL for d in distances):
            excluded.append(ref)
        elif len({m["pin"] for m in markers}) >= 2 and any(abs(d) <= TOLERANCE_MIL for d in distances):
            supported.append(ref)
    reference = supported[0] if len(supported) == 1 and len(excluded) == len(candidates) - 1 else None
    return {"reference": reference, "candidateSignedDistancesMil": checked, "markers": markers}


def stage_observation(snapshot, inventory, table):
    owners = inventory["owners"]
    index = {}
    for row in inventory["rows"]:
        key = row["componentId"] + row["padId"]
        if key in index:
            raise ValueError("Ambiguous native pad object ID")
        index[key] = row
    markers = defaultdict(list)
    for violation in snapshot["drc"]:
        objects = dict(violation["objects"])
        if (
            len(violation["objects"]) != 2
            or set(objects) != {"Device", "TH Pad"}
            or (violation["kind"], violation["rule"], violation.get("minDistance"), violation["layers"])
            != ("Other Spacing", "otherClearance", 0, [2])
        ):
            continue
        pad = index[objects["TH Pad"]]
        owner = pad["componentId"]
        if owner == objects["Device"] or owners[owner]["reference"] is not None:
            continue
        markers[owner].append(
            {
                "padId": pad["padId"],
                "pin": pad["pin"],
                "otherObject": objects["Device"],
                "pointMil": violation["position"],
            }
        )
    compared = {
        owner: compare_markers(rows, owners[owner]["candidates"], table)
        for owner, rows in sorted(markers.items())
    }
    assigned = [r["reference"] for r in compared.values() if r["reference"]]
    if len(set(assigned)) != len(assigned):
        raise ValueError("Inconsistent spatial binding across owners")
    return compared


def review(raw, host, prior):
    table = envelopes(raw)
    stages = {}
    for stage in STAGES:
        snapshot = host[stage]
        binding = prior["stages"][stage]
        if (snapshot["boardId"], snapshot["projectLinks"]["project"]) != (
            binding["boardId"],
            binding["project"],
        ):
            raise ValueError("Native marker and pad inventory stage identity differ")
        inventory = prior["inventories"][binding["inventorySha256"]]
        stages[stage] = stage_observation(snapshot, inventory, table)
    if any(rows != stages["source"] for rows in stages.values()):
        raise ValueError("Marker observations changed between native snapshots")
    inventory = prior["inventories"][prior["stages"]["source"]["inventorySha256"]]
    owners = stages["source"]
    rows = [
        {
            "owner": r["componentId"],
            "reference": owners[r["componentId"]]["reference"],
            "pin": r["pin"],
            "padId": r["padId"],
            "nativeNet": r["nativeNet"],
            "nativeSha256": r["nativeSha256"],
        }
        for r in inventory["rows"]
        if r["componentId"] in owners and owners[r["componentId"]]["reference"]
    ]
    _, numbered, _ = read_board(raw)
    for row in rows:
        names = sorted({p["net"] for p in numbered[row["reference"], row["pin"]] if p["net"] is not None})
        row.update(sourceNames=names, matchesSource=names == [row["nativeNet"]])
    unbound = inventory["counts"]["unverified-designator"] - len(rows)
    return {
        "board": BOARD["id"],
        "sourceSha256": digest(raw),
        "stageBindings": prior["stages"],
        "allFourMarkerInventoriesEqual": True,
        "scope": "DRC marker correspondence to outer pad envelopes",
        "toleranceMil": TOLERANCE_MIL,
        "witnesses": owners,
        "rows": rows,
        "counts": {
            "priorUniqueNumbering": inventory["comparablePhysicalPads"],
            "additionalSpatialRows": len(rows),
            "spatialRowsMatchingSourceNet": sum(r["matchesSource"] for r in rows),
            "unlocatedRows": unbound,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    parser.add_argument("--cache", type=Path, default=Path(base) / "ChatElectra" / "holdout-v1")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    result = review(
        get_board(BOARD, args.cache, False),
        read_frozen(
            CASE / "tinyfpga-paired-workbench/trial-3.json",
            "282f14ee2d1eb3c0b44f35ec95d9c1e91a20e828fc3abc3125794043b3381e7c",
        ),
        read_frozen(
            CASE / "tinyfpga-electrical/native-pads-v1.json",
            "b866f8e7c181cae96803d220500623e626d2e1a2f000a5e1ffe94fda5b1c7977",
        ),
    )
    if args.verify and result != json.loads(args.verify.read_bytes()):
        raise ValueError("DRC marker evidence differs from archived result")
    if args.out:
        with args.out.open("x", newline="\n", encoding="utf8") as f:
            f.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(result["counts"]))


if __name__ == "__main__":
    main()
