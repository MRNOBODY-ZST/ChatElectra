"""Read through-drills from legacy KiCad PCB declarations in absolute board coordinates (mm)."""
from collections import Counter
from math import cos, isfinite, radians, sin

from kicad_outline_fidelity import board_tree


def children(node, name):
    return [item for item in node[1:] if isinstance(item, list) and item[:1] == [name]]


def field(node, name):
    matches = children(node, name)
    if len(matches) != 1:
        raise ValueError(f"expected exactly one {name} field; found {len(matches)}")
    return matches[0][1:]


def number(value):
    result = float(value)
    if not isfinite(result):
        raise ValueError("non-finite dimension or coordinate")
    return result


def location(node):
    coords = field(node, "at")
    if len(coords) not in (2, 3):
        raise ValueError("invalid at field")
    return number(coords[0]), number(coords[1]), number(coords[2]) if len(coords) == 3 else 0.0


def rotated(x, y, angle):
    # KiCad XY increases downward, positive component angles turn counterclockwise.
    theta = radians(angle % 360)
    return x*cos(theta)+y*sin(theta), -x*sin(theta)+y*cos(theta)


def point(x, y):
    # Legacy KiCad board dimensions are representable on the nanometre grid.
    return [round(x, 6) or 0, round(y, 6) or 0]


def pad_row(ref, i, pad, footprint, side):
    if len(pad) < 4 or not isinstance(pad[1], str):
        raise ValueError("invalid pad identity")
    number_, role = pad[1:3]
    if role in ("smd", "connect"):
        if children(pad, "drill"):
            raise ValueError("unexpected drill on a surface/contact pad")
        return None
    if role not in ("thru_hole", "np_thru_hole"):
        raise ValueError("unmodeled pad type "+str(role))
    if "*.Cu" not in field(pad, "layers"):
        raise ValueError("through pad lacks all-copper layer declaration")
    dx, dy, angle = location(pad)
    fx, fy, rotation = footprint
    # A serialized back-side footprint already contains its flipped local pad
    # geometry. Its 'at' still rotates and translates those coordinates once.
    dx, dy = rotated(dx, dy, rotation)
    x, y = fx+dx, fy+dy
    drill = field(pad, "drill")
    offsets = [value for value in drill if isinstance(value, list)]
    if offsets:
        if (len(offsets) != 1 or offsets[0][:1] != ["offset"] or len(offsets[0]) != 3
                or any(number(n) != 0 for n in offsets[0][1:])):
            raise ValueError("unmodeled drill offset or nested drill property")
        drill = [value for value in drill if not isinstance(value, list)]
    if len(drill) == 1:
        width = height = number(drill[0])
    elif len(drill) == 3 and drill[0] == "oval":
        width, height = number(drill[1]), number(drill[2])
    else:
        raise ValueError("unsupported round or oval drill declaration")
    if min(width, height) <= 0:
        raise ValueError("non-positive drill diameter")
    row = {"id": f"{ref}:pad[{i}]({number_})", "ref": ref, "pad": number_, "boardSide": side,
           "plating": "PTH" if role == "thru_hole" else "NPTH", "diameterMm": min(width, height),
           "pointMm": point(x, y), "source": "pad", "padAngleDeg": angle}
    if width != height:
        # 'at' on a legacy pad stores its absolute orientation. Adding the
        # enclosing module angle again would rotate this slot twice.
        vx, vy = rotated(max(width-height, 0)/2, max(height-width, 0)/2, angle)
        row["pointMm"], row["endMm"] = sorted((point(x-vx, y-vy), point(x+vx, y+vy)))
        if row["pointMm"] == row["endMm"]:
            raise ValueError("slot shorter than the source coordinate resolution")
    return row


