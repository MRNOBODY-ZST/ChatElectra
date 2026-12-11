"""Decode a verified LCEDA 4.1.128 outer-layer CopperFilled-only Gerber into ordered metric primitives.

No polygons are rasterized and no net is inferred. Clear operations subtract from earlier dark
operations. Gerber contours within one G36 are individually filled and unioned (Ucamco 2024.05
section 4.10); nested independent contours do not define holes by orientation. This narrow
decoder supports simple orthogonal cut-ins and refuses unsupported curves in regions.
"""
import argparse
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import json
from math import isqrt
from pathlib import Path
import re

from pour_contours import Budget, MAX_EDGES, orient, intersects, validate_boundaries, winding


MAX_BYTES = 8 * 1024 * 1024
MAX_COMMANDS = 120_000
MAX_OBJECTS = 40_000
MOTION = re.compile(r"(?:G(01|02|03))?(?:X([+-]?\d{1,9}))?(?:Y([+-]?\d{1,9}))?"
                    r"(?:I([+-]?\d{1,9}))?(?:J([+-]?\d{1,9}))?D(01|02|03)\*")
ADD = re.compile(r"%ADD([1-9]\d{1,3})C,(\d{1,4}(?:\.\d{1,6})?)\*%")
SELECT = re.compile(r"(?:G54)?D([1-9]\d{1,3})\*")
NET = re.compile(r"[a-zA-Z0-9_+./:\-]{1,128}")
LAYER_NAMES = {1: "TopLayer", 2: "BottomLayer"}


class Unsupported(ValueError):
    pass


def check(condition, reason):
    if not condition:
        raise Unsupported(reason)


def check_ring(points, budget):
    check(len(points) >= 4 and points[0] == points[-1], "region-not-closed")
    vertices = points[:-1]
    check(len(set(vertices)) == len(vertices), "cut-in-or-repeated-region-vertex")
    edges = list(zip(vertices, points[1:]))
    check(sum(a[0]*b[1] - b[0]*a[1] for a, b in edges) != 0, "zero-area-region")
    for i, b in enumerate(vertices):
        a, c = vertices[i-1], points[i+1]
        if orient(a, b, c) == 0:
            check((b[0]-a[0])*(c[0]-b[0]) + (b[1]-a[1])*(c[1]-b[1]) > 0, "backtracking-region")
    validate_boundaries([{"edges": edges}], budget)


def region_boundaries(points, budget):
    """Recognize simple straight outer rings or an outer ring joined to holes by valid cut-ins."""
    check(len(points) >= 4 and points[0] == points[-1], "region-not-closed")
    if len(set(points[:-1])) == len(points)-1:
        check_ring(points, budget)
        return points, []
    edges = Counter(zip(points, points[1:]))
    cuts = []
    for a, b in list(edges):
        if (a, b) not in edges or (b, a) not in edges:
            continue
        check(edges[a,b] == edges[b,a] == 1 and (a[0] == b[0] or a[1] == b[1]), "unsupported-cut-in")
        cuts.append((a,b))
        del edges[a,b], edges[b,a]
    check(cuts and len({a[0]==b[0] for a,b in cuts}) == 1, "inconsistent-cut-ins")
    successor = dict(edges.keys())
    check(all(count == 1 for count in edges.values()) and len(successor) == len(edges)
          and set(successor) == set(successor.values()), "cut-in-boundaries-not-simple")
    rings = []
    membership = {}
    while successor:
        a = next(iter(successor))
        ring = [a]
        while a in successor:
            membership[a] = len(rings)
            a = successor.pop(a)
            ring.append(a)
        check_ring(ring, budget)
        xs, ys = zip(*ring)
        rings.append({"points":ring, "edges":list(zip(ring,ring[1:])), "bounds":(min(xs),min(ys),max(xs),max(ys))})
    check(len(cuts) == len(rings)-1, "cut-ins-do-not-span-rings")
    validate_boundaries(rings, budget)
    # Each bridge may touch the true boundary only at its own two vertices.
    for i, (a,b) in enumerate(cuts):
        check(membership.get(a) != membership.get(b) and a in membership and b in membership,
              "cut-in-does-not-join-distinct-rings")
        budget.charge(len(edges) + i)
        for c,d in edges:
            if not intersects(a,b,c,d):
                continue
            check(len({a,b} & {c,d}) == 1, "cut-in-crosses-boundary")
            if orient(a,b,c) == orient(a,b,d) == 0:
                axis = int(a[0] == b[0])
                check(max(min(a[axis],b[axis]),min(c[axis],d[axis])) ==
                      min(max(a[axis],b[axis]),max(c[axis],d[axis])), "overlapping-cut-in")
        check(not any(intersects(a,b,c,d) for c,d in cuts[:i]), "intersecting-cut-ins")
    outer = []
    holes = []
    for i, ring in enumerate(rings):
        budget.charge(len(edges))
        inside = [other for j,other in enumerate(rings) if j!=i and winding(ring["points"][0],other)]
        check(len(inside) <= 1, "nested-cut-in-not-modeled")
        if inside:
            def signed_area(r):
                return sum(a[0]*b[1]-a[1]*b[0] for a,b in r["edges"])
            check(signed_area(ring)*signed_area(inside[0]) < 0, "cut-in-winding-mismatch")
            holes.append(ring["points"])
        else:
            outer.append(ring["points"])
    check(len(outer)==1, "cut-ins-need-one-outer-ring")
    return outer[0], holes


