"""Measure LCEDA Pro silk against same-side mask openings and, optionally, through drills."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import warnings
from zipfile import ZipFile

from gerbonara import GerberFile, graphic_objects as go, graphic_primitives as gp
from gerbonara.apertures import CircleAperture
from gerbonara.utils import MM
from shapely import STRtree, affinity, get_parts
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import nearest_points, unary_union


LAYERS = {"GTO": "TopSilkscreenLayer", "GTS": "TopSolderMaskLayer",
          "GBO": "BottomSilkscreenLayer", "GBS": "BottomSolderMaskLayer"}
CHORD_MM = 0.00002
GUARD_MM = 0.0002  # numerical review band, not a fabrication rule
COMMAND = re.compile(r"G(?:36|37|75)|G54D\d+|G01X-?\d+Y-?\d+D0[123]"
                     r"|G0[23]X-?\d+Y-?\d+I-?\d+J-?\d+D01")


def steps(radius, angle):
    if not math.isfinite(radius) or radius <= 0 or not angle:
        raise ValueError("degenerate arc")
    step = 2 * math.acos(1 - min(0.001, CHORD_MM / radius))
    return math.ceil(abs(angle) / step)


def arc_points(a, b, center, clockwise):
    r = math.dist(a, center)
    if abs(r - math.dist(b, center)) > CHORD_MM:
        raise ValueError("inconsistent arc radii")
    cx, cy = center
    start = math.atan2(a[1] - cy, a[0] - cx)
    end = math.atan2(b[1] - cy, b[0] - cx)
    sign = -1 if clockwise else 1
    sweep = sign * (math.tau if a == b else (sign * (end - start)) % math.tau)
    n = steps(r, sweep)
    yield a
    for i in range(1, n):
        theta = start + sweep * i / n
        yield cx + r * math.cos(theta), cy + r * math.sin(theta)
    yield b


def stroke(path, radius):
    return path.buffer(radius, quad_segs=steps(radius, math.pi / 2))


def geometry(p):
    if not p.polarity_dark:
        raise ValueError("clear primitive")
    if isinstance(p, gp.Circle):
        return stroke(Point(p.x, p.y), p.r)
    if isinstance(p, gp.Rectangle):
        if min(p.w, p.h) <= 0:
            raise ValueError("degenerate rectangle")
        rect = box(p.x - p.w/2, p.y - p.h/2, p.x + p.w/2, p.y + p.h/2)
        return affinity.rotate(rect, p.rotation, origin=(p.x, p.y), use_radians=True)
    if isinstance(p, gp.ArcPoly):
        points = [p.outline[0]]
        for a, b, (cw, center) in p.segments:
            if cw is not None:
                points.extend(list(arc_points(a, b, center, cw))[1:-1])
            points.append(b)
        return Polygon(points)
    if isinstance(p, (gp.Line, gp.Arc)):
        a, b = (p.x1, p.y1), (p.x2, p.y2)
        path = (list(arc_points(a, b, (p.cx, p.cy), p.clockwise))
                if isinstance(p, gp.Arc) else [a, b])
        return stroke(LineString(path), p.width / 2)
    raise ValueError(f"unsupported primitive {type(p).__name__}")


RECT_MACRO = "AMRect*21,1,$1,$2,0,0,$3*"
RECT_ADD = re.compile(r"ADD\d+Rect,(\d+(?:\.\d+)?)X(\d+(?:\.\d+)?)X(-?\d+(?:\.\d+)?)\*")


def check_rectangles(params, ext):
    """Accept only LCEDA's positive, centred 21 macro, with three literal arguments."""
    declared = False
    for param in params:
        if param == RECT_MACRO:
            if declared:
                raise ValueError(f"{ext} duplicate Rect definition")
            declared = True
        elif re.match(r"ADD\d+Rect", param):
            definition = RECT_ADD.fullmatch(param)
            if not declared or not definition:
                raise ValueError(f"{ext} unsupported Rect aperture")
            width, height, angle = map(float, definition.groups())
            if not (0 < width < 10000 and 0 < height < 10000 and abs(angle) <= 360):
                raise ValueError(f"{ext} invalid Rect dimensions or angle")


