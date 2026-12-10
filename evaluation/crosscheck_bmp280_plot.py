"""Independent Gerbonara/GEOS distance estimate for the frozen bottom copper plots.

Optional audit dependencies: gerbonara==1.5.0 and shapely==2.1.2.
"""
from collections import Counter
import argparse
import hashlib
from importlib.metadata import version
import json
from math import isclose
from pathlib import Path


CAPTURE = Path(__file__).parent / "rule-regression/bmp280-copper-capture"
MM_PER_MIL = 0.0254


def compare(capture, trace_net="CS", pour_nets=("GND",)):
    from gerbonara import GerberFile
    from gerbonara.apertures import CircleAperture
    from gerbonara.graphic_objects import Arc, Line, Region
    from gerbonara.utils import MM
    from shapely import geos_version_string, make_valid
    from shapely.geometry import LineString, Polygon

    native = json.loads((capture / "native.json").read_bytes())
    trace = native["trace"]
    poured = native["globalBottomPoured"]
    if (not pour_nets or len(set(pour_nets))!=len(pour_nets) or trace_net in pour_nets or
            trace["net"]!=trace_net or trace["layer"]!=2 or any(row["layer"]!=2 for row in poured) or
            {row["net"] for row in poured}!=set(pour_nets)):
        raise ValueError("The native trace or the set of actual bottom pour nets differs from the query")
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
    width_mm = trace["widthMil"] * MM_PER_MIL
    # RS-274X 4.5 mm coordinates round each numeric coordinate to a 10 nm grid.
    half_grid_mm = 0.000005
    # Verify the registration against the actual native track in the complete plot.
    matching = []
    for i, obj in enumerate(layers["bottom-full"]):
        if not (isinstance(obj, Line) and obj.unit == MM and isinstance(obj.aperture, CircleAperture)
                and obj.polarity_dark and isclose(obj.aperture.diameter, width_mm, rel_tol=0, abs_tol=half_grid_mm)):
            continue
        actual = [(obj.x1, obj.y1), (obj.x2, obj.y2)]
        if any(all(isclose(x,y,rel_tol=0,abs_tol=half_grid_mm) for a,b in zip(p,endpoints) for x,y in zip(a,b))
               for p in (actual,actual[::-1])):
            matching.append(i)
    if len(matching) != 1:
        raise ValueError("Expected a unique matching segment in the complete Gerber")
    plotted=layers["bottom-full"][matching[0]]
    stroke=LineString([(plotted.x1,plotted.y1),(plotted.x2,plotted.y2)])
    width_mm=plotted.aperture.diameter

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
                raise ValueError("Unsupported Gerber object in the selected pours")
            distances.append((max(0.0, clearance) / MM_PER_MIL, i))
        gap, nearest = min(distances)
        estimates.append({"requestedArcToleranceMm": tolerance, "gapEstimateMil": gap,
                          "nearestObjectIndex": nearest, "nearestType": type(objects[nearest]).__name__})
    return {"method": "numerical independent cross-check", "gerbonara": version("gerbonara"),
            "shapely": version("shapely"), "geos": geos_version_string, "boardId": native["boardId"],
            "nativeDesignHash": native["normalizedRecordSha256"], "plotHashes": hashes, "trace": trace,
            "completePlotMatchingLineIndex": matching[0],
            **({"groundOnlyObjects":dict(counts)} if tuple(pour_nets)==("GND",) else {"pourNets":list(pour_nets),"pourOnlyObjects":dict(counts)}),
            "estimates": estimates}


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture",nargs="?",type=Path,default=CAPTURE)
    parser.add_argument("--trace-net",default="CS")
    parser.add_argument("--pour-net",action="append",help="Include this bottom pour net in the union (repeatable)")
    args=parser.parse_args()
    print(json.dumps(compare(args.capture,args.trace_net,args.pour_net or ["GND"]), indent=2, allow_nan=False))
