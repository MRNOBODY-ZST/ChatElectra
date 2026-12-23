"""Measure same-side silk against positive openings in one LCEDA Pro Gerber export."""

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
from shapely import affinity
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


def positive_layer(source, ext, layer_name):
    """Limit interpretation to the tested positive, untransformed metric dialect."""
    if re.findall(r"(?m)^G04 Layer: ([^*]+)\*", source) != [layer_name]:
        raise ValueError(f"{ext} layer mismatch")
    if re.findall(r"(?m)^G04 Scale: ([^*]+)\*", source) != [
            "100 percent, Rotated: No, Reflected: No"]:
        raise ValueError(f"{ext} transform unknown")
    data = re.sub(r"G04[^*]*\*", "", source).strip()
    params = re.findall(r"%([^%]+)%", data)
    if (params.count("MOMM*") != 1 or params.count("FSLAX45Y45*") != 1
            or any(not (x in ("MOMM*", "FSLAX45Y45*", "LPD*")
                        or x.startswith(("ADD", "AMRoundRect*", "AMOval*"))) for x in params)):
        raise ValueError(f"{ext} unsupported units, format, polarity or parameter")
    body = re.sub(r"%[^%]+%", "", data).strip()
    commands = [cmd.strip() for cmd in body.split("*")]
    if (commands[-2:] != ["M02", ""] or body.count("G36*") != body.count("G37*")
            or not all(COMMAND.fullmatch(cmd) for cmd in commands[:-2])):
        raise ValueError(f"{ext} unsupported command or incomplete layer")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        return GerberFile.from_string(source)


def layer(source, ext):
    gerber = positive_layer(source, ext, LAYERS[ext])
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


def audit(path, minimum=0.0):
    if not math.isfinite(minimum) or minimum < 0:
        raise ValueError("expected a nonnegative finite gap in mm")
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
                source = archive.read(files[0]).decode("ascii")
                header = re.findall(r"(?m)^G04 (EasyEDA Pro [^*]+)\*", source)
                if len(header) != 1:
                    raise ValueError(f"missing or ambiguous {ext} generator")
                headers.add(header[0])
                layers[ext] = layer(source, ext)
    if len(headers) != 1:
        raise ValueError("mixed generator versions or timestamps")
    sides = {"top": measure(layers["GTO"], layers["GTS"], minimum),
             "bottom": measure(layers["GBO"], layers["GBS"], minimum)}
    states = {s["status"] for s in sides.values()}
    status = "review" if "review" in states else "conflict" if "conflict" in states else "clear"
    return {"status": status, "sha256": digest, "minimum_mm": minimum,
            "numerical_guard_mm": GUARD_MM, "sides": sides}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--min-mm", type=float, default=0.0)
    args = parser.parse_args(argv)
    try:
        report = audit(args.archive, args.min_mm)
    except Exception as exc:  # malformed ZIP, parser warning, or unsupported geometry
        report = {"status": "review", "reason": f"{type(exc).__name__}: {exc}"}
    print(json.dumps(report, indent=2, allow_nan=False))
    return {"clear": 0, "conflict": 1, "review": 2}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