def check_polygon_macros(params, ext):
    """Validate LCEDA's literal, dark, closed outline apertures before parsing."""
    names = set()
    allowed = set()
    for param in params:
        if param.startswith("AMPolygonMacro"):
            match = re.fullmatch(r"AM(PolygonMacro[1-9][0-9]*)\*4,1,([0-9]{1,4}),([^*]+),0\*", param)
            if not match or match[1] in names:
                raise ValueError(f"{ext} unsupported or repeated polygon macro")
            n = int(match[2])
            fields = match[3].split(",")
            if (not 3 <= n <= 5000 or len(fields) != 2 * (n + 1)
                    or not all(re.fullmatch(r"-?[0-9]{1,4}(?:\.[0-9]{1,6})?", v) for v in fields)):
                raise ValueError(f"{ext} invalid polygon count or coordinates")
            points = [(float(x), float(y)) for x, y in zip(fields[::2], fields[1::2])]
            if points[0] != points[-1] or len(set(points[:-1])) != n:
                raise ValueError(f"{ext} open or repeated polygon points")
            shape = Polygon(points)
            if not shape.is_valid or shape.area <= 0:
                raise ValueError(f"{ext} degenerate or self-intersecting polygon")
            names.add(match[1])
            allowed.add(param)
        elif re.match(r"ADD[0-9]+PolygonMacro", param):
            add = re.fullmatch(r"ADD[0-9]+(PolygonMacro[1-9][0-9]*)\*", param)
            if not add or add[1] not in names:
                raise ValueError(f"{ext} unsupported polygon aperture")
    return allowed


def positive_layer(source, ext, layer_name):
    """Limit interpretation to the tested positive, untransformed metric dialect."""
    if re.findall(r"(?m)^G04 Layer: ([^*]+)\*", source) != [layer_name]:
        raise ValueError(f"{ext} layer mismatch")
    if re.findall(r"(?m)^G04 Scale: ([^*]+)\*", source) != [
            "100 percent, Rotated: No, Reflected: No"]:
        raise ValueError(f"{ext} transform unknown")
    data = re.sub(r"G04[^*]*\*", "", source).strip()
    params = re.findall(r"%([^%]+)%", data)
    check_rectangles(params, ext)
    polygons = check_polygon_macros(params, ext)
    if (params.count("MOMM*") != 1 or params.count("FSLAX45Y45*") != 1
            or any(not (x in ("MOMM*", "FSLAX45Y45*", "LPD*", RECT_MACRO)
                        or x in polygons or x.startswith(("ADD", "AMRoundRect*", "AMOval*"))) for x in params)):
        raise ValueError(f"{ext} unsupported units, format, polarity or parameter")
    body = re.sub(r"%[^%]+%", "", data).strip()
    commands = [cmd.strip() for cmd in body.split("*")]
    if (commands[-2:] != ["M02", ""] or body.count("G36*") != body.count("G37*")
            or not all(COMMAND.fullmatch(cmd) for cmd in commands[:-2])):
        raise ValueError(f"{ext} unsupported command or incomplete layer")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        return GerberFile.from_string(source)


def layer(source, ext, *, expect_empty=False):
    gerber = positive_layer(source, ext, LAYERS[ext])
    if expect_empty:
        # An explicitly unused face still needs an intact, matching Gerber.
        # A move without exposure or an empty region is not an unused face.
        data = re.sub(r"G04[^*]*\*|%[^%]+%", "", source).strip()
        body = [s.strip() for s in data.split("*")[:-2]]
        if (ext not in ("GTO", "GBO") or gerber.objects
                or any(not re.fullmatch(r"G75|G54D\d+", cmd) for cmd in body)):
            raise ValueError(f"{ext} expected an empty silk program")
        return None
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        shapes = []
        for obj in gerber.objects:
            if isinstance(obj, (go.Line, go.Arc)) and not isinstance(obj.aperture, CircleAperture):
                raise ValueError(f"{ext} noncircular stroke")
            group = [geometry(p) for p in obj.to_primitives(unit=MM)]
            if not group or any(not g.is_valid or not g.area > 0 for g in group):
                raise ValueError(f"{ext} invalid geometry")
            shapes.extend(group)
        if not shapes:
            raise ValueError(f"{ext} empty layer")
        return unary_union(shapes)


def measure(silk, mask, minimum):
    gap = silk.distance(mask)
    overlap = silk.intersection(mask)
    near = nearest_points(silk, mask)
    if not overlap.is_empty or gap < minimum - GUARD_MM:
        status = "conflict"
    elif gap <= minimum + GUARD_MM:
        status = "review"
    else:
        status = "clear"
    return {"status": status, "gap_mm": gap, "overlap_mm2": overlap.area,
            "nearest_silk_mask_mm": [(p.x, p.y) for p in near],
            "contact_bounds_mm": None if overlap.is_empty else overlap.bounds}


DRILL_ROLES = ("PTH", "NPTH", "via-only")


