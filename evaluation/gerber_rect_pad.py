"""Register a rectangular SMD pad with one flash and bound clearance to a fixed straight gap."""
from fractions import Fraction
from math import floor, isqrt
import re

from gerber_pour_distance import FULL_APERTURE, SELECT, box_distance, object_net_command


AXES = {0: (1, 0), 45: (1, 1), 90: (0, 1), 135: (-1, 1)}
# This rational is strictly above sqrt(2), by less than 1e-12.
ROOT_TWO_UPPER = Fraction(1_414_213_562_374, 10**12)
NM_PER_MIL = 25_400
RECT_MACRO = "%AMRect*21,1,$1,$2,0,0,$3*%"


def rectangular_flashes(lines):
    """The caller has validated the positive, untransformed full copper image with preview_gap."""
    if (lines.count(RECT_MACRO) != 1 or sum(s.startswith("%AMRect*") for s in lines) != 1
            or lines.count("G04 Pad Start*") != 1 or lines.count("G04 Pad End*") != 1):
        return []
    start, end = lines.index("G04 Pad Start*"), lines.index("G04 Pad End*")
    if end <= start:
        return []
    apertures = {}
    for line in lines[:start]:
        match = FULL_APERTURE.fullmatch(line)
        if match and match[2] == "Rect" and re.fullmatch(r"\d+(?:\.\d+)?X\d+(?:\.\d+)?X-?\d+(?:\.\d+)?", match[3] or ""):
            w, h, angle = map(Fraction, match[3].split("X"))
            if angle % 180 in AXES and min(w,h)>0:
                apertures[match[1]] = (w*1_000_000,h*1_000_000,int(angle % 180))
    flashes = []
    tool = None
    net = None
    for i, line in enumerate(lines[:end]):
        attr = object_net_command(line)
        if attr is not None:
            if attr.startswith("TO.N,"):
                net = attr[5:]
            elif attr in ("TD", "TD.N"):
                net = None
        elif i <= start or not line.strip():
            continue
        elif sel := SELECT.fullmatch(line):
            tool = sel[1]
        elif hit := re.fullmatch(r"G01X(-?\d+)Y(-?\d+)D03\*",line):
            # Include flashes of other shapes so coincident pads remain ambiguous.
            flashes.append((i+1,(int(hit[1])*10,int(hit[2])*10),apertures.get(tool),net))
        else:
            return []
    return flashes


def nanometres(mil):
    return Fraction(str(mil)) * NM_PER_MIL


def pad_clearance(item, flashes, gap, clearance_mil):
    pad = item["detail"]
    shape = pad.get("shape")
    if (item.get("layer")!=2 or item.get("type") not in ("Pad","ComponentPad") or not item.get("net")
            or item["net"]==gap["net"] or pad.get("kind")!="pad" or pad.get("hole") is not None
            or not isinstance(shape,list) or len(shape)!=4 or shape[0]!="RECT" or shape[3]!=0):
        return None
    left,right,bottom,top=(nanometres(item["bbox"][k]) for k in ("left","right","bottom","top"))
    cx,cy=(left+right)/2,(bottom+top)/2
    hits=[r for r in flashes if abs(r[1][0]-cx)<=10 and abs(r[1][1]-cy)<=10]
    if len(hits)!=1 or hits[0][2] is None:
        return None
    line,(x,y),(w,h,angle),net=hits[0]
    if (net not in (None,item["net"]) or Fraction(str(pad["rotation"]))%180!=angle
            or max(abs(nanometres(pad["center"]["x"])-x),abs(nanometres(pad["center"]["y"])-y),
                   abs(nanometres(shape[1])-w),abs(nanometres(shape[2])-h))>1275):
        return None
    ux,uy = AXES[angle]
    k2=ux*ux+uy*uy
    k=ROOT_TWO_UPPER if k2==2 else Fraction(1)
    # Check all four native copper-envelope edges against this flash in the registered frame.
    dx,dy=(abs(ux)*w+abs(uy)*h)/(2*k),(abs(uy)*w+abs(ux)*h)/(2*k)
    if max(abs(a-b) for a,b in zip((left,right,bottom,top),(x-dx,x+dx,y-dy,y+dy)))>20:
        return None
    def local(point):
        a, b = nanometres(point[0]) - x, nanometres(point[1]) - y
        return a * ux + b * uy, -a * uy + b * ux
    # Integer-axis rotation scales Euclidean lengths by sqrt(k2). The enlarged rectangle gives
    # a lower bound even at 45 degrees; all comparisons and squared distances are rational.
    half_w, half_h = w * k / 2, h * k / 2
    distance = box_distance(local(gap["start"]), local(gap["end"]), (-half_w, -half_h, half_w, half_h))
    squared_nm = Fraction(*distance) / k2
    # Reserve the full 0.1 mil SDK readback digit in addition to the observed plot registration.
    centreline_lower = isqrt(squared_nm.numerator // squared_nm.denominator)
    lower = max(0, floor(centreline_lower - nanometres(gap["widthMil"]) / 2 - 2540))
    if lower <= nanometres(clearance_mil):
        return None
    return {"id":item["id"],"net":item["net"],"flashLine":line,"angleDeg":angle,"flashCenterNm":[x,y],
            "nativeRegistrationAllowanceNm":2540,"clearanceLowerNm":lower}
