"""Register LCEDA Pro one-click Gerber copper and through drills against PCB 1.8."""

import re
import sys
import warnings
from pathlib import Path
from zipfile import ZipFile

from gerbonara import graphic_primitives as gp
from gerbonara.rs274x import GerberFile
from shapely import (
    LineString,
    Point,
    Polygon,
    STRtree,
    affinity,
    box,
    make_valid,
    union_all,
)
from trace_style import MM_PER_MIL

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "evaluation"))
from drill_excellon import read_drills

TOL_MIL = 0.025  # plotting, arc tessellation and numerical tolerance, not clearance
SCALE = 1 / MM_PER_MIL


def primitive(p):
    """Positive, single-polarity primitives, still in millimeters."""
    if not p.polarity_dark:
        raise ValueError("暂不支持 Gerber 负极性图元")
    if isinstance(p, gp.Circle):
        return Point(p.x, p.y).buffer(p.r, quad_segs=64)
    if isinstance(p, gp.Rectangle):
        rect = box(p.x - p.w / 2, p.y - p.h / 2, p.x + p.w / 2, p.y + p.h / 2)
        return affinity.rotate(rect, p.rotation, origin=(p.x, p.y), use_radians=True)
    if isinstance(p, gp.Line):
        line = LineString([(p.x1, p.y1), (p.x2, p.y2)])
        return line.buffer(p.width / 2, quad_segs=64)
    if isinstance(p, gp.Arc):
        points = gp.approximate_arc(
            p.cx, p.cy, p.x1, p.y1, p.x2, p.y2, p.clockwise, max_error=0.0001
        )
        return LineString(list(points)).buffer(p.width / 2, quad_segs=64)
    if isinstance(p, gp.ArcPoly):
        area = Polygon(p.approximate_arcs(0.0001).outline)
        # Region cut-ins can touch the outer contour twice along one edge.
        return area if area.is_valid else make_valid(area).buffer(0)
    raise ValueError(f"不支持的 Gerber 图元 {type(p).__name__}")


def member(z, suffix):
    names = [name for name in z.namelist() if name.endswith(suffix)]
    if len(names) != 1:
        raise ValueError(f"需要唯一的 {suffix} 文件")
    return names[0]


def check_drills(z, vias):
    tree = STRtree([via.geom for via in vias])
    for suffix, role in (
        ("PTH_Through.DRL", "primary"),
        ("PTH_Through_Via.DRL", "via-only"),
    ):
        # 'NPTH_Through' also ends with 'PTH_Through'.
        name = member(z, "Drill_" + suffix)
        data = read_drills(z.read(name), name)
        if (data["dialect"], data["role"], data["plating"]) != (
            "LCEDA-metric",
            role,
            "PTH",
        ):
            raise ValueError(f"钻孔角色不符 {name}")
        seen = set()
        for row in data["rows"]:
            xy = Point(*(c * SCALE for c in row["pointMm"]))
            hits = tree.query(xy, predicate="dwithin", distance=TOL_MIL)
            if len(hits) == 0 and role == "primary":
                continue  # other component holes are checked separately
            if len(hits) != 1 or hits[0] in seen or "endMm" in row:
                raise ValueError(f"过孔坐标、数量或孔形不符 {row['id']}")
            via = vias[hits[0]]
            if abs(via.drill - row["diameterMm"] * SCALE) > TOL_MIL:
                raise ValueError(f"过孔孔径不符 {via.id}")
            seen.add(hits[0])
        if len(seen) != len(vias):
            raise ValueError(f"过孔钻孔缺失 {name}")


def sections(data, layer):
    """Keep the plotted fill separate, so traces cannot prove their own coverage."""
    text = data.decode("ascii").replace("\r\n", "\n")
    expected = (
        f"G04 Layer: {layer}Layer*",
        "G04 Scale: 100 percent, Rotated: No, Reflected: No*",
        "%FSLAX45Y45*%",
        "%MOMM*%",
        "G75*",
        "M02*",
    )
    lines = text.splitlines()
    if any(lines.count(key) != 1 for key in expected) or not text.strip().endswith(
        "M02*"
    ):
        raise ValueError(f"{layer} 层名、单位、坐标格式、变换或终止符不符")
    header, body = text.split("\nG75*\n", 1)
    for line in header.splitlines():
        if line and not (
            line.startswith(("G04 ", "%AM", "%ADD")) or line in expected[2:4]
        ):
            raise ValueError(f"未知 Gerber 头 {line}")
    pattern = re.compile(
        r"\s*G04 (Copper|Pad|Track|Via) Start\*\n(.*?)\nG04 \1 End\*", re.DOTALL
    )
    result = {}
    while body.strip() != "M02*":
        match = pattern.match(body)
        if not match or match[1] in result:
            raise ValueError(f"{layer} Gerber 缺少分组、分组重复或含未知图元")
        section, source = match.groups()
        if "%" in source or "M02" in source:
            raise ValueError(f"不支持的 Gerber 组内指令 {section}")
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            gerber = GerberFile.from_string(header + "\nG75*\n" + source + "\nM02*")
            shapes = [
                primitive(p) for obj in gerber.objects for p in obj.to_primitives()
            ]
        geom = union_all(shapes, grid_size=1e-6)
        result[section] = affinity.scale(geom, SCALE, SCALE, origin=(0, 0))
        body = body[match.end() :]
    return result


def registered_layers(path, board, fills, shapes):
    """Require bidirectional agreement for each kind, including missing/extra copper."""
    layers = {}
    with ZipFile(path) as z:
        vias = [item for item in board.items if item.kind == "via"]
        if vias:
            check_drills(z, vias)
        for layer, side, suffix in ((1, "Top", ".GTL"), (2, "Bottom", ".GBL")):
            groups = sections(z.read(member(z, suffix)), side)
            expected = {"Copper": [p for (_, lay), p in fills.items() if layer == lay]}
            for section, kind in (("Pad", "pad"), ("Track", "line"), ("Via", "via")):
                expected[section] = [
                    shapes[i.id]
                    for i in board.items
                    if i.kind == kind and i.layer in (0, layer)
                ]
            for group, parts in expected.items():
                design = union_all(parts)
                actual = groups.get(group, Polygon())
                if design.is_empty and actual.is_empty:
                    continue
                if not (
                    design.buffer(TOL_MIL).covers(actual)
                    and actual.buffer(TOL_MIL).covers(design)
                ):
                    raise ValueError(
                        f"第 {layer} 层 {group} 与 PCB 不符，检查导出版本、重铺和坐标"
                    )
            layers[layer] = union_all(list(groups.values()))
    return layers