def through_holes(archive, absent, generator):
    """Use the repository's explicit-decimal parser only for opt-in drill checks."""
    from importlib.util import module_from_spec, spec_from_file_location

    source = Path(__file__).resolve().parents[4] / "evaluation/drill_excellon.py"
    spec = spec_from_file_location("drill_excellon", source)
    reader = module_from_spec(spec)
    spec.loader.exec_module(reader)
    programs, generators = {}, {}
    for entry in archive.infolist():
        if not entry.filename.lower().endswith(".drl"):
            continue
        if entry.file_size > 50_000_000:
            raise ValueError("drill member exceeds supported size")
        data = archive.read(entry)
        # Reject excess precision before float conversion could alias distinct via hits.
        if any(re.search(rb"[CXY][+-]?\d+\.\d{6}", line)
               for line in data.splitlines() if not line.lstrip().startswith(b";")):
            raise ValueError("drill outside supported 4.5 metric precision")
        program = reader.read_drills(data, entry.filename)
        if program["dialect"] != "LCEDA-metric":
            raise ValueError("expected LCEDA absolute metric through drills")
        for layer, identity in reader.ROLES.items():
            if (Path(entry.filename).stem.casefold() == "drill_" + layer.casefold()
                    and identity != (program["plating"], program["role"])):
                raise ValueError("drill filename and layer declaration disagree")
        role = "via-only" if program["role"] == "via-only" else program["plating"]
        if role in programs:
            raise ValueError(f"ambiguous {role} drill programs")
        stamps = [line.strip()[1:].replace(" Pro Client ", " Pro ", 1)
                  for line in data.decode("utf-8-sig").splitlines()
                  if line.strip().startswith(";EasyEDA Pro ")]
        if len(stamps) != 1 or stamps[0].partition(",")[0] != generator.partition(",")[0]:
            raise ValueError(f"{role} missing, ambiguous or inconsistent generator version")
        generators[role] = stamps[0]
        programs[role] = program["rows"]

    holes, omitted, duplicates = {}, [], 0
    for role in DRILL_ROLES:  # compare the via supplement to the primary records, never by ZIP order
        rows = programs.get(role, [])
        if not rows and role not in absent:
            omitted.append(role)
        if rows and role in absent:
            raise ValueError(f"{role} declared absent but hits exist")
        for i, row in enumerate(rows, start=1):
            a, b = row["pointMm"], row.get("endMm")
            diameter = row["diameterMm"]
            if b and role == "via-only":
                raise ValueError("slot in via supplement")
            if any(abs(v) >= 10000 for v in [*a, *(b or ()), diameter]):
                raise ValueError("drill outside supported 4.5 metric precision")
            key = tuple(sorted((tuple(a), tuple(b or a))))
            if key in holes:
                old = holes[key]
                if (role != "via-only" or old["source"] != "PTH"
                        or old["diameter_mm"] != diameter or "via_id" in old):
                    raise ValueError(f"duplicate or inconsistent drill at {role}#{i}")
                old["via_id"] = f"{role}#{i}"
                duplicates += 1
                continue
            holes[key] = {"source": role, "id": f"{role}#{i}", "diameter_mm": diameter,
                          "axis": LineString([a, b]) if b else Point(a)}

    return list(holes.values()), {
        "records": {r: len(programs[r]) if r in programs else None for r in DRILL_ROLES},
        "gerber_generator": generator, "drill_generators": generators,
        "missing_or_empty": omitted, "confirmed_absent": sorted(absent),
        "via_duplicates": duplicates, "physical_count": len(holes),
        "slots": sum(h["axis"].geom_type == "LineString" for h in holes.values()),
    }


def drill_distances(silk, holes, minimum):
    """Distance to a round hole or round-ended G85 slot = distance to tool path minus radius."""
    tree = STRtree(get_parts(silk))
    closest = {}
    for hole in holes:
        role = hole["source"]
        radius = hole["diameter_mm"] / 2
        part = tree.geometries[tree.nearest(hole["axis"])]
        distance = part.distance(hole["axis"])
        if not math.isfinite(distance):
            raise ValueError("invalid silk-to-drill distance")
        gap = max(0.0, distance - radius)
        if role in closest and gap >= closest[role]["gap_mm"]:
            continue
        status = ("conflict" if not gap or gap < minimum - GUARD_MM else
                  "review" if gap <= minimum + GUARD_MM else "clear")
        a, b = nearest_points(part, hole["axis"])
        edge = ((a.x, a.y) if gap == 0 else
                (b.x + (a.x - b.x)*radius/distance, b.y + (a.y - b.y)*radius/distance))
        closest[role] = {"status": status, "gap_mm": gap,
                         "nearest_silk_drill_mm": [(a.x, a.y), edge],
                         "axis_mm": list(hole["axis"].coords),
                         **{k: v for k, v in hole.items() if k != "axis"}}
    return {**min(closest.values(), key=lambda h: h["gap_mm"]), "by_source": closest}


