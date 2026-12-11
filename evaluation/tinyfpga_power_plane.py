"""Replay the two TinyFPGA-BX +3V3 airwires against frozen source and saved native copper."""

from collections import Counter, defaultdict
from decimal import Decimal
import gzip
import json
from math import isqrt
from zipfile import ZipFile

from drill_source_kicad import children, extract_holes, field
from holdout import digest
from kicad_outline_fidelity import board_tree
from pour_contours import segment_distance2, winding
from probe_tinyfpga_native_pair import ARCHIVE, CASE, PCB_NAME, RESULT
from tinyfpga_electrical import HASHES, REV, read_board
from tinyfpga_pad_geometry import extract_geometry


NET = "+3V3"
LAYER = "In2.Cu"
# One-based, full-board KiCad segment and via ordinals. Negative segments run
# from end to start. A pad entry joins two endpoints inside its solid rectangle.
FANOUT = {
    "U1.C6": (54, [483, 484, 459, "C15.1", 497]),
    "U1.C8": (55, [458, 456, 457, 455, 453, 454, "C14.1", -452, -451]),
    "U1.H8": (57, [427, 428, 429, 430, 431, 449, 450]),
}
# Fixed witnesses in the saved fill. No centreline here is proposed new copper.
CORRIDORS = {
    ("U1.C6", "U1.C8"): [(151.695987, 111.048068), (153.929411, 112.244588)],
    ("U1.C8", "U1.H8"): [(153.929411, 111.884588), (153.5, 108.625), (153.75, 108.5),
        (156, 108.5), (157.125, 109.125), (157.25, 109.75), (156.125, 116.5),
        (155, 117.5), (154.75, 117.5), (153.993445, 117.194042)],
}
NATIVE_MEMBER = "TinyFPGA-BX/pcb/TinyFPGA-BX.epcb2"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def nm(value):
    n = Decimal(str(value)) * 1_000_000
    require(n == int(n), "KiCad dimension is off the nanometre grid")
    return int(n)


def pt(pair):
    x, y = pair
    return nm(x), nm(y)


def mm(point):
    return [v/1_000_000 for v in point]


def native_pt(x, y):
    # The host writes mil and positive Y up. Register to the nearest source nm.
    return round(x*25_400), round(-y*25_400)