class Layer:
    def __init__(self, layer_id):
        check(type(layer_id) is int and layer_id in LAYER_NAMES, "unsupported-outer-layer")
        self.layer_id = layer_id
        self.required_headers = {"Layer": LAYER_NAMES[layer_id], "Object Configs": "CopperFilled",
                                 "Scale": "100 percent, Rotated: No, Reflected: No"}
        self.headers = {}
        self.apertures = {}
        self.tool = self.pos = self.mode = self.region = self.net = None
        self.polarity = "dark"
        self.multi = self.fs = self.mm = self.ended = False
        self.drawing = False
        self.line = self.edges = 0
        self.objects = []
        self.budget = Budget()

    def header(self, name, value):
        check(not self.drawing and name not in self.headers, "duplicate-or-late-header")
        check(name not in self.required_headers or value == self.required_headers[name], "pour-only-export-not-established")
        self.headers[name] = value

    def finish_header(self):
        check(self.required_headers.keys() <= self.headers.keys(), "pour-only-export-not-established")
        selected = self.headers.get("Layer Configs")
        if selected is not None:
            check(re.fullmatch(r"\d+(?:,\d+)*", selected) and str(self.layer_id) in selected.split(","), "conflicting-selected-layers")
        check(self.fs and self.mm, "missing-coordinate-format-or-unit")
        self.drawing = True

    def emit(self, shape, **values):
        check(len(self.objects) < MAX_OBJECTS, "object-budget-exhausted")
        self.objects.append({"shape": shape, "polarity": self.polarity, "net": self.net, "sourceLine": self.line, **values})

    def end_contour(self):
        if self.region:
            outer, holes = region_boundaries(self.region, self.budget)
            self.emit("region", boundaryNm=outer, holesNm=holes)
            self.region = []

    def attribute(self, command):
        check(self.region is None, "attribute-inside-region")
        if command == "TF.FilePolarity,Positive":
            self.header("FilePolarity", "Positive")
        elif re.fullmatch(r"TF\.FileFunction,Copper," + ("L1,Top" if self.layer_id == 1 else "L2,Bot")
                          + r"(?:,(?:Signal|Plane|Mixed))?", command):
            self.header("FileFunction", command.removeprefix("TF.FileFunction,"))
        elif command.startswith("TO.N,") and NET.fullmatch(command[5:]):
            self.net = command[5:]
        elif command in ("TD", "TD.N"):
            self.net = None
        else:
            raise Unsupported("unsupported-attribute")

    def motion(self, match):
        self.finish_header()
        mode, x, y, i, j, operation = match.groups()
        if mode:
            self.mode = mode
        check(x is not None or y is not None or i is not None or j is not None, "missing-position")
        check(self.pos is not None or (x is not None and y is not None), "undefined-modal-position")
        # Absolute FS 4:5 coordinates are 0.00001 mm per unit, exactly 10 nm.
        end = (int(x)*10 if x is not None else self.pos[0], int(y)*10 if y is not None else self.pos[1])
        start, self.pos = self.pos, end
        if operation == "02":
            check(i is None and j is None, "offset-on-move")
            if self.region is not None:
                self.end_contour()
                self.region = [end]
            return
        check(self.region is not None or self.tool is not None, "missing-circular-aperture")
        if operation == "03":
            check(self.region is None and i is None and j is None, "invalid-flash")
            self.emit("circle-flash", centerNm=end, diameterNm=self.apertures[self.tool])
            return
        self.edges += 1
        check(self.edges <= MAX_EDGES, "path-budget-exhausted")
        check(start is not None and self.mode is not None, "undefined-draw-start-or-mode")
        if self.mode == "01":
            check(i is None and j is None, "offset-on-linear-draw")
            if self.region is not None:
                check(self.region and self.region[-1] == start, "invalid-region-segment")
                if start != end:
                    self.region.append(end)
            else:
                self.emit("round-line", startNm=start, endNm=end, diameterNm=self.apertures[self.tool])
            return
        check(self.region is None, "region-arc-not-modeled")
        check(self.multi and (i is not None or j is not None), "arc-needs-g75-center-offset")
        center = (start[0] + int(i or 0)*10, start[1] + int(j or 0)*10)
        def radius2(point):
            return (point[0]-center[0])**2 + (point[1]-center[1])**2
        low, high = sorted((radius2(start), radius2(end)))
        # Ucamco 2024.05 pp.79–80: monotone arc between its two endpoint radii.
        # Limit that radial uncertainty to two FS coordinate-grid units here.
        check(low > 0 and high-low <= 40*isqrt(low)+400, "arc-radius-uncertainty-exceeds-two-grid-units")
        self.emit("round-arc", startNm=start, endNm=end, centerNm=center, diameterNm=self.apertures[self.tool],
                  radiusSquaredRangeNm2=[low,high], clockwise=self.mode == "02", fullCircle=start == end)

    def accept(self, cmd):
        check(not self.ended, "command-after-end")
        if cmd.startswith("G04 ") and cmd.endswith("*") and "*" not in cmd[:-1]:
            comment = cmd[4:-1]
            if comment.startswith("#@!"):
                self.attribute(comment[3:].strip())
            else:
                name, sep, value = comment.partition(": ")
                if sep and name in ("Layer", "Object Configs", "Scale", "Layer Configs"):
                    self.header(name, value)
            return
        if cmd == "%FSLAX45Y45*%":
            check(not self.fs and not self.drawing, "repeated-or-late-format")
            self.fs = True
        elif cmd == "%MOMM*%":
            check(not self.mm and not self.drawing, "repeated-or-late-unit")
            self.mm = True
        elif match := ADD.fullmatch(cmd):
            code, diameter = match.groups()
            check(self.region is None and self.mm and code not in self.apertures, "invalid-aperture-definition")
            nm = int(Decimal(diameter) * 1_000_000)
            check(nm > 0, "zero-diameter-aperture")
            self.apertures[code] = nm
        elif match := SELECT.fullmatch(cmd):
            check(self.region is None and match[1] in self.apertures, "unknown-or-in-region-aperture")
            self.tool = match[1]
        elif cmd in ("%LPD*%", "%LPC*%"):
            check(self.region is None, "polarity-inside-region")
            self.polarity = "dark" if cmd == "%LPD*%" else "clear"
        elif cmd.startswith(("%TF.", "%TO.", "%TD")) and cmd.endswith("*%"):
            self.attribute(cmd[1:-2])
        elif cmd == "G75*":
            self.multi = True
        elif cmd in ("G01*", "G02*", "G03*"):
            self.mode = cmd[1:3]
        elif cmd == "G36*":
            self.finish_header()
            check(self.region is None, "nested-region")
            self.region = []
        elif cmd == "G37*":
            check(self.region, "empty-or-missing-region")
            self.end_contour()
            self.region = None
        elif match := MOTION.fullmatch(cmd):
            self.motion(match)
        elif cmd == "M02*":
            self.finish_header()
            check(self.region is None, "unclosed-region")
            self.ended = True
        else:
            raise Unsupported("unsupported-command")


