"""Read-only JLCEDA Pro 1.8 copper model for local route comparisons (mil).

Lines and oblongs use a swept centreline; circles use a point and a radius.
The same distance predicate is used for contacts and final clearance checks.
"""

import hashlib
import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from zipfile import ZipFile

from shapely import STRtree, affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.geometry.base import BaseGeometry
from trace_style import COPPER, read_board, records

EPS = 1e-7
ALL = 0  # through copper or a mechanical obstacle


def number(x, *, positive=False):
    if type(x) not in (float, int) or not math.isfinite(x) or (positive and x <= 0):
        raise ValueError(f"几何或规则数值无效 {x!r}")
    return x


@dataclass(frozen=True)
class Item:
    id: str
    kind: str
    net: str
    layer: int
    geom: BaseGeometry
    radius: float = 0
    locked: bool = False
    drill: float = 0

    def touches(self, other):
        return (self.layer == other.layer or ALL in (self.layer, other.layer)) and (
            self.geom.distance(other.geom) <= self.radius + other.radius + EPS
        )

    def at(self, point):
        return self.geom.distance(Point(point)) <= self.radius + EPS


@dataclass(frozen=True)
class Rules:
    track: float
    other: float
    edge: float
    source: str

    def gap(self, kind):
        # Unplated locating holes can appear as Slot Region in the editor.
        # Screen to the mechanical edge floor from the actual hole wall.
        if kind == "hole":
            return max(self.edge, self.other)
        return self.track if kind == "line" else self.other


@dataclass
class Board:
    member: str
    sha256: str
    items: list[Item]
    outline: Polygon | None
    rules: Rules | None
    pours: set[str]
    issues: list[str]
    origins: dict
    counts: dict

    def __post_init__(self):
        self.by_net = defaultdict(list)
        self.by_id = {}
        for item in self.items:
            if not item.id or item.id in self.by_id:
                raise ValueError(f"重复或缺失图元 ID {item.id}")
            self.by_id[item.id] = item
            self.by_net[item.net].append(item)
        self.tree = STRtree([i.geom for i in self.items])
        self.max_radius = max((i.radius for i in self.items), default=0)

    def nearby(self, geom, distance):
        hits = self.tree.query(geom, predicate="dwithin", distance=distance + self.max_radius + EPS)
        return [self.items[i] for i in sorted(hits)]

    def summary(self):
        return {
            "pcb": self.member,
            "sha256": self.sha256,
            "counts": self.counts,
            "rulesMil": vars(self.rules) if self.rules else None,
            "unmodeled": sorted(set(self.issues)),
            "pourNets": sorted(self.pours),
        }


def spacing(rows, clearance, edge):
    """Only recognize the bundled, active PCB 1.8 spacing table.

    These 1.8 files store coordinates and matrix values in mil even when the
    display unit is mm. Local/net-class rules are not resolved by this model.
    """
    for val in (clearance, edge):
        if val is not None:
            number(val, positive=True)
    active = [r for r in rows if r[0] == "RULE" and r[1] == "1" and r[3] == 1]
    if len(active) == 1 and active[0][2] in ("copperThickness1oz", "copperThickness2oz"):
        matrix = active[0][4][1]
        if [len(row) for row in matrix] == [1, 2, 3, 4, 5, 6, 7, 8, 8, 9]:
            column = [number(row[0], positive=True) for row in matrix]
            track = max(clearance or 0, column[0])
            return Rules(
                track,
                max(track, 6, *column[1:5]),
                max(edge or 0, *column),
                "PCB 1.8 " + active[0][2] + " + screening floors",
            )
    if clearance is not None and edge is not None:
        return Rules(clearance, clearance, edge, "explicit screening floors")
    return None


def polygon(values):
    if len(values) < 9 or values[2] != "L" or len(values) % 2 != 1:
        raise ValueError("需要由直线组成的闭合轮廓")
    coords = values[:2] + values[3:]
    if coords[:2] != coords[-2:] or any(isinstance(x, str) for x in coords):
        raise ValueError("轮廓不闭合或含曲线")
    points = list(map(number, coords))
    geom = Polygon(list(zip(points[::2], points[1::2])))
    if not geom.is_valid or geom.area <= EPS:
        raise ValueError("轮廓自交或退化")
    return geom


def transform(geom, x, y, degrees):
    return affinity.translate(affinity.rotate(geom, degrees, origin=(0, 0)), x, y)


