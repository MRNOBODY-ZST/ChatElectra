"""Check axis-aligned rounded rectangular flashes at specified Gerber centres (mm)."""
import argparse
from hashlib import file_digest
import json
import math
from pathlib import Path
import re
import warnings
from zipfile import ZipFile

from gerbonara import graphic_objects as go, graphic_primitives as gp
from gerbonara.utils import MM
from shapely.geometry import box
from shapely.ops import unary_union

from silk_clearance import CHORD_MM, geometry, positive_layer, stroke

LAYERS = {"GTL": "TopLayer", "GTP": "TopPasteMaskLayer", "GTS": "TopSolderMaskLayer",
          "GBL": "BottomLayer", "GBP": "BottomPasteMaskLayer", "GBS": "BottomSolderMaskLayer"}
CENTER_MM = 0.00001  # one unit in the supported absolute metric 4.5 format


def number(value):
    return type(value) in (float, int) and math.isfinite(value)


def unique_fields(fields):
    data = dict(fields)
    if len(data) != len(fields):
        raise ValueError("duplicate target field")
    return data


def validate(pads):
    if not isinstance(pads, list) or not pads:
        raise ValueError("expected a nonempty target list")
    ids, positions = set(), set()
    for p in pads:
        if not isinstance(p, dict) or set(p) != {"id", "center_mm", "radius_mm"}:
            raise ValueError("expected id, center_mm and radius_mm")
        label, xy, targets = p["id"], p["center_mm"], p["radius_mm"]
        if not isinstance(label, str) or not label.strip() or label in ids:
            raise ValueError("empty or duplicate pad id")
        ids.add(label)
        if not isinstance(xy, list) or len(xy) != 2 or not all(map(number, xy)):
            raise ValueError(f"{label}: invalid centre")
        if (not isinstance(targets, dict) or not targets or not targets.keys() <= LAYERS.keys()
                or not all(number(v) and v > 0 for v in targets.values())):
            raise ValueError(f"{label}: invalid layer or radius")
        for ext in targets:
            key = (ext, *xy)
            if key in positions:
                raise ValueError(f"{label}: overlapping targets")
            positions.add(key)


def radius(flash):
    primitives = list(flash.to_primitives(unit=MM))
    circles = [c for c in primitives if isinstance(c, gp.Circle)]
    if len(circles) != 4 or len({c.r for c in circles}) != 1:
        raise ValueError("expected four identical corner circles")
    r = circles[0].r
    corners = {(c.x, c.y) for c in circles}
    xs, ys = {x for x, y in corners}, {y for x, y in corners}
    if (len(corners) != 4 or len(xs) != 2 or len(ys) != 2 or not number(r) or r <= 0
            or abs(sum(xs)/2 - flash.x) > CENTER_MM or abs(sum(ys)/2 - flash.y) > CENTER_MM):
        raise ValueError("expected axis-aligned corners centred on the flash")
    expected = stroke(box(min(xs), min(ys), max(xs), max(ys)), r)
    actual = unary_union([geometry(p) for p in primitives])
    if (not actual.is_valid or actual.geom_type != "Polygon" or actual.interiors
            or actual.boundary.hausdorff_distance(expected.boundary) > 2 * CHORD_MM):
        raise ValueError("inconsistent round rectangle outline")
    return r


def audit(archive, pads, tolerance):
    validate(pads)
    if not number(tolerance) or tolerance < 0:
        raise ValueError("expected finite nonnegative tolerance")
    headers, checks = set(), []
    with archive.open("rb") as raw, warnings.catch_warnings():
        warnings.simplefilter("error")
        digest = file_digest(raw, "sha256").hexdigest()
        raw.seek(0)
        with ZipFile(raw) as z:
            for ext, layer_name in LAYERS.items():
                targets = [p for p in pads if ext in p["radius_mm"]]
                if not targets:
                    continue
                choices = [f for f in z.infolist() if f.filename.upper().endswith("." + ext)]
                if len(choices) != 1:
                    raise ValueError(f"expected one {ext} layer")
                source = z.read(choices[0]).decode("ascii")
                header = re.findall(r"(?m)^G04 (EasyEDA Pro [^*]+)\*", source)
                if len(header) != 1:
                    raise ValueError(f"{ext}: missing or ambiguous generator")
                headers.add(header[0])
                gerber = positive_layer(source, ext, layer_name)
                flashes = [g for g in gerber.objects if isinstance(g, go.Flash)]
                seen = set()
                for p in targets:
                    near = [f for f in flashes if math.dist((f.x, f.y), p["center_mm"]) <= CENTER_MM]
                    if len(near) != 1 or id(near[0]) in seen:
                        raise ValueError(f"{p['id']} {ext}: missing or ambiguous flash")
                    flash = near[0]
                    seen.add(id(flash))
                    try:
                        measured = radius(flash)
                    except ValueError as exc:
                        raise ValueError(f"{p['id']} {ext}: {exc}") from exc
                    target = p["radius_mm"][ext]
                    checks.append(dict(id=p["id"], layer=ext, center_mm=[flash.x, flash.y],
                                       target_mm=target, measured_mm=measured,
                                       match=math.isclose(target, measured, rel_tol=0, abs_tol=tolerance)))
    if len(headers) != 1:
        raise ValueError("mixed generator versions or timestamps")
    return dict(status="match" if all(c["match"] for c in checks) else "mismatch",
                sha256=digest, checks=checks, tolerance_mm=tolerance, center_tolerance_mm=CENTER_MM)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("targets", type=Path)
    parser.add_argument("--tolerance-mm", type=float, default=CENTER_MM)
    args = parser.parse_args(argv)
    try:
        pads = json.loads(args.targets.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
        report = audit(args.archive, pads, args.tolerance_mm)
    except Exception as exc:
        report = dict(status="review", reason=f"{type(exc).__name__}: {exc}")
    print(json.dumps(report, indent=2, allow_nan=False))
    return {"match": 0, "mismatch": 1, "review": 2}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
