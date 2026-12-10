"""Prepare the preregistered Key-Gle native mask and a separate local validation reference."""
import argparse
from collections import defaultdict
from copy import copy
from decimal import Decimal
import io
import json
import math
import os
from pathlib import Path
import shutil
import sys
import tempfile
from zipfile import BadZipFile, ZipFile

from native_source_preflight import CASE, digest, inspect_package, load_sources


def rotate(point, angle):
    x, y = point
    t = math.radians(angle)
    return x * math.cos(t) - y * math.sin(t), x * math.sin(t) + y * math.cos(t)


def placed_point(point, component):
    x, y = point
    if component[3] == 2:
        y = -y
    elif component[3] != 1:
        raise ValueError("Unsupported component mounting side")
    x, y = rotate((x, y), component[6])
    return component[4] + x, component[5] + y


def pad_geometry(pad, component=None):
    """Return the pin center and physical copper outline in native board mil."""
    cx, cy = pad[6:8]
    shape = pad[10]
    layer = pad[4]
    center = (cx, cy)
    if layer not in (1, 2, 12) or pad[11]:
        raise ValueError("Unsupported native pad layer or per-layer shape")
    if component:
        if component[3] == 2 and layer in (1, 2):
            layer = 3 - layer
        center = placed_point(center, component)
    if shape[0] == "ELLIPSE" and shape[1] == shape[2]:
        return {"id": pad[1], "center": center, "layer": layer, "radius": shape[1] / 2}
    if shape[0] == "RECT" and (len(shape) == 3 or shape[3] == 0):
        w, h = shape[1] / 2, shape[2] / 2
        local = [rotate(xy, pad[8]) for xy in ((-w, -h), (w, -h), (w, h), (-w, h))]
        polygon = [(cx + x, cy + y) for x, y in local]
    elif shape[0] == "POLY" and pad[8] == 0:
        # The frozen QFN's only custom pad is a closed line chain.
        data = shape[1]
        if len(data) < 9 or data[2] != "L" or data[:2] != data[-2:]:
            raise ValueError("Unsupported custom pad outline")
        coords = data[:2] + data[3:-2]
        if len(coords) % 2 or any(not isinstance(v, (float, int)) for v in coords):
            raise ValueError("Unsupported custom pad vertex")
        polygon = [(cx + x, cy + y) for x, y in zip(coords[::2], coords[1::2])]
    else:
        raise ValueError("Unsupported native pad shape")
    if component:
        polygon = [placed_point(point, component) for point in polygon]
    return {"id": pad[1], "center": center, "layer": layer, "polygon": polygon}


def source_pads(rows, package):
    assignments = {r[3]: r[8] for r in rows if r[0] == "ATTR" and r[7] == "Footprint"}
    library = {}
    for fp in set(assignments.values()):
        doc = [json.loads(line) for line in package.read(f"FOOTPRINT/{fp}.efoo").splitlines() if line.strip()]
        origins = [r[1:3] for r in doc if r and r[0] == "CANVAS"]
        if origins != [[0, 0]]:
            raise ValueError("Unsupported footprint origin")
        library[fp] = [r for r in doc if r and r[0] == "PAD"]
    pads = []
    for component in (r for r in rows if r[0] == "COMPONENT"):
        for pad in library[assignments[component[1]]]:
            shape = pad_geometry(pad, component)
            shape["id"] = component[1] + pad[1]
            pads.append(shape)
    pads.extend(pad_geometry(r) for r in rows if r[0] == "PAD")
    pin_ids = {p["id"] for p in pads}
    if len(pin_ids) != len(pads) or any(r[1] + r[4] not in pin_ids for r in rows if r[0] == "PAD_NET"):
        raise ValueError("Unresolved source pad geometry")
    return pads


def point_clearance(point, pad):
    if "radius" in pad:
        return max(0, math.dist(point, pad["center"]) - pad["radius"])
    polygon = pad["polygon"]
    x, y = point
    inside = False
    nearest = math.inf
    for (ax, ay), (bx, by) in zip(polygon, polygon[1:] + polygon[:1]):
        dx, dy = bx - ax, by - ay
        if dx == 0 and dy == 0:
            continue
        t = max(0, min(1, ((x-ax)*dx + (y-ay)*dy) / (dx*dx + dy*dy)))
        nearest = min(nearest, math.hypot(x - ax - t*dx, y - ay - t*dy))
        if (ay > y) != (by > y) and x < ax + (y-ay)*dx/dy:
            inside = not inside
    return 0 if inside else nearest