def via_row(i, via):
    if any(not isinstance(item, list) and item not in ("locked", "through") for item in via[1:]):
        raise ValueError("blind, buried, micro, or unrecognized via type")
    if field(via, "layers") not in (["F.Cu", "B.Cu"], ["B.Cu", "F.Cu"]):
        raise ValueError("via does not span the two outer copper layers")
    known = {"at", "size", "drill", "layers", "net", "tstamp", "status"}
    if any(isinstance(item, list) and (not item or item[0] not in known) for item in via[1:]):
        raise ValueError("unmodeled via property")
    xy, drill = field(via, "at"), field(via, "drill")
    if len(xy) != 2 or len(drill) != 1 or number(drill[0]) <= 0:
        raise ValueError("via needs explicit positive round diameter and placement")
    return {"id": f"via[{i}]", "source": "via", "plating": "PTH",
            "pointMm": point(*map(number, xy)), "diameterMm": number(drill[0])}


def extract_holes(raw):
    """An unsupported or incomplete board returns zero accepted rows and a list of reasons."""
    result = {"status": "unsupported", "rows": [], "counts": {}, "unmodeled": [], "auxOriginMm": None}
    try:
        pcb = board_tree(raw)
        if field(pcb, "version") not in (["4"], ["20171130"]):
            raise ValueError("unmodeled KiCad PCB version")
        setup = children(pcb, "setup")
        if len(setup) > 1:
            raise ValueError("ambiguous board setup")
        if setup and children(setup[0], "aux_axis_origin"):
            origin = field(setup[0], "aux_axis_origin")
            if len(origin) != 2:
                raise ValueError("invalid auxiliary origin")
            result["auxOriginMm"] = point(*map(number, origin))
        modules, vias = children(pcb, "module"), children(pcb, "via")
        # Account for any hole-like record outside the supported hierarchy rather
        # than silently returning an empty scan for another dialect.
        def record_counts(node):
            counts = Counter()
            for item in node[1:]:
                if isinstance(item, list):
                    counts[item[0]] += 1
                    counts.update(record_counts(item))
            return counts
        counts = record_counts(pcb)
        pads = [pad for m in modules for pad in children(m, "pad")]
        for unsupported in ("footprint", "hole", "slot_hole"):
            if counts[unsupported]:
                raise ValueError("unmodeled board record "+unsupported)
        if counts["module"] != len(modules) or counts["via"] != len(vias) or counts["pad"] != len(pads):
            raise ValueError("module, via, or pad outside supported hierarchy")
        if counts["drill"] != sum(len(children(obj, "drill")) for obj in [*pads, *vias]):
            raise ValueError("drill outside pad or via")
        rows, seen_refs = [], set()
        for i, via in enumerate(vias, 1):
            try:
                rows.append(via_row(i, via))
            except (TypeError, ValueError) as error:
                result["unmodeled"].append({"id": f"via[{i}]", "reason": str(error)})
        for m in modules:
            labels = [t[2] for t in children(m, "fp_text") if len(t) >= 3 and t[1] == "reference"]
            if len(labels) != 1 or not labels[0] or labels[0] in seen_refs:
                raise ValueError("missing or ambiguous footprint reference")
            ref = labels[0]
            seen_refs.add(ref)
            side = field(m, "layer")
            if side not in (["F.Cu"], ["B.Cu"]):
                raise ValueError("unsupported footprint layer for "+ref)
            pose = location(m)
            for i, pad in enumerate(children(m, "pad"), 1):
                try:
                    row = pad_row(ref, i, pad, pose, side[0])
                    if row:
                        rows.append(row)
                except (TypeError, ValueError) as error:
                    result["unmodeled"].append({"id": f"{ref}:pad[{i}]", "reason": str(error)})
        if not result["unmodeled"]:
            result.update(status="observed", rows=rows,
                          counts={"total": len(rows), "vias": len(vias),
                                  "padHoles": len(rows)-len(vias), "slots": sum("endMm" in row for row in rows),
                                  "PTH": sum(row["plating"] == "PTH" for row in rows),
                                  "NPTH": sum(row["plating"] == "NPTH" for row in rows)})
    except (IndexError, KeyError, OverflowError, TypeError, ValueError) as error:
        result["unmodeled"].append({"id": "board", "reason": str(error)})
    return result