def measure_drills(archive, layers, minimum, absent, generator):
    holes, info = through_holes(archive, absent, generator)
    if not holes:
        return {**info, "status": "review", "reason": "no physical drills to measure"}
    sides = {side: (drill_distances(layers[ext], holes, minimum)
                    if layers[ext] is not None else {"status": "confirmed-empty"})
             for side, ext in (("top", "GTO"), ("bottom", "GBO"))}
    states = {s["status"] for s in sides.values()}
    status = ("review" if info["missing_or_empty"] or "review" in states else
              "conflict" if "conflict" in states else "clear")
    return {**info, "status": status, "sides": sides}


def audit(path, minimum=0.0, drill_minimum=None, absent=(), *, empty_silk=None):
    if empty_silk not in (None, "top", "bottom"):
        raise ValueError("expected one unused silk face")
    empty_ext = {"top": "GTO", "bottom": "GBO"}.get(empty_silk)
    if (not math.isfinite(minimum) or minimum < 0 or
            drill_minimum is not None and (not math.isfinite(drill_minimum) or drill_minimum < 0)):
        raise ValueError("expected a nonnegative finite gap in mm")
    if absent and (drill_minimum is None or set(absent) - set(DRILL_ROLES)):
        raise ValueError("confirmed absence requires drill checking and known drill roles")
    layers = {}
    headers = set()
    with path.open("rb") as raw:
        digest = hashlib.file_digest(raw, "sha256").hexdigest()
        raw.seek(0)
        with ZipFile(raw) as archive:
            for ext in LAYERS:
                files = [f for f in archive.infolist() if f.filename.upper().endswith("." + ext)]
                if len(files) != 1:
                    raise ValueError(f"expected one {ext}, got {len(files)}")
                if files[0].file_size > 50_000_000:
                    raise ValueError(f"{ext} exceeds supported size")
                source = archive.read(files[0]).decode("ascii")
                header = re.findall(r"(?m)^G04 (EasyEDA Pro [^*]+)\*", source)
                if len(header) != 1:
                    raise ValueError(f"missing or ambiguous {ext} generator")
                headers.add(header[0])
                layers[ext] = layer(source, ext, expect_empty=ext == empty_ext)
            if len(headers) != 1:
                raise ValueError("mixed generator versions or timestamps")
            if drill_minimum is not None:
                try:
                    drills = measure_drills(archive, layers, drill_minimum, absent, next(iter(headers)))
                except Exception as exc:  # Preserve mask results even for unsupported drill programs.
                    drills = {"status": "review", "reason": f"{type(exc).__name__}: {exc}"}
    sides = {side: (measure(layers[ext], layers[mask], minimum)
                    if layers[ext] is not None else {"status": "confirmed-empty"})
             for side, ext, mask in (("top", "GTO", "GTS"), ("bottom", "GBO", "GBS"))}
    states = {s["status"] for s in sides.values()}
    extra = {}
    if drill_minimum is not None:
        states.add(drills["status"])
        extra["drills"] = {"minimum_mm": drill_minimum, **drills}
    status = "review" if "review" in states else "conflict" if "conflict" in states else "clear"
    return {"status": status, "sha256": digest, "minimum_mm": minimum,
            "numerical_guard_mm": GUARD_MM, "sides": sides, **extra}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--min-mm", type=float, default=0.0)
    parser.add_argument("--drill-min-mm", type=float, help="also require silk-to-drill clearance, mm")
    parser.add_argument("--absent-drill", action="append", choices=DRILL_ROLES, default=[],
                        help="independently confirmed absent drill role (repeatable)")
    parser.add_argument("--empty-silk", choices=("top", "bottom"), action="append",
                        help="one independently confirmed unused silk face, intact file required")
    args = parser.parse_args(argv)
    try:
        if args.empty_silk and len(args.empty_silk) != 1:
            raise ValueError("confirm at most one unused silk face")
        report = audit(args.archive, args.min_mm, args.drill_min_mm, args.absent_drill,
                       empty_silk=args.empty_silk[0] if args.empty_silk else None)
    except Exception as exc:  # malformed ZIP, parser warning, or unsupported geometry
        report = {"status": "review", "reason": f"{type(exc).__name__}: {exc}"}
    print(json.dumps(report, indent=2, allow_nan=False))
    return {"clear": 0, "conflict": 1, "review": 2}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
