"""Bound the full native CS capsule's clearance to the same reopened export's bottom GND copper."""
import argparse
from collections import Counter
from fractions import Fraction
from functools import cmp_to_key
from hashlib import sha256
import json
from math import gcd, isqrt
from pathlib import Path
import re

from gerber_pour import LAYER_NAMES, parse_outer_pour, check, MAX_BYTES, MAX_COMMANDS, MOTION, NET, SELECT, Unsupported
from pour_contours import segment_distance2, point_distance2, winding


FULL_APERTURE = re.compile(r"%ADD([1-9]\d{1,3})([A-Za-z_][A-Za-z0-9_.]*)(?:,([^*%]+))?\*%")


def sqrt_bounds(squared):
    n, d = squared
    floor = isqrt(n // d)
    return floor, floor if floor*floor*d == n else floor+1


def capsule_gap(squared, diam_sum):
    low, high = sqrt_bounds(squared)
    # Double-nanometers retain half-nm radii.
    return max(0, 2*low-diam_sum), max(0, 2*high-diam_sum)


def box_distance(a, b, box):
    x, y, u, v = box
    if any(x <= p[0] <= u and y <= p[1] <= v for p in (a,b)):
        return (0,1)
    corners = [(x,y),(u,y),(u,v),(x,v),(x,y)]
    return min((segment_distance2(a,b,c,d) for c,d in zip(corners,corners[1:])), key=lambda f: Fraction(*f))


def primitive(p):
    factor = gcd(*p)
    return (p[0]//factor,p[1]//factor)


def polar_order(a,b):
    def half(p):
        return int(p[1]<0 or (p[1]==0 and p[0]<0))
    if half(a) != half(b):
        return half(a)-half(b)
    cross = a[0]*b[1]-a[1]*b[0]
    return (cross<0)-(cross>0)


def arc_quadrants(obj):
    c = obj["centerNm"]
    a,b = [primitive((p[0]-c[0],p[1]-c[1])) for p in (obj["startNm"],obj["endNm"])]
    if obj["clockwise"]:
        a,b=b,a
    check(a != b or obj["fullCircle"], "ambiguous-collinear-arc-directions")
    rays = sorted({(1,0),(0,1),(-1,0),(0,-1),a,b},key=cmp_to_key(polar_order))
    start = rays.index(a)
    cycle = rays[start:]+rays[:start]+[a]
    return list(zip(cycle,cycle[1:]))[:cycle.index(b,1)]


def ray_box(c, ray, radii2):
    # Outward-round the Cartesian range of the two limiting radii on this ray.
    axis_limits = []
    denominator = ray[0]**2+ray[1]**2
    for axis in (0,1):
        values = []
        for radius2 in radii2:
            floor, ceil = sqrt_bounds((radius2*ray[axis]**2,denominator))
            values.extend((floor,ceil) if ray[axis]>=0 else (-ceil,-floor))
        axis_limits.append((c[axis]+min(values),c[axis]+max(values)))
    return axis_limits[0][0],axis_limits[1][0],axis_limits[0][1],axis_limits[1][1]


def enclosing_box(left, right):
    return (min(left[0], right[0]), min(left[1], right[1]),
            max(left[2], right[2]), max(left[3], right[3]))


def sector_box(c, u, v, radii2):
    return enclosing_box(ray_box(c, u, radii2), ray_box(c, v, radii2))


def region_sq(a,b,outer,holes):
    best = None
    inside = False
    for n,pts in enumerate([outer,*holes]):
        xs,ys = zip(*pts)
        edges = list(zip(pts,pts[1:]))
        if winding(a,{"bounds":(min(xs),min(ys),max(xs),max(ys)),"edges":edges}):
            inside = n==0
        for c,d in edges:
            numerator, denom = segment_distance2(a,b,c,d)
            if best is None or numerator*best[1] < best[0]*denom:
                best = numerator,denom
    return (0,1) if inside else best


def arc_ray_upper(box, a, b, combined, incumbent):
    # A continuous directed Gerber arc crosses every interior ray of its sweep.
    # At the selected angle its point lies in this rounded annular ray box.
    # Point-to-segment distance is convex, so its maximum on the box occurs
    # at a corner. Accounting for both radii gives an upper bound on the gap
    # to a real swept disk, including when the two endpoint radii differ.
    left, bottom, right, top = box
    upper = 0
    for x in (left, right):
        for y in (bottom, top):
            candidate = capsule_gap(point_distance2((x, y), a, b), combined)[1]
            if candidate >= incumbent:
                return incumbent
            upper = max(upper, candidate)
    return upper


def annulus_gap_lower(obj, a, b, combined):
    center = obj["centerNm"]
    inner2, outer2 = obj["radiusSquaredRangeNm2"]
    inner = isqrt(inner2)
    outer = sqrt_bounds((outer2, 1))[1]
    closest = sqrt_bounds(point_distance2(center, a, b))[0]
    farthest2 = max((p[0]-center[0])**2 + (p[1]-center[1])**2 for p in (a, b))
    farthest = sqrt_bounds((farthest2, 1))[1]
    # The whole arc is in the annulus and every trace center is in this radial
    # interval. Disjoint intervals certify a gap before any angular search.
    return max(0, 2*max(closest-outer, inner-farthest)-combined)


def measure(geometry, a, b, diameter, tolerance_nm=20, *, refine_arc_upper=False):
    """Return an outward-rounded interval in nm; any clear operation needs a separate Boolean evaluator."""
    check(geometry["status"]=="parsed" and a!=b and diameter>0,"missing-geometry-or-trace")
    lower = upper = None
    upper_witness = None
    arcs = []
    count = 0
    for i,obj in enumerate(geometry["objects"]):
        check(obj["polarity"]=="dark","mixed-polarity-distance-not-modeled")
        shape = obj["shape"]
        combined = diameter+obj.get("diameterNm",0)
        if shape=="round-arc":
            arcs.append((i,obj,combined))
            distances = [point_distance2(obj[k],a,b) for k in ("startNm","endNm")]
        elif shape=="round-line":
            distances = [segment_distance2(a,b,obj["startNm"],obj["endNm"])]
        elif shape=="circle-flash":
            distances = [point_distance2(obj["centerNm"],a,b)]
        elif shape=="region":
            distances = [region_sq(a,b,obj["boundaryNm"],obj["holesNm"])]
        else:
            raise Unsupported("unknown-geometry")
        for dist in distances:
            lo,hi = capsule_gap(dist,combined)
            if upper is None or hi<upper or (hi==upper and shape=="round-line" and upper_witness["primitive"]=="round-arc"):
                upper, upper_witness = hi, {"objectIndex":i,"primitive":shape, "sourceLine":obj["sourceLine"],
                                            "witness":"arc-end-cap" if shape=="round-arc" else "nearest-point"}
            if shape!="round-arc":
                lower = lo if lower is None else min(lower,lo)
    check(upper is not None,"empty-layer")
    for index,obj,combined in arcs:
        quadrants = arc_quadrants(obj)
        annulus_lo = annulus_gap_lower(obj, a, b, combined) if refine_arc_upper else 0
        if refine_arc_upper and annulus_lo >= upper-2*tolerance_nm:
            lower = annulus_lo if lower is None else min(lower, annulus_lo)
            continue
        roots = {ray: ray_box(obj["centerNm"], ray, obj["radiusSquaredRangeNm2"])
                 for ray in {ray for pair in quadrants for ray in pair}}
        work = [(u,v,roots[u],roots[v],0) for u,v in quadrants]
        while work:
            u,v,left,right,depth = work.pop()
            count += 1
            check(count <= 150_000,"arc-sector-budget-exhausted")
            # In one quadrant each direction component is monotone. Bounds
            # from the end rays enclose the sector and are reused by children.
            box = enclosing_box(left, right)
            lo,_ = capsule_gap(box_distance(a,b,box),combined)
            lo = max(lo, annulus_lo)
            if lo >= upper-2*tolerance_nm or depth >= 22:
                lower = lo if lower is None else min(lower,lo)
                continue
            # Equal-L1 interpolation of direction rays bisects a quadrant's angular parameter.
            nu,nv = abs(u[0])+abs(u[1]), abs(v[0])+abs(v[1])
            mid = primitive((u[0]*nv+v[0]*nu,u[1]*nv+v[1]*nu))
            check(mid not in (u,v),"unsplittable-arc-sector")
            middle = ray_box(obj["centerNm"], mid, obj["radiusSquaredRangeNm2"])
            if refine_arc_upper:
                hi = arc_ray_upper(middle, a, b, combined, upper)
                if hi < upper:
                    upper = hi
                    upper_witness = {
                        "objectIndex": index, "primitive": "round-arc", "sourceLine": obj["sourceLine"],
                        "witness": "bounded-point-on-arc", "ray": mid, "centerlineRayBoxNm": middle,
                    }
            work.extend([(u,mid,left,middle,depth+1),(mid,v,middle,right,depth+1)])
    check(lower is not None and 0<=lower<=upper,"inconsistent-distance-interval")
    return {"lowerNm":lower/2,"upperNm":upper/2,"lowerMil":lower/50_800,"upperMil":upper/50_800,
            "upperWitness":upper_witness,"arcBoxesChecked":count,"requestedArcToleranceNm":tolerance_nm}


def copper_block(lines):
    check(lines.count("G04 Copper Start*")==lines.count("G04 Copper End*")==1,"missing-unique-copper-block")
    check(lines.index("G04 Copper Start*") < lines.index("G04 Copper End*"), "reversed-copper-block")
    return lines[lines.index("G04 Copper Start*")+1:lines.index("G04 Copper End*")]


def object_net_command(line):
    if line.startswith("G04 #@!") and line.endswith("*"):
        return line[7:-1].strip()
    if line.startswith(("%TO.", "%TD")) and line.endswith("*%"):
        return line[1:-2]
    return None


def matching_plotted_tracks(full, a, b, width, tolerance_nm, expected_net=None, *, layer_id=2):
    """Read every track command and return matching circular-aperture straight strokes."""
    check(full.count("G04 Track Start*")==full.count("G04 Track End*")==1,"missing-unique-track-block")
    check(len(full) <= MAX_COMMANDS, "full-gerber-command-budget")
    check(type(layer_id) is int and layer_id in LAYER_NAMES, "unsupported-outer-layer")
    for header in (f"G04 Layer: {LAYER_NAMES[layer_id]}*", "G04 Scale: 100 percent, Rotated: No, Reflected: No*",
                   f"G04 Layer Configs: {layer_id}*"):
        prefix = header.split(": ",1)[0] + ": "
        check([l for l in full if l.startswith(prefix)] == [header], "conflicting-full-gerber-header")
    object_filters = [l for l in full if l.startswith("G04 Object Configs: ")]
    check(len(object_filters) == 1 and {"Track","CopperFilled"} <=
          set(object_filters[0].removeprefix("G04 Object Configs: ").removesuffix("*").split(",")),
          "full-export-needs-track-and-pour")
    for header in ("%MOMM*%", "%FSLAX45Y45*%"):
        check(full.count(header)==1, "ambiguous-full-gerber-geometry-frame")
    # Other pad/via aperture definitions may differ. Refuse any image/coordinate
    # transforms, negative polarity, step-repeat, or block apertures in this witness.
    region = ended = False
    current_net = track_start_net = None
    copper_start = full.index("G04 Copper Start*")
    for line in full:
        if not line.strip():
            continue
        check(not ended and len(line)<4096, "full-gerber-after-end-or-over-budget")
        if line in ("G04 Track Start*", "G04 Track End*", "G04 Copper Start*", "G04 Copper End*"):
            check(not region, "graphics-block-crosses-region")
            if line == "G04 Track Start*":
                track_start_net = current_net
        attribute = object_net_command(line)
        if attribute is not None:
            check(not region, "full-object-attribute-inside-region")
            if attribute.startswith("TO.N,") and NET.fullmatch(attribute[5:]):
                current_net = attribute[5:]
            elif attribute in ("TD", "TD.N"):
                current_net = None
            else:
                raise Unsupported("unknown-full-object-attribute")
            continue
        if re.fullmatch(r"G04 (?!#@!)[^*]*\*",line):
            continue
        if (FULL_APERTURE.fullmatch(line)
                or re.fullmatch(r"%AM[^%]+\*%",line) or line in ("%MOMM*%","%FSLAX45Y45*%","%LPD*%")):
            check(not region,"full-graphics-state-in-region")
        elif line == "G36*":
            check(not region,"nested-full-gerber-region")
            region = True
        elif line == "G37*":
            check(region,"unmatched-full-gerber-region-end")
            region = False
        elif line == "M02*":
            check(not region,"unclosed-full-gerber-region")
            ended = True
        elif not (line in ("G01*","G02*","G03*","G75*") or SELECT.fullmatch(line) or MOTION.fullmatch(line)):
            raise Unsupported("unknown-full-gerber-graphics-state")
    check(ended,"missing-full-gerber-M02")
    prefix=full[:copper_start]
    check(all(l in prefix for l in ("%MOMM*%","%FSLAX45Y45*%","G75*")) and
          all(not l.startswith(("%ADD","%AM")) for l in full[copper_start:]) and
          all(object_net_command(l) is None and (not l.strip() or l.startswith(("G04 ","%ADD","%AM")) or
              l in ("%MOMM*%","%FSLAX45Y45*%","G75*","%LPD*%")) for l in prefix),
          "unknown-full-gerber-initial-state")
    apertures = {}
    for line in full:
        if m := FULL_APERTURE.fullmatch(line):
            check(m[1] not in apertures, "duplicate-full-aperture-definition")
            apertures[m[1]] = Fraction(m[3])*1_000_000 if m[2] == "C" and re.fullmatch(r"\d+(?:\.\d+)?", m[3] or "") else None
    def close(p,q):
        return all(abs(x-y) <= tolerance_nm for x,y in zip(p,q))
    pos = tool = None
    hits=[]
    start=full.index("G04 Track Start*")+1
    check(start <= full.index("G04 Track End*"), "reversed-track-block")
    for i,l in enumerate(full[start:full.index("G04 Track End*")],start+1):
        attribute = object_net_command(l)
        if attribute is not None:
            track_start_net = attribute[5:] if attribute.startswith("TO.N,") else None
        elif m:=re.fullmatch(r"G54D(\d+)\*",l):
            tool=m[1]
        elif m:=re.fullmatch(r"G01X(-?\d+)Y(-?\d+)D(01|02)\*",l):
            end=(int(m[1])*10,int(m[2])*10)
            plotted_width = apertures.get(tool)
            check(m[3] != "01" or (pos is not None and tool in apertures), "unregistered-track-start-or-aperture")
            if (m[3]=="01" and pos is not None and plotted_width is not None and abs(plotted_width-width)<=tolerance_nm
                    and ((close(pos,a) and close(end,b)) or (close(pos,b) and close(end,a)))):
                check(expected_net is None or track_start_net in (None, expected_net), "track-net-attribute-disagrees-with-capture")
                check(plotted_width.denominator==1 and plotted_width>0 and pos!=end, "invalid-plotted-capsule")
                hits.append({"line":i, "startNm":pos, "endNm":end, "diameterNm":int(plotted_width)})
            pos=end
        elif m:=re.fullmatch(r"G0[23]X(-?\d+)Y(-?\d+)I-?\d+J-?\d+D01\*",l):
            # An explicitly curved track cannot be the requested single LINE.
            check(pos is not None and tool in apertures, "unregistered-track-start-or-aperture")
            pos = (int(m[1])*10, int(m[2])*10)
        elif l.strip():
            raise Unsupported("unmodeled-track-registration-command")
    return hits


def find_plotted_track(full, a, b, width, tolerance_nm, expected_net=None, *, layer_id=2):
    """Identify one actual stroke. The tolerance applies to locating the plotted trace, never to its measured geometry."""
    hits = matching_plotted_tracks(full, a, b, width, tolerance_nm, expected_net, layer_id=layer_id)
    check(len(hits)==1,"cannot-uniquely-register-native-capsule-in-full-gerber")
    return hits[0]


def track_registration(full, a, b, width):
    return find_plotted_track(full, a, b, width, tolerance_nm=0)["line"]


def read_exports(directory, native):
    contents={}
    for name in ("bottom-full.gbl","bottom-copperfilled.gbl"):
        receipt=native["gerber"][name]
        with (directory/name).open("rb") as stream:
            raw=stream.read(MAX_BYTES+1)
        options=receipt["options"]
        check(len(raw)<=MAX_BYTES and len(raw)==receipt["bytes"] and sha256(raw).hexdigest()==receipt["sha256"],
              "gerber-capture-hash-or-length-mismatch")
        check(options["layers"]==[{"layerId":2,"isMirror":False}] and options["layers"][0]["isMirror"] is False
              and type(options["layers"][0]["layerId"]) is int and options["unit"]=="mm"
              and options["digitalFormat"]=={"integerNumber":4,"decimalNumber":5} and
              options["objects"]==(None if name=="bottom-full.gbl" else ["CopperFilled"]), "export-options-mismatch")
        contents[name]=raw
    return contents


def pour_geometry(contents, *, layer_id=2):
    prefix, ext = ("top", "gtl") if layer_id == 1 else ("bottom", "gbl")
    raw = contents[f"{prefix}-copperfilled.{ext}"]
    geometry = parse_outer_pour(raw, layer_id)
    check(geometry["status"]=="parsed","pour-parse: "+str(geometry.get("reason")))
    full=contents[f"{prefix}-full.{ext}"].decode("ascii").splitlines()
    filtered=raw.decode("ascii").splitlines()
    block=copper_block(filtered)
    check(copper_block(full)==block,"full-vs-filtered-copper-block-differs")
    begin, end = filtered.index("G04 Copper Start*"), filtered.index("G04 Copper End*")
    # A leading state change can alter an otherwise identical block. A defined
    # aperture selected after all drawn copper cannot alter any earlier stroke.
    # parse_bottom_pour checks definitions, drawing commands and final M02.
    check(all(begin + 1 < o["sourceLine"] < end + 1 for o in geometry["objects"]),
          "filtered-geometry-outside-copper-block")
    check(all(not l.strip() or l.startswith(("G04 ", "%ADD")) or l in ("%MOMM*%", "%FSLAX45Y45*%", "G75*", "%LPD*%")
              for l in filtered[:begin]) and
          all(not l.strip() or l.startswith("G04 ") or l == "M02*" or SELECT.fullmatch(l) for l in filtered[end+1:]),
          "filtered-graphics-state-outside-copper-block")
    tools = {m[1] for line in block if (m := SELECT.fullmatch(line))}
    def selected_definitions(lines):
        return Counter(line for line in lines if (m := re.match(r"%ADD(\d+)\D", line)) and m[1] in tools)
    check(selected_definitions(full) == selected_definitions(filtered)
          and all(line in full for line in ("%MOMM*%","%FSLAX45Y45*%","G75*")),
          "full-vs-filtered-aperture-or-coordinate-format-differs")
    return geometry, full


def audit(directory):
    native_bytes=(directory/"native.json").read_bytes()
    native=json.loads(native_bytes)
    contents=read_exports(directory,native)
    frames=native["frames"]
    linked=[p for p in frames if p["linked"] is not None]
    actual=native["globalBottomPoured"]
    check(len(actual)==len(linked)==1 and actual[0]["net"]==linked[0]["net"]=="GND" and
          actual[0]["layer"]==linked[0]["layer"]==2 and actual[0]["parent"]==linked[0]["id"] and
          actual[0]["id"]==linked[0]["linked"]["id"] and actual[0]["parent"]==linked[0]["linked"]["parent"] and
          actual[0]["fillCount"]==len(linked[0]["linked"]["fills"])>0, "bottom-fill-net-not-uniquely-identified")
    trace=native["trace"]
    check(trace["net"]=="CS" and trace["layer"]==2 and native["unit"]=="mil","wrong-target-trace")
    def nm(v):
        value=Fraction(str(v))*25400
        check(value.denominator==1,"sub-nm-trace-not-supported")
        return int(value)
    a,b=[tuple(nm(x) for x in trace[k]) for k in ("a","b")]
    width=nm(trace["widthMil"])
    geometry,full=pour_geometry(contents)
    registration=track_registration(full,a,b,width)
    counts=Counter(obj["shape"] for obj in geometry["objects"])
    return {"status":"bounded","boardId":native["boardId"],"trace":trace,"nativeSha256":sha256(native_bytes).hexdigest(),
            "nativeDesignHash":native["normalizedRecordSha256"],"maskedSha256":native["maskedSha256"],
            "rawGerberSha256":geometry["sha256"],"fullGerberSha256":sha256(contents["bottom-full.gbl"]).hexdigest(),
            "registeredFullTrackLine":registration,"copperBlockIdentical":True,"objectCounts":dict(counts),
            "sourceGroundFrame":linked[0]["id"],"nativeGroundFillCount":actual[0]["fillCount"],
            "measurement":"Full round-ended CS copper versus all dark bottom CopperFilled-Gerber copper, including round strokes.",
            "arcModel":"Monotonic directed annular sectors between the two Gerber endpoint radii; Ucamco 2024.05 pp.79-80",
            **measure(geometry,a,b,width)}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture_dir",type=Path)
    args=parser.parse_args()
    try:
        result=audit(args.capture_dir)
    except (KeyError,IndexError,TypeError,ValueError,OSError) as exc:
        result={"status":"unknown","reason":str(exc)}
    print(json.dumps(result,indent=2,ensure_ascii=False))
    raise SystemExit(result["status"]!="bounded")
