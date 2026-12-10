"""Independent Gerbonara/GEOS distance estimate for the frozen bottom copper plots.

Optional audit dependencies: gerbonara==1.5.0 and shapely==2.1.2.
"""
from collections import Counter
import hashlib
from importlib.metadata import version
import json
from math import dist, isclose
from pathlib import Path


CAPTURE = Path(__file__).parent / "rule-regression/bmp280-copper-capture"
MM_PER_MIL = 0.0254


def compare(capture):
    from gerbonara import GerberFile
    from gerbonara.apertures import CircleAperture
    from gerbonara.graphic_objects import Arc, Line, Region
    from gerbonara.utils import MM
    from shapely import geos_version_string, make_valid
    from shapely.geometry import LineString, Polygon

    native = json.loads((capture / "native.json").read_bytes())
    trace = native["trace"]
    ground = native["globalBottomPoured"]
    if (trace["net"] != "CS" or trace["layer"] != 2 or native["bottomGroundFrameCount"] != 1
            or len(ground) != 1 or ground[0]["layer"] != 2 or ground[0]["net"] != "GND"):
        raise ValueError("Expected a CS trace and exactly one bottom-layer GND fill")
    layers, hashes = {}, {}
    for name in ("bottom-full", "bottom-copperfilled"):
        path = capture / (name + ".gbl")
        data = path.read_bytes()
        hashes[name] = hashlib.sha256(data).hexdigest()
        meta = native["gerber"][path.name]
        objects = ["CopperFilled"] if name == "bottom-copperfilled" else None
        if (hashes[name] != meta["sha256"] or meta["options"]["objects"] != objects
                or meta["options"]["layers"] != [{"layerId": 2, "isMirror": False}]):
            raise ValueError("Export hash, bottom layer, reflection or object filter differs")
        layers[name] = GerberFile.open(path).objects
    endpoints = [tuple(v * MM_PER_MIL for v in trace[key]) for key in ("a", "b")]
    stroke = LineString(endpoints)
    width_mm = trace["widthMil"] * MM_PER_MIL
    # Verify the registration against the actual native track in the complete plot.
    matching = []
    for i, obj in enumerate(layers["bottom-full"]):
        if not (isinstance(obj, Line) and obj.unit == MM and isinstance(obj.aperture, CircleAperture)
                and obj.polarity_dark and isclose(obj.aperture.diameter, width_mm, rel_tol=0, abs_tol=1e-8)):
            continue
        actual = [(obj.x1, obj.y1), (obj.x2, obj.y2)]
        if any(all(dist(a,b) <= 1e-8 for a,b in zip(p, endpoints)) for p in (actual, actual[::-1])):
            matching.append(i)
    if len(matching) != 1:
        raise ValueError("Expected a unique matching CS segment in the complete Gerber")

    objects = layers["bottom-copperfilled"]
    counts = Counter(type(o).__name__ for o in objects)
    if not objects or any(not obj.polarity_dark or obj.unit != MM for obj in objects):
        raise ValueError("The independent distance estimate requires all-dark metric artwork")
    estimates = []
    for tolerance in (0.0001, 0.00001):
        distances = []
        for i, obj in enumerate(objects):
            if isinstance(obj, Region):
                if any(obj.arc_centers):
                    raise ValueError("Curved solid region not covered by this cross-check")
                # This output has a single exterior with cut-ins. Keep positive-area
                # results of the GEOS linework reconstruction; zero-area return paths
                # from tracing a hole have no region exposure.
                shape = make_valid(Polygon(obj.outline))
                parts = shape.geoms if shape.geom_type == "GeometryCollection" else [shape]
                surfaces = [g for g in parts if g.geom_type in {"Polygon", "MultiPolygon"}]
                if not surfaces:
                    raise ValueError("No filled area found in region")
                clearance = min(stroke.distance(g) for g in surfaces) - width_mm / 2
            elif isinstance(obj, (Line, Arc)) and isinstance(obj.aperture, CircleAperture) and not obj.aperture.hole_dia:
                edges = obj.approximate(max_error=tolerance, unit=MM) if isinstance(obj, Arc) else [obj]
                points = [(edges[0].x1, edges[0].y1), *((e.x2, e.y2) for e in edges)]
                clearance = stroke.distance(LineString(points)) - (width_mm + obj.aperture.diameter) / 2
            else:
                raise ValueError("Unsupported Gerber object in GND-only plot")
            distances.append((max(0.0, clearance) / MM_PER_MIL, i))
        gap, nearest = min(distances)
        estimates.append({"requestedArcToleranceMm": tolerance, "gapEstimateMil": gap,
                          "nearestObjectIndex": nearest, "nearestType": type(objects[nearest]).__name__})
    return {"method": "numerical independent cross-check", "gerbonara": version("gerbonara"),
            "shapely": version("shapely"), "geos": geos_version_string, "boardId": native["boardId"],
            "nativeDesignHash": native["normalizedRecordSha256"], "plotHashes": hashes, "trace": trace,
            "completePlotMatchingLineIndex": matching[0], "groundOnlyObjects": dict(counts), "estimates": estimates}


if __name__ == "__main__":
    print(json.dumps(compare(CAPTURE), indent=2, allow_nan=False))
