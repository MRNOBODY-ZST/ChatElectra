"""Extract component origins and physical copper pad geometry from a legacy KiCad board."""
from collections import Counter

from drill_source_kicad import children, field, location, number, point, rotated
from kicad_outline_fidelity import board_tree


def copper_stack(board):
    layer_rows = field(board, "layers")
    pairs = sorted((int(row[0]), row[1]) for row in layer_rows if 0 <= int(row[0]) <= 31)
    ids, names = [i for i, _ in pairs], [layer for _, layer in pairs]
    if (not pairs or pairs[0] != (0, "F.Cu") or pairs[-1] != (31, "B.Cu")
            or len(set(ids)) != len(ids) or len(set(names)) != len(names)):
        raise ValueError("missing or ambiguous physical copper layer inventory")
    return names


def physical_pad(ref, ordinal, pad, component, stack):
    if len(pad) < 4 or not all(isinstance(v, str) for v in pad[1:4]):
        raise ValueError(f"{ref} pad {ordinal}: invalid pad identity")
    pin, role, shape = pad[1:4]
    local_x, local_y, angle = location(pad)
    offset_x, offset_y = rotated(local_x, local_y, component["angleDeg"])
    x, y = component["centerMm"]
    anchor = point(x + offset_x, y + offset_y)
    sizes = field(pad, "size")
    if len(sizes) != 2 or not all(number(n) > 0 for n in sizes):
        raise ValueError(f"{ref} pad {ordinal}: invalid physical size")
    size = list(map(number, sizes))
    layers = field(pad, "layers")
    if not layers or any(not isinstance(layer, str) for layer in layers) or len(set(layers)) != len(layers):
        raise ValueError(f"{ref} pad {ordinal}: empty or ambiguous layer declaration")
    copper = [layer for layer in stack if "*.Cu" in layers or layer in layers]
    unsupported = []
    if role not in ("smd", "thru_hole", "np_thru_hole", "connect"):
        unsupported.append("pad-type:"+role)
    if shape not in ("rect", "circle", "oval"):
        unsupported.append("pad-shape:"+shape)
    elif shape == "circle" and size[0] != size[1]:
        unsupported.append("circle-with-unequal-diameters")
    if not copper or any(l.endswith(".Cu") and l not in stack and l != "*.Cu" for l in layers):
        unsupported.append("unrecognized-copper-layers")
    for kind in ("offset", "rect_delta", "roundrect_rratio", "chamfer_ratio", "chamfer", "primitives", "options"):
        if children(pad, kind):
            unsupported.append("pad-property:"+kind)
    for drill in children(pad, "drill"):
        if any(isinstance(item, list) for item in drill[1:]):
            unsupported.append("nested-drill-property")
    # The 'at' angle on a serialized pad is already absolute, even though its
    # XY is relative to the footprint. Back-side local positions are already flipped.
    return {"id": f"{ref}:pad[{ordinal}]", "ref": ref, "ordinal": ordinal, "number": pin,
            "padType": role, "shape": shape, "side": component["side"], "layers": layers, "copperLayers": copper,
            "localAnchorMm": [local_x, local_y], "anchorMm": anchor, "centerMm": None if unsupported else anchor,
            "angleDeg": angle % 360, "sizeMm": size, "geometryStatus": "unmodeled" if unsupported else "observed",
            "unmodeled": unsupported}


def extract_geometry(raw):
    """Return raw board XY in mm, numbered physical occurrences and unmodeled geometry.

    Components with no pads stay in the inventory. Duplicate pin numbers are
    separate occurrences. The reader does not consult pad net names or connectivity.
    """
    result = {"status": "unsupported", "components": [], "pads": [], "counts": {}, "unmodeled": []}
    try:
        board = board_tree(raw)
        if field(board, "version") not in (["4"], ["20171130"]) or children(board, "footprint") or children(board, "pad"):
            raise ValueError("unsupported board version or footprint hierarchy")
        stack = copper_stack(board)
        parts, pads, unmodeled, seen = [], [], [], set()
        for module in children(board, "module"):
            refs = [r[2] for r in children(module, "fp_text") if len(r) >= 3 and r[1] == "reference"]
            if len(refs) != 1 or not isinstance(refs[0], str) or not refs[0] or refs[0] in seen:
                raise ValueError("missing or ambiguous footprint reference")
            ref = refs[0]
            seen.add(ref)
            layer = field(module, "layer")
            if layer not in (["F.Cu"], ["B.Cu"]) or not isinstance(module[1], str) or not module[1]:
                raise ValueError(f"{ref}: unsupported footprint side or identifier")
            x, y, angle = location(module)
            physical = children(module, "pad")
            component = {"ref": ref, "footprint": module[1], "side": layer[0], "centerMm": point(x,y),
                         "angleDeg": angle % 360, "physicalPads": len(physical)}
            parts.append(component)
            for ordinal, pad in enumerate(physical, 1):
                row = physical_pad(ref, ordinal, pad, component, stack)
                pads.append(row)
                if row["unmodeled"]:
                    unmodeled.append({"id": row["id"], "reasons": row["unmodeled"]})
        counts = {"components": len(parts), "physicalPads": len(pads), "componentSides": dict(Counter(p["side"] for p in parts)),
                  "numberedEndpoints": len({(p["ref"], p["number"]) for p in pads if p["number"]}),
                  "unnumberedPads": sum(not p["number"] for p in pads),
                  "shapes": dict(Counter(p["shape"] for p in pads)), "padTypes": dict(Counter(p["padType"] for p in pads)),
                  "unmodeledPads": len(unmodeled)}
        result.update(status="partial" if unmodeled else "observed", copperLayers=stack, components=parts,
                      pads=pads, counts=counts, unmodeled=unmodeled)
    except (AttributeError, IndexError, KeyError, OverflowError, TypeError, ValueError) as error:
        result["unmodeled"].append({"id": "board", "reasons": [str(error)]})
    return result
