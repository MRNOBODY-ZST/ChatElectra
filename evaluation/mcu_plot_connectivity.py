"""Review a two-layer A-board fabrication export against its fixture pin assignments."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
from importlib.metadata import version
import json
from math import cos, dist, pi
from pathlib import Path
import re
from warnings import catch_warnings, simplefilter
from zipfile import ZipFile

from gerbonara.apertures import CircleAperture, ObroundAperture, RectangleAperture
from gerbonara.graphic_objects import Flash, Line
from gerbonara.rs274x import GerberFile
from gerbonara.utils import MM
from shapely import geos_version_string, union_all
from shapely.geometry import LineString, Point, box

from drill_excellon import read_drills


SIDES = ("Top", "Bottom")
QUADRANT_SEGMENTS = 32
REGISTER_MM = 0.0003
ANNULUS_MM = 0.01


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def fixture_pins(spec):
    pins = {f"U1_{i}": net for i, net in spec["mcuSupportPins"].items()}
    for i, channel in enumerate(spec["channels"], 1):
        inner, outer = (channel["name"] + suffix for suffix in ("_MCU", "_IO"))
        pins.update({f"U1_{channel['pin']}": inner, f"R{i}_1": inner, f"R{i}_2": outer,
                     f"J{i}_1": outer, f"J{i}_2": "GND"})
    for part in spec["support"]:
        pins.update({f"{part['ref']}_{i}": net for i, net in enumerate(part["nets"], 1)})
    for number in spec["intentionallyUnusedPins"]:
        name = f"U1_{number}"
        require(name not in pins, f"{name} is both assigned and unused")
        pins[name] = "NC/" + name
    return pins


def probe_pins(probe, expected):
    require(probe["lengthUnit"] == "mil", "unexpected flying probe units")
    rows, frequencies = {}, Counter()
    for values in probe["pins"]["rows"]:
        row = dict(zip(probe["pins"]["fields"], values, strict=True))
        pin = row["PIN_NAME"]
        require(pin in expected and row["LAYER"] == "T" and row["PIN_TYPE"] in ("DIP","SMD"),
                f"unregistered terminal {pin}")
        info = (row["NET_NAME"], row["PIN_TYPE"], row["PIN_X"] * 0.0254, row["PIN_Y"] * 0.0254)
        require(rows.setdefault(pin, info) == info, f"conflicting flying probe rows for {pin}")
        frequencies[pin] += 1
    require(set(rows) == set(expected), "missing fixture terminals")
    require(all(frequencies[k] == (2 if r[1] == "DIP" else 1) for k, r in rows.items()), "unexpected pin multiplicity")
    require(all(net == expected[pin] or re.fullmatch(r"NET_[1-9]\d*", net) for pin, (net, *_) in rows.items()),
            "unrecognized probe net alias")
    return rows


def register_sdk_pins(source, assembly, report, pins, expected):
    require(source["boardId"] == report["sourceBoardId"] and assembly["boardId"] == report["routedBoardId"]
            and source["projectId"] == assembly["projectId"] and source["unit"] == assembly["unit"] == "mil"
            and set(assembly["copperLayerIds"]) == {1, 2}, "mismatched source and final board readbacks")
    final = {c["designator"]: [c["x"], c["y"], c["rotation"]] for c in assembly["components"] if c["layer"] == 1}
    moved = {c["ref"]: c for c in report["moved"]}
    require(len(final) == len(assembly["components"]) and len(moved) == len(report["moved"])
            and all(final[r] == c["to"] for r,c in moved.items()), "unregistered final footprint placement")
    seen = set()
    maximum = 0
    for obj in source["objects"]:
        if obj["type"] != "ComponentPad":
            continue
        ref, detail = obj["designator"], obj["detail"]
        pin = f"{ref}_{detail['padNumber']}"
        require(pin in expected and pin not in seen and ref in final, f"unregistered source pad {pin}")
        require(obj["net"] == ("" if expected[pin].startswith("NC/") else expected[pin]), f"wrong source net on {pin}")
        _, kind, px, py = pins[pin]
        require((obj["layer"], kind) in ((1,"SMD"),(12,"DIP")), f"wrong copper layer on {pin}")
        seen.add(pin)
        x, y = detail["center"]["x"], detail["center"]["y"]
        if ref in moved:
            a, b, before = moved[ref]["from"]
            u, v, after = final[ref]
            turn = (after - before) % 360
            require(turn in (0, 90, 180, 270), "unmodeled component rotation")
            dx, dy = x-a, y-b
            rx, ry = [(dx,dy),(-dy,dx),(-dx,-dy),(dy,-dx)][int(turn//90)]
            x, y = u+rx, v+ry
        error = max(abs(x*0.0254-px), abs(y*0.0254-py))
        require(error <= 0.0013, f"{pin}: probe position differs from native pad and actual placement")
        maximum = max(maximum, error)
    require(seen == set(expected), "native readback omits fixture pins")
    return round(maximum, 8)


def capsule(a, b, radius, outer):
    require(radius > 0, "invalid copper or drill diameter")
    # An inscribed polygon is used for the inner disk. The larger polygon's
    # apothem is the requested radius. The 1 nm allowance separates equality.
    radius = (radius + 1e-6) / cos(pi / (4 * QUADRANT_SEGMENTS)) if outer else radius - 1e-6
    require(radius > 0, "feature too small for the numerical allowance")
    axis = Point(a) if a == b else LineString([a, b])
    return axis.buffer(radius, quad_segs=QUADRANT_SEGMENTS)


def copper_shape(obj, outer):
    tool = getattr(obj, "aperture", None)
    require(isinstance(tool, (CircleAperture, ObroundAperture, RectangleAperture))
            and obj.polarity_dark and obj.unit == tool.unit == MM and tool.hole_dia is None,
            "expected positive millimetre copper with solid apertures")
    if isinstance(obj, Line) and isinstance(tool, CircleAperture):
        return capsule((obj.x1, obj.y1), (obj.x2, obj.y2), tool.diameter / 2, outer)
    require(isinstance(obj, Flash), f"unsupported plotted object {type(obj).__name__}")
    x, y = obj.x, obj.y
    if isinstance(tool, CircleAperture):
        return capsule((x,y), (x,y), tool.diameter / 2, outer)
    if isinstance(tool, RectangleAperture):
        return box(x-tool.w/2, y-tool.h/2, x+tool.w/2, y+tool.h/2)
    require(isinstance(tool, ObroundAperture), f"unsupported aperture {type(tool).__name__}")
    dx, dy = max(0, tool.w-tool.h)/2, max(0, tool.h-tool.w)/2
    return capsule((x-dx,y-dy), (x+dx,y+dy), min(tool.w,tool.h)/2, outer)


def load_layer(raw, side, npth):
    lines = raw.decode("ascii").rstrip().splitlines()
    require(f"G04 Layer: {side}Layer*" in lines and "G04 Scale: 100 percent, Rotated: No, Reflected: No*" in lines
            and "%FSLAX45Y45*%" in lines and "%MOMM*%" in lines and lines[-1] == "M02*", "unexpected Gerber image")
    with catch_warnings():
        simplefilter("error")
        objects = GerberFile.from_string(raw.decode("ascii")).objects
    result = []
    removed = set()
    for obj in objects:
        # A same-centre/same-diameter circular flash is entirely removed by this drill.
        # Cancel this exact identity before independently approximating the two circles.
        if isinstance(obj, Flash) and isinstance(obj.aperture, CircleAperture):
            key = (obj.x, obj.y, obj.aperture.diameter)
            if key in npth:
                require(obj.polarity_dark and obj.unit == obj.aperture.unit == MM and obj.aperture.hole_dia is None,
                        "unexpected NPTH flash")
                removed.add(key)
                continue
        result.append(obj)
    require(removed == npth, "unmatched non-plated drill flash")
    return result


def verify_profile(raw, dims, plots):
    width, height = (round(dims[k]*0.0254, 5) for k in ("widthMil","heightMil"))
    corners = [(0,0),(width,0),(width,height),(0,height),(0,0)]
    expected = Counter(tuple(sorted((a,b))) for a,b in zip(corners,corners[1:]))
    with catch_warnings():
        simplefilter("error")
        boundary = GerberFile.from_string(raw.decode("ascii")).objects
    require(all(isinstance(o,Line) and o.polarity_dark and o.unit == MM for o in boundary),
            "unsupported manufacturing profile")
    require(Counter(tuple(sorted(((o.x1,o.y1),(o.x2,o.y2)))) for o in boundary) == expected,
            "manufacturing outline differs or has cutouts")
    profile = box(0,0,width,height)
    require(all(profile.contains_properly(copper_shape(o,True)) for layer in plots.values() for o in layer),
            "copper meets the board profile")
    return [width, height]


def registered_point(name, xy, options):
    hits = [p for p in options if dist(xy, p) <= REGISTER_MM]
    require(len(hits) == 1, f"{name}: expected one registration, found {len(hits)}")
    return hits[0]


def connected_partition(layers, holes, pins, outer):
    drilled = union_all([capsule(point, point, diameter/2, not outer) for point, (diameter, _) in holes.items()])
    surfaces = {}
    parents = {}
    for side, objects in layers.items():
        image = union_all([copper_shape(obj, outer) for obj in objects])
        artwork = image.difference(drilled)
        polygons = [artwork] if artwork.geom_type == "Polygon" else list(artwork.geoms)
        require(all(p.geom_type == "Polygon" and p.is_valid and p.area > 0 for p in polygons), "ambiguous etched geometry")
        surfaces[side] = polygons
        parents.update({(side,i):(side,i) for i in range(len(polygons))})

    def root(key):
        while key != parents[key]:
            key = parents[key]
        return key

    def component(side, witness, label):
        matches = [i for i, polygon in enumerate(surfaces[side]) if polygon.covers(witness)]
        require(len(matches) == 1, f"{label}: ambiguous or absent {side} copper")
        return side, matches[0]

    barrels = {}
    for (x,y), (diameter, plating) in holes.items():
        if plating == "PTH":
            # Entire closed ring must lie on one component on each face, after all
            # holes have been subtracted. Its inner edge also has to meet the bore:
            # verify a full copper disk in the undrilled artwork and clearance to
            # every other drill below in review(). The PTH file supplies the layer span.
            ring = Point(x,y).buffer(diameter/2 + ANNULUS_MM, quad_segs=QUADRANT_SEGMENTS).exterior
            top, bottom = (component(s, ring, f"plated bore {x},{y}") for s in SIDES)
            parents[root(bottom)] = root(top)
            barrels[x,y] = top

    groups = defaultdict(list)
    for pin, (_, kind, x, y) in pins.items():
        if kind == "DIP":
            key = barrels[registered_point(pin, (x,y), barrels)]
        else:
            key = component("Top", Point(x,y), pin)
        groups[root(key)].append(pin)
    return sorted(sorted(pins) for pins in groups.values()), len({root(key) for key in parents} - groups.keys())


def review(plots, holes, pins, expected, via_only=None):
    flashes = {s:[(o.x,o.y) for o in objects if isinstance(o,Flash)] for s,objects in plots.items()}
    occupied = set()
    dip_holes = set()
    for pin, (_, kind, x, y) in pins.items():
        for side in SIDES if kind == "DIP" else ("Top",):
            hit = side, registered_point(pin, (x,y), flashes[side])
            require(hit not in occupied, f"flash assigned to two different terminals: {pin}")
            occupied.add(hit)
        if kind == "DIP":
            centre = registered_point(pin, (x,y), [p for p,(_,role) in holes.items() if role=="PTH"])
            require(centre not in dip_holes, "same plated hole assigned to two terminals")
            dip_holes.add(centre)
    if via_only is not None:
        vias = Counter((point, diameter) for point, (diameter, p) in holes.items() if p=="PTH" and point not in dip_holes)
        require(vias == via_only, "via-only drill inventory differs from the plated holes beyond the DIP pins")
    solid = [union_all([copper_shape(o, False) for o in objects]) for objects in plots.values()]
    for point, (diameter, plating) in holes.items():
        if plating != "PTH":
            continue
        disc = capsule(point, point, diameter/2 + ANNULUS_MM, True)
        require(all(layer.covers(disc) for layer in solid), f"unproven copper annulus at {point}")
        require(all(dist(point, other) > (diameter+d)/2 + ANNULUS_MM for other,(d,_) in holes.items() if other != point),
                "intersecting drill keepouts")
    inner, outer = (connected_partition(plots, holes, pins, mode) for mode in (False, True))
    require(inner == outer, "copper connectivity differs between numerical envelopes")
    groups, unassigned = inner
    by_net = defaultdict(list)
    for pin, net in expected.items():
        by_net[net].append(pin)
    partitions = sorted(sorted(pins) for pins in by_net.values())
    probe_groups = defaultdict(list)
    for pin, (name, *_) in pins.items():
        probe_groups[name].append(pin)
    return {
        "geometryMatchesFixture": groups == partitions,
        "probeGroupsMatchFixture": sorted(sorted(pins) for pins in probe_groups.values()) == partitions,
        "orphanCopperComponents": unassigned, "conductiveComponents": len(groups) + unassigned,
        "assignedGroups": {name:sorted(items) for name, items in sorted(by_net.items()) if not name.startswith("NC/")},
        "isolatedUnusedPins": [g[0] for g in groups if len(g)==1 and expected[g[0]].startswith("NC/")],
        "actualGroups": groups,
        "probeAliases": {k:expected[v[0]] for k,v in sorted(probe_groups.items()) if k != expected[v[0]]},
    }


def audit(folder, hashes=None):
    raw = (folder / "output/gerber.zip").read_bytes()
    index = json.loads((hashes if hashes is not None else folder / "sha256.json").read_bytes())
    require(sha256(raw).hexdigest() == index["output/gerber.zip"], "frozen Gerber ZIP differs")

    def read_frozen(name):
        data = (folder / name).read_bytes()
        require(sha256(data).hexdigest() == index[name], "frozen file differs: " + name)
        return json.loads(data)

    spec = read_frozen("fixture.json")
    expected = fixture_pins(spec)
    with ZipFile(BytesIO(raw)) as archive:
        names = archive.namelist()
        require(len(names) == len(set(names)), "duplicate manufacturing archive members")
        regular_plots = {"Gerber_"+n for n in ("TopLayer.GTL","BottomLayer.GBL","TopSilkscreenLayer.GTO",
                         "BottomSilkscreenLayer.GBO","TopSolderMaskLayer.GTS","BottomSolderMaskLayer.GBS",
                         "TopPasteMaskLayer.GTP","BottomPasteMaskLayer.GBP","BoardOutlineLayer.GKO",
                         "DocumentLayer.GDL","DrillDrawingLayer.GDD")}
        require({n for n in names if n.lower().startswith("gerber_")} <= regular_plots,
                "unrecognized manufacturing layer stack")
        require({n for n in names if n.lower().endswith(".drl")} ==
                {"Drill_PTH_Through.DRL", "Drill_NPTH_Through.DRL", "Drill_PTH_Through_Via.DRL"}, "unrecognized drill stack")
        holes = {}
        for plating in ("PTH", "NPTH"):
            filename = f"Drill_{plating}_Through.DRL"
            for r in read_drills(archive.read(filename), filename)["rows"]:
                point = tuple(r["pointMm"])
                require("endMm" not in r and point not in holes and r["plating"] == plating, "ambiguous or slotted drill")
                holes[point] = r["diameterMm"], plating
        npth = {(x,y,d) for (x,y),(d,p) in holes.items() if p=="NPTH"}
        via_file = "Drill_PTH_Through_Via.DRL"
        via_rows = read_drills(archive.read(via_file), via_file)["rows"]
        require(all(row["plating"] == "PTH" and "endMm" not in row for row in via_rows), "invalid through via drill")
        via_only = Counter((tuple(r["pointMm"]),r["diameterMm"]) for r in via_rows)
        layers = {s:load_layer(archive.read(f"Gerber_{s}Layer.G{s[0]}L"), s, npth) for s in SIDES}
        outline = verify_profile(archive.read("Gerber_BoardOutlineLayer.GKO"), spec["outline"], layers)
        pins = probe_pins(json.loads(archive.read("FlyingProbeTesting.json")), expected)
    registration = register_sdk_pins(read_frozen("output/source-snapshot.json"), read_frozen("output/assembly-board.json"),
                                     read_frozen("output/report.json"), pins, expected)
    result = review(layers, holes, pins, expected, via_only)
    result.update(gerberZipSha256=sha256(raw).hexdigest(), fixtureSha256=index["fixture.json"],
                  terminalCount=len(pins), drillCounts=dict(Counter(p for _,p in holes.values())), outlineMm=outline,
                  duplicateViaDrillsMatched=via_only.total(), sdkPinMaxAxisErrorMm=registration,
                  polygonQuadrantSegments=QUADRANT_SEGMENTS, coordinateRegistrationMm=REGISTER_MM,
                  minimumProvenDesignAnnulusMm=ANNULUS_MM, gerbonara=version("gerbonara"),
                  shapely=version("shapely"), geos=geos_version_string)
    result["status"] = ("passed" if result["geometryMatchesFixture"] and result["probeGroupsMatchFixture"]
                        and not result["orphanCopperComponents"] else "failed")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="A-board run containing fixture.json and the original output files")
    parser.add_argument("--hashes", type=Path, help="Published SHA-256 index for this run (default: <folder>/sha256.json)")
    parser.add_argument("--verify", type=Path, help="Compare recomputed measurements with a prior report")
    args = parser.parse_args()
    result = audit(args.folder, args.hashes)
    if args.verify:
        require(result == json.loads(args.verify.read_bytes()), "stored copper connectivity evidence differs")
    print(json.dumps(result, indent=2))
    raise SystemExit(result["status"] != "passed")