def parse_outer_pour(raw, layer_id):
    """Decode the selected physical side; unknown or over-budget input returns no partial geometry."""
    layer = Layer(layer_id)
    try:
        check(isinstance(raw, bytes) and 0 < len(raw) <= MAX_BYTES, "invalid-input-or-size-budget")
        for layer.line, data in enumerate(raw.decode("ascii").splitlines(), 1):
            check(layer.line <= MAX_COMMANDS and len(data) < 4096, "command-budget-exhausted")
            if data.strip():
                layer.accept(data.strip())
        check(layer.ended, "missing-M02")
        check(layer.objects, "no-observed-pour-geometry")
    except (ValueError, UnicodeError) as err:
        return {"status": "unknown", "reason": str(err), "line": layer.line}
    return {"status": "parsed", "sha256": sha256(raw).hexdigest(), "layer": LAYER_NAMES[layer_id], "objectFilter": "CopperFilled",
            "sourceUnit": "mm", "sourceFormat": "absolute leading-zero-suppressed 4:5", "coordinateUnit": "nm",
            "coordinateGridNm": 10, "mirrored": False, "filePolarityAttribute": layer.headers.get("FilePolarity"),
            "coordinateRegistration": "Gerber file frame; board-to-file registration requires independent native features",
            "composition": "Start empty. In sequence, dark adds each object; clear subtracts it. Each region boundary is independently filled.",
            "objects": layer.objects}


def parse_bottom_pour(raw):
    return parse_outer_pour(raw, 2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gbl", type=Path)
    args = parser.parse_args()
    with args.gbl.open("rb") as source:
        result = parse_bottom_pour(source.read(MAX_BYTES + 1))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(int(result["status"] == "unknown"))