def pad_shape(row):
    x, y, angle = map(number, row[6:9])
    spec = row[10]
    if len(row) > 11 and row[11]:
        raise ValueError("分层特殊焊盘")
    if spec[0] == "POLY" and angle == 0:
        # Native POLY points already use footprint-local absolute coordinates.
        return polygon(spec[1]), 0
    if spec[0] not in ("RECT", "OVAL", "ELLIPSE"):
        raise ValueError(f"未知焊盘形状 {spec[0]}")
    w, h = (number(v, positive=True) / 2 for v in spec[1:3])
    if spec[0] == "OVAL" or (spec[0] == "ELLIPSE" and w == h):
        radius = min(w, h)
        a, b = w - radius, h - radius
        geom = Point(0, 0) if w == h else LineString([(-a, -b), (a, b)])
        return transform(geom, x, y, angle), radius
    if spec[0] == "ELLIPSE" or (len(spec) > 3 and spec[3]):
        raise ValueError("非圆椭圆或圆角焊盘")
    return transform(box(-w, -h, w, h), x, y, angle), 0


def rows_of(source):
    return [json.loads(line) for line in source.splitlines() if line.strip()]


def read_layout(path, member=None, clearance=None, edge=None):
    path = Path(path)
    name, source = read_board(path, member)
    traces = list(records(source))  # same format/coordinate checks as trace_style
    rows = rows_of(source)
    layers = {r[1]: r[2] for r in rows if r[0] == "LAYER"}
    physical = {k for k, v in layers.items() if v in COPPER | {"MULTI"}}
    items, issues, origins = [], [], {}
    if sum(r[0] == "DOCTYPE" for r in rows) != 1:
        raise ValueError("PCB 文档边界不唯一")
    if (
        layers.get(1) != "TOP"
        or layers.get(2) != "BOTTOM"
        or any(r[0] == "LAYER" and r[2] in ("SIGNAL", "PLANE") and (len(r) <= 4 or r[4]) for r in rows)
    ):
        issues.append("requires-two-outer-layers")
    rules = spacing(rows, clearance, edge)
    if not rules:
        issues.append("missing-clearance-or-edge-rule")
    for r in traces:
        if r[0] != "LINE" or r[4] not in (1, 2):
            issues.append(f"unsupported-copper/{r[1]}")
            continue
        geom = LineString([r[5:7], r[7:9]])
        if geom.length <= EPS:
            issues.append(f"zero-length/{r[1]}")
            continue
        items.append(Item(r[1], "line", r[3], r[4], geom, number(r[9], positive=True) / 2, bool(r[2])))
    outlines = [r for r in rows if r[0] == "POLY" and layers.get(r[4]) == "OUTLINE"]
    outline = None
    if len(outlines) == 1:
        try:
            outline = polygon(outlines[0][6])
        except ValueError as e:
            issues.append(f"outline/{e}")
    if outline is None:
        issues.append("missing-or-complex-outline")
    for r in rows:
        if r[0] == "VIA":
            if not isinstance(r[3], str):
                raise ValueError("过孔缺少网名")
            x, y = map(number, r[5:7])
            hole, outer = (number(v, positive=True) for v in r[7:9])
            if hole >= outer or r[4] not in ("", None) or any(r[12:]):
                issues.append(f"unsupported-via/{r[1]}")
            items.append(Item(r[1], "via", r[3], ALL, Point(x, y), outer / 2, bool(r[2]), hole))
        elif r[0] in ("LINE", "ARC") and layers.get(r[4]) in ("OUTLINE", "MULTI"):
            issues.append(f"unsupported-line-layer/{r[1]}")

    named = {(r[3], r[7]): r[8] for r in rows if r[0] == "ATTR"}
    pins = [(r[1], r[2], r[4], r[3]) for r in rows if r[0] == "PAD_NET"]
    mapping = {(owner, pin, pid): net for owner, pin, pid, net in pins}
    if len(mapping) != len(pins):
        raise ValueError("PAD_NET 映射不唯一")
    # A single package pin can own several physical lands (e.g. the
    # PowerPAK SO-8 drain and its exposed pad). Keep every copper shape.
    pin_counts = Counter((owner, pin) for owner, pin, _, _ in pins)
    pin_nets = {}
    for owner, pin, _, net in pins:
        if pin_nets.setdefault((owner, pin), net) != net:
            issues.append(f"conflicting-pad-nets/{owner}.{pin}")
    seen = set()
    fixed = {
        "DOCTYPE",
        "HEAD",
        "CANVAS",
        "LAYER",
        "LAYER_PHYS",
        "ACTIVE_LAYER",
        "PREFERENCE",
        "NET",
        "PRIMITIVE",
        "ATTR",
        "PAD_NET",
        "COMPONENT",
        "RULE",
        "PANELIZE",
        "PANELIZE_STAMP",
        "PANELIZE_SIDE",
        "SILK_OPTS",
    }

    def load_objects(objects, comp=None):
        prefix = ""
        x = y = rotation = 0
        bottom = comp is not None and comp[3] == 2
        if comp:
            owner = comp[1]
            prefix = named.get((owner, "Designator"), owner) + "."
            x, y, rotation = map(number, comp[4:7])
            origins[prefix[:-1]] = (x, y, bool(comp[2]))

        def place(geom):
            # 1.8 footprint coordinates are local. Mirror local Y before the
            # board rotation, including off-centre POLY pads and tooling holes.
            if bottom:
                geom = affinity.scale(geom, yfact=-1, origin=(0, 0))
            return transform(geom, x, y, rotation)

        for row in objects:
            tag = row[0]
            if tag in fixed:
                continue
            if not comp and tag in ("VIA", "LINE", "ARC", "POUR", "POURED"):
                continue
            if tag not in ("PAD", "POLY", "FILL", "STRING", "LINE", "ARC"):
                issues.append(f"unsupported-object/{prefix}{tag}")
                continue
            layer = row[3] if tag == "STRING" else row[4]
            if tag != "PAD" and layer in layers and layer not in physical:
                if comp and layers[layer] == "OUTLINE":
                    issues.append(f"footprint-cutout/{prefix}{row[1]}")
                continue
            label = prefix + row[1]
            try:
                if tag == "PAD":
                    if layer not in (1, 2, 12) or layers.get(layer) not in ("TOP", "BOTTOM", "MULTI"):
                        raise ValueError("未知焊盘层")
                    net = row[3]
                    if comp:
                        label = prefix + row[5]
                        key = (owner, row[5], row[1])
                        if key not in mapping:
                            raise ValueError("无 PAD_NET")
                        if pin_counts[owner, row[5]] > 1:
                            label += "@" + row[1]
                        seen.add(key)
                        net = mapping[key]
                    if not isinstance(net, str):
                        raise ValueError("无焊盘网名")
                    geom, radius = pad_shape(row)
                    if bottom and layer != 12:
                        layer = 3 - layer
                    items.append(
                        Item(
                            label,
                            "pad",
                            net,
                            ALL if layer == 12 else layer,
                            place(geom),
                            radius,
                            bool(row[2]),
                        )
                    )
                elif tag == "FILL" and layer == 12 and len(row[7]) == 1 and row[7][0][0] == "CIRCLE":
                    _, u, v, radius = row[7][0]
                    centre = place(Point(number(u), number(v)))
                    items.append(Item(label, "hole", "", ALL, centre, number(radius, positive=True), True))
                else:
                    issues.append(f"unsupported-{tag}/{label}")
            except ValueError as exc:
                issues.append(f"{label}/{exc}")

    load_objects(rows)
    components = [r for r in rows if r[0] == "COMPONENT"]
    if components and path.suffix.lower() == ".epro":
        with ZipFile(path) as z:
            names = Counter(z.namelist())
            library = {}
            for comp in components:
                fp = named.get((comp[1], "Footprint"))
                key = f"FOOTPRINT/{fp}.efoo"
                if names[key] != 1:
                    issues.append(f"missing-or-duplicate-footprint/{comp[1]}")
                    continue
                if comp[3] not in (1, 2):
                    issues.append(f"unsupported-component-layer/{comp[1]}")
                    continue
                if key not in library:
                    library[key] = rows_of(z.read(key).decode("utf-8-sig"))
                doc = library[key]
                if not doc or doc[0][:3] != ["DOCTYPE", "FOOTPRINT", "1.8"]:
                    issues.append(f"footprint-version/{key}")
                    continue
                load_objects(doc, comp)
    elif components:
        issues.append("missing-footprint-library")
    if set(mapping) != seen:
        issues.append("unresolved-pad-map")
    pours = {r[3] for r in rows if r[0] == "POUR"}
    counts = Counter(i.kind for i in items)
    counts.update(
        components=len(components),
        pours=sum(r[0] == "POUR" for r in rows),
        arcs=sum(r[0] == "ARC" for r in traces),
    )
    return Board(
        name,
        hashlib.sha256(path.read_bytes()).hexdigest(),
        items,
        outline,
        rules,
        pours,
        issues,
        origins,
        dict(counts),
    )
