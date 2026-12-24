"""Screen individual through barrels in a registered two-layer LCEDA Pro CAM export.

This is a copper graph without net names. Opening a barrel edge keeps both
surface rings, holes and all other copper fixed. It does not simulate deleting
a via, refilling, or a current/return path.
"""

import argparse
from collections import Counter, defaultdict
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import warnings
from zipfile import BadZipFile, ZipFile

from gerbonara import graphic_objects as go
from gerbonara.apertures import CircleAperture
from gerbonara.utils import MM
from shapely import STRtree, get_parts, make_valid, union_all
from shapely.errors import GEOSException

from silk_clearance import GUARD_MM, geometry, positive_layer, stroke, through_holes


def require(ok, message):
    if not ok:
        raise ValueError(message)


def one(values, what):
    require(len(values) == 1, f"expected exactly one {what}, found {len(values)}")
    return values[0]


def faces(archive):
    """Accept the reviewed positive, two-sided LCEDA 4.1 one-click profile."""
    layers = {}
    generator = None
    for entry in archive.infolist():
        if entry.is_dir():
            continue
        suffix = Path(entry.filename).suffix.upper()
        require(suffix in {".GTL", ".GBL", ".GTO", ".GBO", ".GTS", ".GBS", ".GTP", ".GBP",
                           ".GKO", ".GDD", ".DRL", ".JSON", ".TXT"},
                "unexpected CAM member, check for additional copper layers")
        if suffix not in (".GTL", ".GBL"):
            continue
        require(suffix not in layers and entry.file_size <= 50_000_000, "ambiguous or large copper")
        source = archive.read(entry).decode("ascii")
        stamp = one(re.findall(r"(?m)^G04 (EasyEDA Pro [^*]+)\*", source), "generator")
        require(stamp.startswith("EasyEDA Pro v4.1.") and (generator is None or stamp == generator),
                "missing or mismatched LCEDA 4.1 copper generator")
        generator = stamp
        config = one(re.findall(r"(?m)^G04 Layer Configs: ([^*]+)\*", source), "layer list")
        require(config == "1,2,3,4,5,6,7,8,9,10,11,13,14,56", "unsupported layer list")
        layers[suffix] = source
    require(set(layers) == {".GTL", ".GBL"}, "both copper layers are required")
    return layers, generator


def groups(source):
    """The Pad and Via groups must account for every flash in file order."""
    kinds = []
    seen = set()
    current = None
    for line in source.splitlines():
        line = line.strip()
        match = re.fullmatch(r"G04 (Pad|Via) (Start|End)\*", line)
        if match:
            name, marker = match.groups()
            if marker == "Start":
                require(not current and name not in seen, "duplicate or nested group")
                current = name
                seen.add(name)
            else:
                require(name == current, "mismatched flash group")
                current = None
        elif current and line and not re.fullmatch(r"G54D\d+\*", line):
            require(re.fullmatch(r"G01X-?\d+Y-?\d+D03\*", line), "non-flash in pad/via group")
            kinds.append(current)
        elif not current and "D03*" in line and not line.startswith(("G04 ", "%")):
            raise ValueError("ungrouped flash")
    require(not current and seen == {"Pad", "Via"} and set(kinds) == seen,
            "missing, empty or unterminated Pad/Via group")
    return kinds


def plotted(source, ext):
    gerber = positive_layer(source, ext, "TopLayer" if ext == ".GTL" else "BottomLayer")
    kinds = iter(groups(source))
    pads, vias, shapes = [], {}, []
    repaired = 0
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        for obj in gerber.objects:
            if isinstance(obj, (go.Line, go.Arc)):
                require(isinstance(obj.aperture, CircleAperture), "noncircular stroke")
            require(not getattr(getattr(obj, "aperture", None), "hole_dia", None),
                    "drilled aperture unsupported")
            parts = [geometry(p) for p in obj.to_primitives(unit=MM)]
            require(parts, "empty plot primitive")
            for i, g in enumerate(parts):
                if not g.is_valid:
                    # A contour can return along the edge of a cut-in.
                    fixed = make_valid(g).buffer(0)
                    require(fixed.equals(g.buffer(0)), "ambiguous region repair")
                    parts[i] = fixed
                    repaired += 1
                require(parts[i].area > 0, "degenerate plot primitive")
            shapes.extend(parts)
            if isinstance(obj, go.Flash):
                kind = next(kinds, None)
                require(kind, "unmatched flash")
                if kind == "Pad":
                    pads.append(union_all(parts))
                else:
                    require(isinstance(obj.aperture, CircleAperture), "noncircular via")
                    xy = (obj.x, obj.y)
                    require(xy not in vias, "duplicate via flash")
                    vias[xy] = obj.aperture.diameter
    require(next(kinds, None) is None, "missing plotted flash")
    return union_all(shapes), pads, vias, repaired


