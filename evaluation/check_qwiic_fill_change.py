"""Numerically compare actual GND artwork before/after the Qwiic two-net clearance assignment."""

import argparse
from importlib.metadata import version
import json
from pathlib import Path

from crosscheck_gap_plot import MM_PER_MIL, matched_strokes
from gerber_pour import check
from holdout import digest


def copper_solid(objects, error_mm):
    from gerbonara.apertures import CircleAperture
    from gerbonara.graphic_objects import Arc, Line, Region
    from gerbonara.utils import MM
    from shapely import make_valid, union_all
    from shapely.geometry import Polygon, LineString

    solids = []
    for obj in objects:
        check(obj.unit == MM and obj.polarity_dark, "non-dark or non-metric plot")
        if isinstance(obj, Region):
            check(not any(obj.arc_centers), "curved region")
            fixed = make_valid(Polygon(obj.outline))
            polygons = fixed.geoms if fixed.geom_type == "GeometryCollection" else [fixed]
            solids.extend(p for p in polygons if p.geom_type in ("Polygon", "MultiPolygon"))
        elif (
            isinstance(obj, (Arc, Line))
            and isinstance(obj.aperture, CircleAperture)
            and not obj.aperture.hole_dia
        ):
            pieces = obj.approximate(max_error=error_mm, unit=MM) if isinstance(obj, Arc) else [obj]
            points = [(pieces[0].x1, pieces[0].y1), *((p.x2, p.y2) for p in pieces)]
            solids.append(LineString(points).buffer(obj.aperture.diameter / 2, quad_segs=128))
        else:
            raise ValueError("Unexpected GND plot object type")
    return union_all(solids)


def spatial_changes(path, baseline):
    from gerbonara import GerberFile
    from shapely import geos_version_string, union_all
    from shapely.geometry import LineString

    result = {}
    tolerance = 0.000001
    for name in ("original", "masked", "prospective"):
        arm = path / name
        target = json.loads((arm / "target-top.json").read_bytes())
        snap = json.loads((arm / "capture.json").read_bytes())["reopened"]
        check(
            target["boardId"] == snap["boardId"]
            and target["designSha256"] == snap["designSha256"]
            and target["net"] == "ENCODER_A"
            and target["layer"] == 1,
            "unbound reference tracks",
        )
        reference = GerberFile.open(arm / "top-full.gtl").objects
        traces = []
        for row in target["lines"]:
            a, b = [[v * MM_PER_MIL for v in row[k]] for k in ("a", "b")]
            hits = matched_strokes(reference, a, b, row["width"] * MM_PER_MIL)
            check(len(hits) == 1, "target track ambiguous in the plot")
            _, p, q, w = hits[0]
            traces.append(LineString([p, q]).buffer(w / 2, quad_segs=128))
        tracks = union_all(traces)
        plots = [(directory / name / "top-copperfilled.gtl") for directory in (baseline, path)]
        solids = [copper_solid(GerberFile.open(file).objects, tolerance) for file in plots]
        added, removed = solids[1].difference(solids[0]), solids[0].difference(solids[1])
        delta = added.union(removed)
        gaps, unmeasured = [], []
        counts = {}
        for row in target["otherSignalLines"]:
            a, b = [[v * MM_PER_MIL for v in row[k]] for k in ("a", "b")]
            hits = matched_strokes(reference, a, b, row["width"] * MM_PER_MIL)
            if len(hits) != 1:
                unmeasured.append({"net": row["net"], "id": row["id"], "matches": len(hits)})
                continue
            _, p, q, width = hits[0]
            axis = LineString([p, q])
            before, after = [max(0, solid.distance(axis) - width / 2) for solid in solids]
            counts[row["net"]] = counts.get(row["net"], 0) + 1
            if abs(after - before) > 0.0001:
                gaps.append(
                    {
                        "net": row["net"],
                        "id": row["id"],
                        "beforeMil": before / MM_PER_MIL,
                        "afterMil": after / MM_PER_MIL,
                        "deltaMil": (after - before) / MM_PER_MIL,
                    }
                )
        result[name] = {
            "registeredTargetTopTraces": len(traces),
            "filteredGtlSha256": [digest(f.read_bytes()) for f in plots],
            "otherNetStraightTraceCounts": dict(sorted(counts.items())),
            "unregisteredOtherTraceRecords": unmeasured,
            "otherStraightTraceGapChangesOver100Nm": sorted(gaps, key=lambda x: (x["net"], x["id"])),
            "addedGroundAreaMm2": added.area,
            "removedGroundAreaMm2": removed.area,
            "changedAreaOutsideDistanceFromTargetCopperMm2": {
                str(mil): delta.difference(tracks.buffer(mil * MM_PER_MIL, quad_segs=128)).area
                for mil in (10, 11, 15, 25)
            },
            "totalChangedGroundAreaMm2": delta.area,
        }
    return {
        "method": "Polygon and swept-line overlay, including resolved cut-ins and chorded arcs",
        "gerbonara": version("gerbonara"),
        "shapely": version("shapely"),
        "geos": geos_version_string,
        "arcChordToleranceMm": tolerance,
        "sweptCircleSegmentsPerQuadrant": 128,
        "scope": "Numerical estimates on the complete top GND artwork. The outside distances are diagnostic envelopes, not design rules.",
        "arms": result,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("baseline", type=Path)
    args = parser.parse_args()
    print(json.dumps(spatial_changes(args.capture, args.baseline), indent=2))