def choose_segment(rows, pads, nets):
    copper_layers = {r[1] for r in rows if r[0] == "LAYER" and r[2] in ("TOP", "BOTTOM", "SIGNAL")}
    lines = [r for r in rows if r[0] == "LINE" and r[3] in nets and r[4] in copper_layers]
    if len({r[1] for r in lines}) != len(lines):
        raise ValueError("Duplicate native LINE ID")
    joins = defaultdict(set)
    for r in lines:
        if r[5:7] != r[7:9]:
            for endpoint in (r[5:7], r[7:9]):
                joins[r[3], r[4], r[9], tuple(endpoint)].add(r[1])
    vias = []
    for via in (r for r in rows if r[0] == "VIA"):
        if via[4] != "" or not 0 < via[7] < via[8]:
            raise ValueError("Unsupported Key-Gle through-via stack")
        vias.append({"center": tuple(via[5:7]), "radius": via[8] / 2, "layer": 12})
    candidates = []
    for r in lines:
        a, b, width = tuple(r[5:7]), tuple(r[7:9]), r[9]
        if len(r) != 11 or r[2] != 0 or r[10] != 0 or width <= 0:
            continue
        if (a[0] == b[0]) == (a[1] == b[1]):
            continue
        left = joins[r[3], r[4], width, a] - {r[1]}
        right = joins[r[3], r[4], width, b] - {r[1]}
        if not left or not right or len(left | right) < 2:
            continue
        # An end cap touching a pad or via is already a pad/via contact,
        # including copper reached inside a pad away from the pin's center.
        if any(point_clearance(p, obj) <= width / 2 + 1e-8 for p in (a, b)
               for obj in pads + vias if obj["layer"] in (12, r[4])):
            continue
        lo, hi = sorted((a, b))
        axis = 1 if lo[0] == hi[0] else 0
        length = Decimal(str(hi[axis])) - Decimal(str(lo[axis]))
        key = (-length, r[3], r[4], lo, hi, r[1])
        candidates.append((key, r))
    if not candidates:
        return None, 0
    return min(candidates, key=lambda item: item[0])[1], len(candidates)


def exact_removal(before, removed):
    lines = before.splitlines(keepends=True)
    matches = [i for i, line in enumerate(lines) if line.strip() and json.loads(line) == removed]
    if len(matches) != 1:
        raise ValueError("Selected record is missing or ambiguous")
    return b"".join(lines[:matches[0]] + lines[matches[0]+1:])


def compare_packages(original, masked, pcb_path, removed):
    """Read both final artifacts independently, including every ZIP member."""
    with ZipFile(io.BytesIO(original)) as full, ZipFile(io.BytesIO(masked)) as gap:
        names = full.namelist()
        if len(set(names)) != len(names) or names != gap.namelist() or full.comment != gap.comment:
            raise ValueError("Archive member layout changed")
        for name in names:
            before, after = full.read(name), gap.read(name)
            expected = exact_removal(before, removed) if name == pcb_path else before
            if after != expected:
                raise ValueError(f"Unexpected native file change: {name}")
        full_pcb, gap_pcb = full.read(pcb_path), gap.read(pcb_path)
    return {"archiveMembersCompared": len(names), "unchangedMembers": len(names) - 1,
            "removedPcbRecords": 1, "maskedPcbSha256": digest(gap_pcb),
            "sourcePcbSha256": digest(full_pcb)}


def cross_check_host(raw, rows, pads, captured):
    if captured["sourceSha256"] != digest(raw):
        raise ValueError("Original-host capture belongs to another source package")
    host = captured["host"]
    # The native primitive enumeration also returns pads on components.
    pad_by_id = {}
    for p in host["pins"] + host["standalone"]:
        previous = pad_by_id.setdefault(p["id"], p)
        if any(p[k] != previous[k] for k in ("x", "y", "layer")):
            raise ValueError("Native pad readbacks disagree on location or layer")
    if set(pad_by_id) != {p["id"] for p in pads}:
        raise ValueError("Original-host and source pad sets differ")
    maximum = 0.0
    for p in pads:
        actual = pad_by_id[p["id"]]
        error = max(abs(a-b) for a, b in zip(p["center"], (actual["x"], actual["y"])))
        # The pinned host pin API reports board coordinates rounded to 0.1 mil.
        if error > 0.0500001 or actual["layer"] != p["layer"]:
            raise ValueError("Physical pad transform differs from original-host readback")
        maximum = max(maximum, error)
    vias = {v["id"]: v for v in host["vias"]}
    source_vias = [r for r in rows if r[0] == "VIA"]
    if len(vias) != len(host["vias"]) or set(vias) != {r[1] for r in source_vias}:
        raise ValueError("Original-host and source via sets differ")
    for via in source_vias:
        v = vias[via[1]]
        if v["net"] != via[3] or math.dist(via[5:7], (v["x"], v["y"])) > 1e-6:
            raise ValueError("Via location or net differs from original-host readback")
    source_lines = [r for r in rows if r[0] == "LINE"]
    lines = {r["id"]: r for r in host["lines"]}
    if set(lines) != {r[1] for r in source_lines} or len(lines) != len(host["lines"]):
        raise ValueError("Original-host and source LINE sets differ")
    for r in source_lines:
        actual = lines[r[1]]
        if (actual["locked"] is not bool(r[10]) or actual["layer"] != r[4] or actual["net"] != r[3]
                or abs(actual["width"] - r[9]) > 1e-6 or math.dist(actual["a"], r[5:7]) > 1e-6
                or math.dist(actual["b"], r[7:9]) > 1e-6):
            raise ValueError("Source LINE differs from original-host geometry or lock state")
    return {"padCentersAndLayers": len(pads), "maxPadAxisDifferenceMil": round(maximum, 7),
            "viaCentersAndNets": len(vias), "lineGeometriesAndLocks": len(lines)}