def index_side(side, plot, holes, cuts, erosion):
    """Map each plotted pad and complete drilled wall to one same-face island."""
    copper, pads, vias, repaired = plot
    removed = union_all(cuts)
    islands = list(get_parts((copper - removed).buffer(-erosion)))
    tree = STRtree(islands)
    anchors = Counter()
    walls = {}
    for pad in pads:
        # Erode the pad independently, so even a split flash cannot seed two islands.
        seed = (pad - removed).buffer(-erosion)
        require(not seed.is_empty, f"{side} consumed pad")
        hits = tree.query(seed, predicate="intersects")
        index = one([int(i) for i in hits if (islands[i] & seed).area > 0], f"{side} pad island")
        anchors[(side, index)] += 1
    for h in holes:
        if h["source"] != "PTH":
            continue
        ring = stroke(h["axis"], h["diameter_mm"]/2 + 3 * GUARD_MM).boundary
        i = one(tree.query(ring, predicate="covered_by"), f"{side} annulus for {h['id']}")
        walls[h["id"]] = (side, int(i))
    return walls, anchors, {"islands": len(islands), "pad_flashes": len(pads),
                            "via_flashes": len(vias), "repaired": repaired}, islands


def map_side(side, plot, holes, cuts, erosion):
    return index_side(side, plot, holes, cuts, erosion)[:3]


def classify(edges, anchors, targets):
    """Use the drill identity as edge key. Parallel barrels must stay distinct."""
    adjacency = defaultdict(list)
    for key, (a, b) in edges.items():
        adjacency[a].append((key, b))
        adjacency[b].append((key, a))

    def visit(start, skip):
        stack, seen = [start], {start}
        while stack:
            for ident, v in adjacency[stack.pop()]:
                if ident != skip and v not in seen:
                    seen.add(v)
                    stack.append(v)
        return seen

    result = {}
    for key in targets:
        a, b = edges[key]
        top = visit(a, key)
        if b in top:
            result[key] = {"status": "alternate-barrel-path",
                           "component_pad_flashes": sum(anchors.get(k, 0) for k in top)}
        else:
            bottom = visit(b, key)
            counts = [sum(anchors.get(k, 0) for k in part) for part in (top, bottom)]
            result[key] = {"status": "pad-split" if min(counts) else "padless-side",
                           "split_pad_flashes": counts, "split_islands": [len(top), len(bottom)]}
    return result


def snapshot(plots, holes, cuts, targets, erosion):
    top, left, a = map_side("top", plots[".GTL"], holes, cuts, erosion)
    bottom, right, b = map_side("bottom", plots[".GBL"], holes, cuts, erosion)
    edges = {key: (top[key], bottom[key]) for key in top}
    return {"top": a, "bottom": b}, classify(edges, left + right, targets)


def read_archive(path, no_npth=False):
    data = Path(path).read_bytes()
    with ZipFile(BytesIO(data)) as archive:
        layers, stamp = faces(archive)
        holes, info = through_holes(archive, ("NPTH",) if no_npth else (), stamp)
    require(all(v == stamp for v in info["drill_generators"].values()),
            "drill to copper generator stamp mismatch")
    require(not info["missing_or_empty"] and all(h["source"] != "via-only" for h in holes),
            "missing drill table or via outside main PTH")
    targets = {h["id"]: h for h in holes if "via_id" in h}
    require(targets, "no verified via barrels")
    plots = {ext: plotted(v, ext) for ext, v in layers.items()}
    flashed = plots[".GTL"][2]
    require(flashed == plots[".GBL"][2], "top and bottom via flashes disagree")
    expected = {tuple(h["axis"].coords[0]): h["diameter_mm"] for h in targets.values()}
    require(expected.keys() == flashed.keys() and all(flashed[k] > d + 6*GUARD_MM
            for k, d in expected.items()), "drill to via flash mismatch or inadequate annulus")
    cuts = [stroke(h["axis"], h["diameter_mm"]/2) for h in holes]
    tree = STRtree(cuts)
    for g in cuts:
        require(len(tree.query(g, predicate="dwithin", distance=GUARD_MM)) == 1,
                "overlapping or unresolved drills")
    return hashlib.sha256(data).hexdigest(), plots, holes, cuts, targets, info


def audit(path, no_npth=False):
    digest, plots, holes, cuts, targets, info = read_archive(path, no_npth)
    nominal, rows = snapshot(plots, holes, cuts, targets, 0)
    inset, check = snapshot(plots, holes, cuts, targets, GUARD_MM)
    results = []
    for key, h in targets.items():
        row = dict(rows[key], pth=key, via=h["via_id"], center_mm=list(h["axis"].coords[0]),
                   drill_mm=h["diameter_mm"])
        if rows[key] != check[key]:
            row = {k: row[k] for k in ("pth", "via", "center_mm", "drill_mm")}
            row.update(status="sensitive", nominal=rows[key], inset=check[key])
        results.append(row)
    return {"scope": "two-layer-fixed-copper-only", "sha256": digest,
            "drills": info, "nominal": nominal, "inset_mm": GUARD_MM, "inset": inset,
            "totals": dict(Counter(row["status"] for row in results)), "vias": results}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="LCEDA Pro 4.1 two-layer one-click Gerber ZIP")
    parser.add_argument("--no-npth", action="store_true",
                        help="only when the source confirms zero NPTH and the NPTH table is absent")
    args = parser.parse_args(argv)
    try:
        report = audit(args.archive, args.no_npth)
    except (ValueError, KeyError, OSError, BadZipFile, RuntimeError, GEOSException) as exc:
        parser.error(str(exc))
    print(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
