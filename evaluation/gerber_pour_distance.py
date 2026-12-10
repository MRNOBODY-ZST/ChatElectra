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

from gerber_pour import parse_bottom_pour, check, MAX_BYTES, Unsupported
from pour_contours import segment_distance2, point_distance2, winding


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


def sector_box(c, u, v, radii2):
    # Each sector lies inside one quadrant. For all its directions the two Cartesian
    # components are monotone, so extrema occur at its two rays and annulus radii.
    axis_limits = []
    for axis in (0,1):
        values = []
        for ray in (u,v):
            denominator = ray[0]**2+ray[1]**2
            for radius2 in radii2:
                floor, ceil = sqrt_bounds((radius2*ray[axis]**2,denominator))
                values.extend((floor,ceil) if ray[axis]>=0 else (-ceil,-floor))
        axis_limits.append((c[axis]+min(values),c[axis]+max(values)))
    return axis_limits[0][0],axis_limits[1][0],axis_limits[0][1],axis_limits[1][1]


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


def measure(geometry, a, b, diameter, tolerance_nm=20):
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
            arcs.append((obj,combined))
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
    for obj,combined in arcs:
        work = [(u,v,0) for u,v in arc_quadrants(obj)]
        while work:
            u,v,depth = work.pop()
            count += 1
            check(count <= 150_000,"arc-sector-budget-exhausted")
            box = sector_box(obj["centerNm"],u,v,obj["radiusSquaredRangeNm2"])
            lo,_ = capsule_gap(box_distance(a,b,box),combined)
            if lo >= upper-2*tolerance_nm or depth >= 22:
                lower = lo if lower is None else min(lower,lo)
                continue
            # Equal-L1 interpolation of direction rays bisects a quadrant's angular parameter.
            nu,nv = abs(u[0])+abs(u[1]), abs(v[0])+abs(v[1])
            mid = primitive((u[0]*nv+v[0]*nu,u[1]*nv+v[1]*nu))
            check(mid not in (u,v),"unsplittable-arc-sector")
            work.extend([(u,mid,depth+1),(mid,v,depth+1)])
    check(lower is not None and 0<=lower<=upper,"inconsistent-distance-interval")
    return {"lowerNm":lower/2,"upperNm":upper/2,"lowerMil":lower/50_800,"upperMil":upper/50_800,
            "upperWitness":upper_witness,"arcBoxesChecked":count,"requestedArcToleranceNm":tolerance_nm}


def copper_block(lines):
    check(lines.count("G04 Copper Start*")==lines.count("G04 Copper End*")==1,"missing-unique-copper-block")
    return lines[lines.index("G04 Copper Start*")+1:lines.index("G04 Copper End*")]


def track_registration(full, a, b, width):
    """Match native CS endpoints and aperture to the full export's actual Track section."""
    check(full.count("G04 Track Start*")==full.count("G04 Track End*")==1,"missing-unique-track-block")
    for header in ("G04 Layer: BottomLayer*", "G04 Scale: 100 percent, Rotated: No, Reflected: No*",
                   "%MOMM*%", "%FSLAX45Y45*%"):
        check(full.count(header)==1, "ambiguous-full-gerber-geometry-frame")
    # Other pad/via aperture definitions may differ. Refuse any image/coordinate
    # transforms, negative polarity, step-repeat, or block apertures in this witness.
    check(all(not l.startswith("%") or l.startswith(("%ADD","%AM")) or l in ("%MOMM*%","%FSLAX45Y45*%","%LPD*%")
              for l in full), "unknown-full-gerber-graphics-state")
    check(not any(l.startswith("G04 #@!") for l in full),"unmodeled-full-gerber-attributes")
    prefix=full[:full.index("G04 Copper Start*")]
    check(all(not l.strip() or l.startswith(("G04 ","%ADD","%AM")) or
              l in ("%MOMM*%","%FSLAX45Y45*%","G75*","%LPD*%") for l in prefix),
          "unknown-full-gerber-initial-state")
    apertures = {m[1]: Fraction(m[2])*1_000_000 for l in full
                 if (m:=re.fullmatch(r"%ADD(\d+)C,([\d.]+)\*%",l))}
    pos = tool = None
    hits=[]
    start=full.index("G04 Track Start*")+1
    for i,l in enumerate(full[start:full.index("G04 Track End*")],start+1):
        if m:=re.fullmatch(r"G54D(\d+)\*",l):
            tool=m[1]
        elif m:=re.fullmatch(r"G01X(-?\d+)Y(-?\d+)D(01|02)\*",l):
            end=(int(m[1])*10,int(m[2])*10)
            if m[3]=="01" and apertures.get(tool)==width and {pos,end}=={a,b}:
                hits.append(i)
            pos=end
        elif l.strip():
            raise Unsupported("unmodeled-track-registration-command")
    check(len(hits)==1,"cannot-uniquely-register-native-capsule-in-full-gerber")
    return hits[0]


def audit(directory):
    native_bytes=(directory/"native.json").read_bytes()
    native=json.loads(native_bytes)
    contents={}
    for name in ("bottom-full.gbl","bottom-copperfilled.gbl"):
        receipt=native["gerber"][name]
        raw=(directory/name).read_bytes()
        options=receipt["options"]
        check(len(raw)<=MAX_BYTES and len(raw)==receipt["bytes"] and sha256(raw).hexdigest()==receipt["sha256"],
              "gerber-capture-hash-or-length-mismatch")
        check(options["layers"]==[{"layerId":2,"isMirror":False}] and options["unit"]=="mm"
              and options["digitalFormat"]=={"integerNumber":4,"decimalNumber":5} and
              options["objects"]==(None if name=="bottom-full.gbl" else ["CopperFilled"]), "export-options-mismatch")
        contents[name]=raw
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
    raw=contents["bottom-copperfilled.gbl"]
    geometry=parse_bottom_pour(raw)
    check(geometry["status"]=="parsed","pour-parse: "+str(geometry.get("reason")))
    full=contents["bottom-full.gbl"].decode("ascii").splitlines()
    filtered=raw.decode("ascii").splitlines()
    block=copper_block(filtered)
    check(copper_block(full)==block,"full-vs-filtered-copper-block-differs")
    tools={m[1] for line in block if (m:=re.fullmatch(r"(?:G54)?D(\d+)\*",line))}
    check(all([s for s in full if re.match(r"%ADD"+tool+r"\D",s)] ==
              [s for s in filtered if re.match(r"%ADD"+tool+r"\D",s)] for tool in tools)
          and all(line in full for line in ("%MOMM*%","%FSLAX45Y45*%","G75*")),
          "full-vs-filtered-aperture-or-coordinate-format-differs")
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