def build_mask(raw, manifest, captured=None):
    info = inspect_package(raw, manifest)
    pcb_path = f"PCB/{info['project']['pcbUuid']}.epcb"
    with ZipFile(io.BytesIO(raw)) as original:
        if len(set(original.namelist())) != len(original.namelist()):
            raise ValueError("Duplicate native member")
        pcb = original.read(pcb_path)
        rows = [json.loads(line) for line in pcb.splitlines() if line.strip()]
        pads = source_pads(rows, original)
        line, eligible = choose_segment(rows, pads, manifest["lowSpeedNetsForFutureMask"])
        evidence = {"eligibleSegments": eligible, "checkedPhysicalPads": len(pads),
                    "checkedThroughVias": sum(r[0] == "VIA" for r in rows), "sourceSha256": digest(raw)}
        if captured is not None:
            evidence["sourceToHost"] = cross_check_host(raw, rows, pads, captured)
        if line is None:
            return None, {**evidence, "status": "no-eligible-segment"}
        output = io.BytesIO()
        with ZipFile(output, "w") as masked:
            masked.comment = original.comment
            for entry in original.infolist():
                data = exact_removal(pcb, line) if entry.filename == pcb_path else original.read(entry)
                masked.writestr(copy(entry), data)
    masked = output.getvalue()
    comparison = compare_packages(raw, masked, pcb_path, line)
    return masked, {**evidence, **comparison, "status": "masked-source-verified",
                    "pcbPath": pcb_path, "referenceRecord": line, "maskedSha256": digest(masked)}


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    manifest = json.loads((CASE / "key-gle.json").read_text(encoding="utf-8"))
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, default=Path(base) / "ChatElectra" / "native-holdout"
                        / manifest["id"] / manifest["revision"])
    parser.add_argument("--export", type=Path, required=True, help="New trial root for separate solver/ and validator/ files")
    parser.add_argument("--original-host", type=Path, help="Corroborate against a previously saved original-board readback")
    args = parser.parse_args()
    raw = load_sources(args.cache_dir, manifest, fetch=False)
    captured = json.loads(args.original_host.read_text(encoding="utf-8")) if args.original_host else None
    masked, result = build_mask(raw, manifest, captured)
    dest = args.export.resolve()
    if dest.exists():
        raise ValueError("Choose a new trial root; existing trial data is preserved")
    dest.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as temporary:
        staging = Path(temporary) / "trial"
        private = staging / "validator"
        private.mkdir(parents=True)
        write_json(private / "reference.json", result)
        if masked is not None:
            solver = staging / "solver"
            solver.mkdir()
            (solver / "key-gle-masked.epro").write_bytes(masked)
            for filename in ("LICENSE", "NOTICE.md"):
                shutil.copyfile(args.cache_dir / filename, solver / filename)
            attribution = (f"Key-Gle by {manifest['author']}.\nSource: https://github.com/{manifest['repository']}"
                           f"/tree/{manifest['revision']}/hardware\nChatElectra evaluation modification: one PCB trace"
                           " record removed. Hardware licensed CC BY-SA 4.0. See LICENSE and NOTICE.md.\n")
            (solver / "ATTRIBUTION.txt").write_text(attribution, encoding="utf-8")
            line = result["referenceRecord"]
            write_json(solver / "input.json", {"file": "key-gle-masked.epro", "sha256": digest(masked),
                       "net": line[3], "layer": line[4], "maxWallSeconds": 120, "maxCandidates": 2, "maxReplans": 1})
        staging.rename(dest)
    print(json.dumps({k: v for k, v in result.items() if k not in ("referenceRecord", "pcbPath")}, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, BadZipFile) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