def distance_floor(a, b, c, d):
    num, den = segment_distance2(a, b, c, d)
    return isqrt(num//den)


def drill_clearance(a, b, holes):
    return min(distance_floor(a, b, start, end) - radius for start, end, radius in holes)


def measure_corridor(points, contour, holes):
    """Lower bound in nm for the radius along an entire polyline, including drill voids."""
    require(len(contour) >= 3 and len(points) >= 2 and holes, "Incomplete plane geometry")
    xs, ys = zip(*contour)
    ring = {"bounds": (min(xs), min(ys), max(xs), max(ys)),
            "edges": list(zip(contour, contour[1:] + contour[:1]))}
    require(all(winding(p, ring) != 0 for p in points), "Witness vertex outside saved fill")
    clearance = min(distance_floor(a, b, c, d) for a, b in zip(points, points[1:]) for c, d in ring["edges"])
    hole_gap = min(drill_clearance(a, b, holes) for a, b in zip(points, points[1:]))
    require(min(clearance, hole_gap) > 0, "Witness crosses a fill contour or drill")
    return {"contourClearanceLowerNm": clearance, "holeClearanceLowerNm": hole_gap,
            "availableRadiusLowerNm": min(clearance, hole_gap)}


def source_copper(raw):
    tree = board_tree(raw)
    geom = extract_geometry(raw)
    drills = extract_holes(raw)
    require(geom["status"] == drills["status"] == "observed", "Incomplete source geometry")
    _, numbered, _ = read_board(raw)
    pads = {p["ref"]+"."+p["number"]: p for p in geom["pads"] if p["number"] and
            {r["net"] for r in numbered[p["ref"], p["number"]]} == {NET}}
    code, = [n[1] for n in children(tree, "net") if n[2] == NET]
    zone, = [z for z in children(tree, "zone") if field(z, "net_name") == [NET] and field(z, "layer") == [LAYER]]
    require(field(zone, "net") == [code], "Wrong source zone net")
    filled, = children(zone, "filled_polygon")
    contour = [pt(row[1:]) for row in field(filled, "pts") if row[0] == "xy"]
    require(len(contour) == len(field(filled, "pts")), "Unknown vertex in saved fill")
    lines = {i: (pt(field(s, "start")), pt(field(s, "end")), nm(field(s, "width")[0]), field(s, "layer")[0])
             for i, s in enumerate(children(tree, "segment"), 1) if field(s, "net") == [code]}
    vias = {i: (pt(field(v, "at")), nm(field(v, "size")[0]), nm(field(v, "drill")[0]))
            for i, v in enumerate(children(tree, "via"), 1) if field(v, "net") == [code]}
    holes = [(pt(r["pointMm"]), pt(r.get("endMm", r["pointMm"])), (nm(r["diameterMm"])+1)//2)
             for r in drills["rows"]]
    return {"pads": pads, "lines": lines, "vias": vias, "contour": contour, "holes": holes,
            "stack": geom["copperLayers"], "zoneOutlines": len(children(zone, "polygon")),
            "zones": [{"net": field(z, "net_name")[0], "layer": field(z, "layer")[0],
                       "fills": len(children(z, "filled_polygon"))} for z in children(tree, "zone")]}


def branch_upper_bound(src):
    # Round-ended lines, vias enlarged to solid disks even through their bores,
    # and pad circumscribed disks (any angle). An isolated cluster with this
    # superset of copper cannot acquire a connection by shrinking to its real shape.
    circles = []
    for key, pad in src["pads"].items():
        w, h = map(nm, pad["sizeMm"])
        radius = (w+1)//2 if pad["shape"] == "circle" else (isqrt(w*w+h*h)+2)//2
        p = pt(pad["centerMm"])
        circles.append((key, set(pad["copperLayers"]), p, p, radius))
    for i, (p, dia, _) in src["vias"].items():
        circles.append((f"via[{i}]", set(src["stack"]), p, p, (dia+1)//2))
    for i, (a, b, w, lay) in src["lines"].items():
        circles.append((f"segment[{i}]", {lay}, a, b, (w+1)//2))
    groups = [{i} for i in range(len(circles))]
    for i, (_, layers, a, b, r) in enumerate(circles):
        for j, (_, other_layers, c, d, s) in enumerate(circles[:i]):
            if groups[i] is groups[j] or layers.isdisjoint(other_layers):
                continue
            n, den = segment_distance2(a, b, c, d)
            if n <= (r+s)**2*den:
                union = groups[i] | groups[j]
                for k in union:
                    groups[k] = union
    result = {}
    for name in FANOUT:
        i, = [i for i, item in enumerate(circles) if item[0] == name]
        keys = {circles[j][0] for j in groups[i]}
        require(keys.intersection(FANOUT) == {name}, "Pour-free copper upper bounds overlap across branches")
        result[name] = {"pads": sorted(keys.intersection(src["pads"])), "objects": len(keys)}
    require(sum(x["objects"] for x in result.values()) == len(circles), "Unrepresented source branch")
    return result


def native_documents(raw):
    docs = {}
    current = None
    for line in raw.splitlines():
        header, data = line.split(b"||", 1)
        h, d = json.loads(header), json.loads(data.removesuffix(b"|"))
        kind = h["type"]
        if kind == "DOCHEAD":
            require(d["uuid"] not in docs, "Duplicate native document")
            current = docs[d["uuid"]] = defaultdict(dict)
            current[kind][""] = d
        elif current is not None:
            key = h.get("id", "")
            require(key not in current[kind], "Duplicate native record")
            current[kind][key] = d
    return docs


def find_native_pad(name, board, docs, source):
    ref, pin = name.split(".")
    attrs = list(board["ATTR"].values())
    owner, = [r["parentId"] for r in attrs if r["key"] == "Designator" and r["value"] == ref]
    fp, = [r["value"] for r in attrs if r["key"] == "Footprint" and r["parentId"] == owner]
    comp = board["COMPONENT"][owner]
    (key, pad), = [(k, p) for k, p in docs[fp]["PAD"].items() if p["num"] == pin]
    assigned, = [r["padNet"] for k,r in board["PAD_NET"].items() if json.loads(k) == ["PAD_NET", owner, pin, key]]
    require(assigned == NET and comp["layerId"] == pad["layerId"] == 1 and pad["hole"]["width"] == pad["hole"]["height"] == 0
            and pad["padOffsetX"] == pad["padOffsetY"] == pad["padAngle"] == 0 and not pad["specialPad"], "Unsupported native pad")
    x, y = pad["centerX"], pad["centerY"]
    x, y = {0: (x, y), 90: (-y, x), 180: (-x, -y), 270: (y, -x)}[comp["angle"] % 360]
    center = native_pt(comp["x"]+x, comp["y"]+y)
    shape = pad["defaultPad"]
    require(center == pt(source["centerMm"]) and comp["angle"] % 360 == source["angleDeg"]
            and shape["padType"] == {"circle":"ELLIPSE", "rect":"RECT"}[source["shape"]] and not shape.get("radius")
            and [round(shape[k]*25_400) for k in ("width", "height")] == list(map(nm, source["sizeMm"])),
            "Native witness pad differs from source geometry")
    return owner+key


def rectangle_margin(p, pad):
    require(pad["shape"] == "rect" and pad["copperLayers"] == ["F.Cu"] and pad["padType"] == "smd",
            "Unsupported intermediate pad")
    w, h = map(nm, pad["sizeMm"])
    if pad["angleDeg"] in (90, 270):
        w, h = h, w
    else:
        require(pad["angleDeg"] in (0, 180), "Unsupported pad rotation")
    x, y = pt(pad["centerMm"])
    return min(w//2-abs(p[0]-x), h//2-abs(p[1]-y))


def fanout(name, src, board, docs, native_lines):
    via_index, route = FANOUT[name]
    center, diameter, hole = src["vias"][via_index]
    key, = [k for k,v in board["VIA"].items() if v["netName"] == NET and native_pt(v["centerX"], v["centerY"]) == center]
    via = board["VIA"][key]
    require(via["layerId"] == 12 and via["viaType"] == "NORMAL" and via["unusedInnerLayers"] == []
            and [round(via[k]*25_400) for k in ("viaDiameter", "holeDiameter")] == [diameter, hole] and diameter > hole > 0,
            "Source/native through annuli differ")
    remaining = [h for h in src["holes"] if h != (center, center, hole//2)]
    require(len(remaining) + 1 == len(src["holes"]) and drill_clearance(center, center, remaining) > diameter//2,
            "Overlapping drill at the source via")
    pad = src["pads"][name]
    require(pad["padType"] == "smd" and pad["shape"] == "circle" and pad["copperLayers"] == ["F.Cu"],
            "Unsupported endpoint pad")
    last = pt(pad["centerMm"])
    through_pad = None
    steps = []
    for step in route:
        if isinstance(step, str):
            through_pad = src["pads"][step]
            steps.append({"pad":step, "nativeId":find_native_pad(step, board, docs, through_pad)})
            continue
        a, b, width, layer = src["lines"][abs(step)]
        match, = [k for k,(u,v,w) in native_lines.items() if w == width and {a,b} == {u,v}]
        if step < 0:
            a, b = b, a
        require(layer == "F.Cu" and width > 0, "Witness line layer or width mismatch")
        if through_pad:
            require(all(rectangle_margin(p, through_pad) > 0 for p in (a,last)) and
                    drill_clearance(last, a, src["holes"]) > 0, "Discontinuous intermediate SMD pad")
            through_pad = None
        else:
            require(a == last, "Open fanout centreline")
        if b == center and step == route[-1]:
            require(distance_floor(a, a, center, center) > diameter//2 and drill_clearance(a,b,remaining) > 0,
                    "Final line misses an intact annulus")
        else:
            require(drill_clearance(a,b,src["holes"]) > 0, "Source drill cuts fanout centreline")
        last = b
        steps.append({"sourceSegment":abs(step), "nativeLine":match})
    require(last == center and not through_pad, "Fanout misses via")
    return {"pad":name, "nativePad":find_native_pad(name, board, docs, pad), "padMm":pad["centerMm"], "steps":steps,
            "sourceVia":via_index, "nativeVia":key, "viaMm":mm(center), "diameterMm":diameter/1e6,
            "drillMm":hole/1e6}


def line_differences(src, board, docs, lines):
    def signature(a, b, width, layer):
        return (min(a, b), max(a, b), width, layer)

    source = {signature(*row): i for i, row in src["lines"].items()}
    native = {}
    by_id = {}
    for k, r in lines.items():
        a, b = native_pt(r["startX"], r["startY"]), native_pt(r["endX"], r["endY"])
        width = round(r["width"]*25_400)
        layer = {1:"F.Cu", 2:"B.Cu", 16:"In2.Cu"}[r["layerId"]]
        native[signature(a, b, width, layer)] = k
        by_id[k] = (a, b, width, layer)
    require(len(source) == len(src["lines"]) and len(native) == len(lines) and not native.keys()-source.keys(),
            "Duplicate or unmatched native trace")
    missing = sorted(source[s] for s in source.keys()-native.keys())
    require(missing == [418, 488, 519], "Unexpected omitted traces")
    a, b, w, _ = src["lines"][418]
    p, dia, drill = src["vias"][46]
    v = board["VIA"]["ie760"]
    near, far = sorted(by_id["ie759"][:2], key=lambda q: distance_floor(q,q,p,p))
    require(v["netName"] == NET and native_pt(v["centerX"],v["centerY"]) == p == b
            and [round(v[k]*25_400) for k in ("viaDiameter","holeDiameter")] == [dia,drill]
            and near == a and distance_floor(near,near,p,p) < drill//2
            and distance_floor(far,far,p,p) > dia//2 and by_id["ie759"][3] == "F.Cu",
            "Remaining native trace does not cross the through annulus")
    pad = src["pads"]["R6.1"]
    find_native_pad("R6.1", board, docs, pad)
    a, b, w, _ = src["lines"][488]
    margin = min(rectangle_margin(p,pad) for p in (a,b)) - (w+1)//2
    require(margin > 0 and b in by_id["ie836"][:2] and by_id["ie836"][3] == "F.Cu",
            "Remaining trace not attached to R6.1")
    a, b, w, layer = src["lines"][519]
    left, right = by_id["ie870"], by_id["ie871"]
    require(a in left[:2] and b in right[:2] and left[2:] == right[2:] == (w,layer)
            and (a[0]-b[0])**2 + (a[1]-b[1])**2 < w*w, "Native trace caps no longer overlap")
    reasons = {418:"ie759 crosses ie760 annulus", 488:"inside R6.1, attached to ie836",
               519:"ie870 and ie871 end caps overlap on In2.Cu"}
    return {"matched":len(native), "sourceOnly":[{"sourceSegment":i, "startMm":mm(src["lines"][i][0]),
            "endMm":mm(src["lines"][i][1]), "widthMm":src["lines"][i][2]/1e6, "layer":src["lines"][i][3],
            "retainedContact":reasons[i]} for i in missing], "R6PadMarginLowerNm":margin}


def review():
    with ZipFile(CASE/"project-input.zip") as archive:
        raw = archive.read(PCB_NAME)
    native_zip = RESULT/ARCHIVE
    with ZipFile(native_zip) as archive:
        native = archive.read(NATIVE_MEMBER)
    frozen = json.loads((RESULT/"report.json").read_bytes())
    require(digest(raw) == HASHES[PCB_NAME] == frozen["pcbSha256"] and digest(native_zip.read_bytes()) == frozen["zipSha256"],
            "Source or paired ZIP differs from frozen revision")
    src = source_copper(raw)
    docs = native_documents(native)
    (board_id, board), = [(k,d) for k,d in docs.items() if d["DOCHEAD"][""]["docType"] == "PCB"]
    original_file = RESULT/"led-route/original.json.gz"
    cold = json.loads(gzip.decompress(original_file.read_bytes()))
    host = cold["host"]
    require(board_id == cold["binding"]["pcb"] == host["boardId"] and host["ratlineCalculation"] == "active",
            "Cold read belongs to another board or inactive ratsnest")
    layers = {json.loads(k)[1]: r["layerName"] for k,r in board["LAYER"].items() if r["use"]}
    require(layers.get(16) == LAYER and layers.get(15) == "In1.Cu", "Wrong saved native copper stack")
    pours = [{"id":k, "layer":p["layerId"], "net":p["netName"]} for k,p in board["POUR"].items()]
    fills = [json.loads(k)[1] for k in board["POURED"]]
    require(len(pours) == 1 and pours[0]["net"] == "GND" and pours[0]["layer"] == 15 and fills == [pours[0]["id"]]
            and all(r["polyType"] == "BOARD_OUTLINE" and r["layerId"] == 11 for r in board["POLY"].values()),
            "Native pour inventory has changed")
    lines = {k:r for k,r in board["LINE"].items() if r["netName"] == NET}
    front = {k:(native_pt(r["startX"],r["startY"]), native_pt(r["endX"],r["endY"]), round(r["width"]*25_400))
             for k,r in lines.items() if r["layerId"] == 1}
    branches = branch_upper_bound(src)
    paths = {name:fanout(name,src,board,docs,front) for name in FANOUT}
    corridors = []
    for pins, waypoints in CORRIDORS.items():
        points = list(map(pt, waypoints))
        measure = measure_corridor(points, src["contour"], src["holes"])
        ring_gaps = []
        for pin, point in zip(pins, (points[0], points[-1])):
            center, diameter, hole = src["vias"][FANOUT[pin][0]]
            sq = (point[0]-center[0])**2 + (point[1]-center[1])**2
            # Floor the two margins independently; never round a test upward.
            root = isqrt(sq)
            ring_gaps.append(min(root - (hole+1)//2, diameter//2 - root - int(root*root != sq)))
        radius = min(measure["availableRadiusLowerNm"], *ring_gaps)
        require(radius >= 20_000, "No certified 0.04 mm corridor through both annuli")
        corridors.append({"pins":list(pins), "pointsMm":waypoints, **measure, "endpointAnnulusMarginsLowerNm":ring_gaps,
                          "certifiedWidthLowerMm":2*radius/1e6})
    native_pins = {v["nativePad"]:k for k,v in paths.items()}
    rats = []
    for r in host["rats"]:
        if r["net"] != NET:
            continue
        pins = []
        for end in ("start", "end"):
            pin = native_pins[r[end+"Id"]]
            require(native_pt(r[end]["x"], r[end]["y"]) == pt(paths[pin]["padMm"]), "Rat endpoint moved")
            pins.append(pin)
        rats.append({"id":r["primitiveId"], "pins":pins})
    require(Counter(frozenset(r["pins"]) for r in rats) == Counter(map(frozenset,CORRIDORS.keys())), "Target rats differ")
    leaves = [r for r in host["drc"] if r["kind"] == "No Connection" and any(k in native_pins for _,k in r["objects"])]
    drc = []
    for r in leaves:
        (kind, key), = r["objects"]
        pin = native_pins[key]
        require(kind == "SMD Pad" and r["layers"] == [1] and native_pt(**r["position"]) == pt(paths[pin]["padMm"]),
                "DRC endpoint differs from pad or layer")
        drc.append(pin)
    require(sorted(drc) == sorted(paths), "Three pin DRC leaves required")
    return {"revision":REV, "sourcePcbSha256":digest(raw), "nativeZipSha256":frozen["zipSha256"],
            "nativePcbMember":NATIVE_MEMBER, "nativePcbSha256":digest(native), "coldReadSha256":digest(original_file.read_bytes()),
            "pcbUuid":board_id, "coordinateFrame":"KiCad mm, X right and Y down", "hostVersion":frozen["host"],
            "sourceZones":src["zones"], "sourceTargetOutlines":src["zoneOutlines"], "sourceTargetFillVertices":len(src["contour"]),
            "sourceTargetLinesByLayer":dict(sorted(Counter(l[3] for l in src["lines"].values()).items())),
            "sourceTargetVias":len(src["vias"]), "sourceTargetPads":len(src["pads"]), "sourceDrillsChecked":len(src["holes"]),
            "sourcePourFreeComponentUpperBounds":branches, "nativePours":pours, "nativePouredParents":fills,
            "targetLineComparison":line_differences(src, board, docs, lines),
            "nativeTargetLinesByLayer":dict(sorted(Counter(str(l["layerId"]) for l in lines.values()).items())),
            "nativeTargetVias":sum(v["netName"] == NET for v in board["VIA"].values()), "frontFanouts":paths,
            "sourceInnerPlaneWitnesses":corridors, "originalRatlines":rats, "originalNoConnectionPins":sorted(drc)}


if __name__ == "__main__":
    print(json.dumps(review(), ensure_ascii=False, indent=2))
