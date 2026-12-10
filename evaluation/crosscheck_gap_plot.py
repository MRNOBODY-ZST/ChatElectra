"""Independent numerical audit of an unplotted bottom-gap capsule; needs gerbonara==1.5.0, shapely==2.1.2."""
import argparse
from collections import Counter
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path


MM_PER_MIL = 0.0254
HALF_GRID_MM = 0.000005


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def block(lines, name):
    start, end = (f"G04 {name} {label}*" for label in ("Start", "End"))
    require(lines.count(start) == lines.count(end) == 1 and lines.index(start) < lines.index(end),
            f"Expected a unique ordered {name} section")
    return lines[lines.index(start)+1:lines.index(end)]


def point_matches(a, b):
    return all(abs(x-y) <= HALF_GRID_MM + 1e-12 for x, y in zip(a, b))


def matched_strokes(objects, start, end, diameter):
    from gerbonara.apertures import CircleAperture
    from gerbonara.graphic_objects import Line
    from gerbonara.utils import MM

    hits = []
    for index, obj in enumerate(objects):
        if not (isinstance(obj, Line) and obj.unit == MM and obj.polarity_dark and
                isinstance(obj.aperture, CircleAperture) and not obj.aperture.hole_dia and
                abs(obj.aperture.diameter-diameter) <= HALF_GRID_MM + 1e-12):
            continue
        a, b = (obj.x1, obj.y1), (obj.x2, obj.y2)
        for first, last in ((a,b), (b,a)):
            if point_matches(start, first) and point_matches(end, last):
                hits.append((index, first, last, obj.aperture.diameter))
    return hits


def estimate(objects, axis, diameter, tolerance):
    from gerbonara.apertures import CircleAperture
    from gerbonara.graphic_objects import Arc, Line, Region
    from gerbonara.utils import MM
    from shapely import make_valid
    from shapely.geometry import LineString, Polygon

    values = []
    for index, obj in enumerate(objects):
        require(obj.unit == MM and obj.polarity_dark, "Only all-dark millimetre pours are supported")
        if isinstance(obj, Region):
            require(not any(obj.arc_centers), "Curved Region perimeter is unsupported")
            shape = make_valid(Polygon(obj.outline))
            pieces = shape.geoms if shape.geom_type == "GeometryCollection" else [shape]
            areas = [p for p in pieces if p.geom_type in ("Polygon","MultiPolygon") and not p.is_empty]
            require(areas, "No positive area in the resolved contour")
            distance = min(axis.distance(poly) for poly in areas) - diameter/2
        elif isinstance(obj, (Line, Arc)) and isinstance(obj.aperture, CircleAperture) and not obj.aperture.hole_dia:
            chords = obj.approximate(max_error=tolerance, unit=MM) if isinstance(obj, Arc) else [obj]
            points = [(chords[0].x1,chords[0].y1), *((chord.x2,chord.y2) for chord in chords)]
            distance = axis.distance(LineString(points)) - (diameter + obj.aperture.diameter)/2
        else:
            raise ValueError(f"Unsupported pour object {type(obj).__name__}")
        values.append((max(0.0,distance),index))
    distance, nearest = min(values)
    return {"requestedArcToleranceMm": tolerance, "gapEstimateNm": distance * 1_000_000,
            "gapEstimateMil": distance/MM_PER_MIL, "nearestFilteredObjectIndex": nearest,
            "nearestType": type(objects[nearest]).__name__}


def compare(directory):
    from gerbonara import GerberFile
    from shapely import geos_version_string
    from shapely.geometry import LineString

    raw_native = (directory/"native.json").read_bytes()
    n = json.loads(raw_native)
    require(n["kind"] == "unrouted-bottom-gap/v1" and n["unit"] == "mil" and n["ratlineCalculation"] == "active"
            and n["ratlineCount"] == 1 and n["captureStart"] == n["captureEnd"], "Missing stable source gap observation")
    witness = n["captureStart"]
    require(all(witness[k] == n[k] for k in ("boardId","projectId","sessionId","ratlineId")) and
            witness["designSha256"] == n["normalizedRecordSha256"] and bool(witness["tabId"]), "Unbound gap identity")
    gap = n["gap"]
    nets = set([n["pourNet"], *n["additionalPourNets"]])
    fills = n["globalBottomPoured"]
    require(gap["layer"] == 2 and all(f["layer"] == 2 for f in fills) and {f["net"] for f in fills} == nets
            and gap["net"] not in nets, "Incomplete foreign bottom-pour scope")
    texts, hashes = {}, {}
    for name, objects in (("bottom-full.gbl", None), ("bottom-copperfilled.gbl", ["CopperFilled"])):
        raw = (directory/name).read_bytes()
        entry = n["gerber"][name]
        hashes[name] = sha256(raw).hexdigest()
        opts = entry["options"]
        require(hashes[name] == entry["sha256"] and len(raw) == entry["bytes"] and opts["objects"] == objects
                and opts["layers"] == [{"layerId":2,"isMirror":False}] and opts["unit"] == "mm"
                and opts["digitalFormat"] == {"integerNumber":4,"decimalNumber":5}, "Capture hash/options mismatch")
        texts[name] = raw.decode("ascii").splitlines()
    full, filtered = texts["bottom-full.gbl"], texts["bottom-copperfilled.gbl"]
    copper = block(full, "Copper")
    require(copper == block(filtered, "Copper"), "Full and filtered plots have different copper sections")
    copper_block_hash = sha256("\n".join(copper).encode("ascii")).hexdigest()
    require(all("G04 Scale: 100 percent, Rotated: No, Reflected: No*" in lines and "%FSLAX45Y45*%" in lines
                and "%MOMM*%" in lines for lines in (full,filtered)), "Unexpected metric frame")
    require(full.index("G04 Track Start*") > full.index("G04 Copper End*"), "Unexpected object order")
    full_objs = GerberFile.open(directory/"bottom-full.gbl").objects
    # Parse the Track block with the same declared tools. Cross-check against the entire file as well.
    header = full[:full.index("G04 Copper Start*")]
    tracks = GerberFile.from_string("\n".join(header + block(full,"Track") + ["M02*"])).objects
    pour = GerberFile.open(directory/"bottom-copperfilled.gbl").objects
    require(pour, "Missing bottom-pour objects")
    diameter = gap["widthMil"] * MM_PER_MIL
    witnesses, endpoints, actual_widths = [], [], []
    for uid, tip in ((gap["startId"],gap["start"]), (gap["endId"],gap["end"])):
        matches = [a for a in gap["anchors"] if a["id"] == uid]
        require(len(matches) == 1, "Missing unique native anchor ID")
        anchor = matches[0]
        require(anchor["net"] == gap["net"] and anchor["layer"] == 2 and anchor["widthMil"] == gap["widthMil"]
                and tip in (anchor["a"],anchor["b"]), "Native anchor is outside the target gap")
        a, b = [tuple(v*MM_PER_MIL for v in anchor[key]) for key in ("a","b")]
        hits, local = (matched_strokes(objs,a,b,diameter) for objs in (full_objs,tracks))
        require(len(hits) == len(local) == 1 and hits[0][1:] == local[0][1:], "Nonunique or missing plotted anchor")
        index, first, last, width = hits[0]
        endpoint = first if tip == anchor["a"] else last
        endpoints.append(endpoint)
        actual_widths.append(width)
        witnesses.append({"id": uid, "fullPlotObjectIndex": index, "trackBlockObjectIndex": local[0][0],
                          "orientedStartMm": first, "orientedEndMm": last, "gapTipMm": endpoint})
    require(witnesses[0]["fullPlotObjectIndex"] != witnesses[1]["fullPlotObjectIndex"] and
            actual_widths[0] == actual_widths[1] and endpoints[0] != endpoints[1], "Degenerate projected gap")
    require(not matched_strokes(tracks, *endpoints, actual_widths[0]), "Existing equivalent Track stroke")
    axis = LineString(endpoints)
    return {"method": "Gerbonara and GEOS numerical estimate for the projected unplotted capsule",
            "gerbonara": version("gerbonara"), "shapely": version("shapely"), "geos": geos_version_string,
            "boardId": n["boardId"], "designSha256": n["normalizedRecordSha256"], "ratlineId": n["ratlineId"],
            "nativeSha256": sha256(raw_native).hexdigest(), "gerberSha256": hashes,
            "identicalCopperBlocks": True, "copperCommandBlockSha256": copper_block_hash,
            "pourNets": sorted(nets), "targetNet": gap["net"],
            "plottedDiameterMm": actual_widths[0], "anchorWitnesses": witnesses, "matchingExistingTrackStrokes": 0,
            "objects": dict(Counter(type(obj).__name__ for obj in pour)),
            "estimates": [estimate(pour,axis,actual_widths[0],tol) for tol in (0.0001,0.00001,0.000001)],
            "limitation": "Point estimates with chorded arcs and binary64 geometry; no certified interval or refilled-board result."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.directory), indent=2, allow_nan=False))
