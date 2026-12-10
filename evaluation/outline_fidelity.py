"""Offline EAGLE Dimension and LCEDA board-edge centerline/width audit."""
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, DecimalException
import json
from xml.etree import ElementTree

from holdout import ROOT, digest


MM_PER_MIL = Decimal("0.0254")
SCALE = 1_000_000
CAPTURE = ROOT / "outline-regression/imported-outlines.json"
CAPTURE_SHA = "6379a0f0bc503eaa5b146df9922b58c84412de16a580f58903ec62890d32bc73"
EXCEPTIONS = (KeyError, TypeError, IndexError, ValueError, DecimalException)


def number(value, unit):
    if unit == "mm":
        if not isinstance(value, str):
            raise ValueError("EAGLE dimension must be numeric text")
    elif type(value) not in (int, float, Decimal):
        raise ValueError("Native dimension must be a JSON number")
    parsed = Decimal(str(value))
    if not parsed.is_finite() or abs(parsed) > 10**10:
        raise ValueError("Nonfinite or unsupported dimension")
    return parsed / MM_PER_MIL if unit == "mm" else parsed


@dataclass(frozen=True, order=True)
class Edge:
    start: tuple
    end: tuple
    sweep: int
    width: int

    def as_dict(self):
        return {"startMil": [v / SCALE for v in self.start], "endMil": [v / SCALE for v in self.end],
                "sweepDeg": self.sweep / SCALE, "widthMil": self.width / SCALE}


def edge(start, end, sweep, width):
    if width < 0 or abs(sweep) >= 360:
        raise ValueError("Invalid stroke width or full-turn arc")
    start = tuple(round(n * SCALE) for n in start)
    end = tuple(round(n * SCALE) for n in end)
    if start == end or (sweep != 0 and round(sweep * SCALE) == 0):
        raise ValueError("Degenerate segment at comparison precision")
    if start > end:
        start, end, sweep = end, start, -sweep
    return Edge(start, end, round(sweep * SCALE), round(width * SCALE))


def eagle_edges(board):
    table, unknown = defaultdict(list), []
    plain = board.find("plain")
    direct = list(plain) if plain is not None else []
    for index, obj in enumerate(direct, 1):
        if obj.get("layer") != "20":
            continue
        ref = f"plain/*[{index}]/{obj.tag}"
        try:
            if obj.tag != "wire" or obj.attrib.keys() - {"layer", "x1", "y1", "x2", "y2", "width", "curve"}:
                raise ValueError("Unsupported Dimension primitive or wire attributes")
            def point(end):
                return tuple(number(obj.attrib[axis + end], "mm") for axis in "xy")
            sweep = Decimal(obj.get("curve", "0"))
            if not sweep.is_finite():
                raise ValueError("Nonfinite EAGLE sweep")
            table[edge(point("1"), point("2"), sweep, number(obj.attrib["width"], "mm"))].append(ref)
        except EXCEPTIONS as exc:
            unknown.append({"id": ref, "reason": str(exc)})
    plain_children = set(direct)
    for obj in board.iter():
        if obj.get("layer") == "20" and obj not in plain_children:
            unknown.append({"id": obj.tag, "reason": "Dimension primitive outside board/plain"})
    return table, unknown


def native_shape_edges(shape):
    kind = shape.get("kind")
    if (shape.keys() - {"id", "type", "kind", "layer", "path", "width"} or type(shape.get("layer")) is not int
            or shape["layer"] != 11 or shape.get("type") not in ("LINE", "POLY")
            or kind not in ("NORMAL", "BOARD_OUTLINE") and not (kind is None and shape["type"] == "LINE")):
        raise ValueError("Unexpected native shape type, layer, or purpose")
    path = shape["path"]
    if not isinstance(path, list) or len(path) < 5:
        raise ValueError("Incomplete native path")
    width = number(shape["width"], "mil")
    def point(offset):
        return number(path[offset], "mil"), number(path[offset + 1], "mil")
    start, i = point(0), 2
    segments = []
    while i < len(path):
        command = path[i]
        i += 1
        if command == "ARC":
            sweep = number(path[i], "deg")
            if not sweep:
                raise ValueError("Zero native ARC sweep")
            i += 1
            end = point(i)
            segments.append(edge(start, end, sweep, width))
            start, i = end, i + 2
        elif command == "L":
            end = point(i)
            segments.append(edge(start, end, 0, width))
            start, i = end, i + 2
            while i < len(path) and not isinstance(path[i], str):
                end = point(i)
                segments.append(edge(start, end, 0, width))
                start, i = end, i + 2
        else:
            raise ValueError(f"Unsupported native path opcode {command}")
    if shape["type"] == "LINE" and (len(segments) != 1 or segments[0].sweep):
        raise ValueError("Native LINE is not a straight segment")
    return segments


def native_edges(row):
    table, unknown, ids = defaultdict(list), [], set()
    if not isinstance(row, dict) or not isinstance(row.get("shapes"), list):
        return table, [{"reason": "Missing native outline inventory"}]
    for shape in row["shapes"]:
        ref = shape.get("id") if isinstance(shape, dict) else None
        try:
            if not isinstance(ref, str) or not ref or ref in ids:
                raise ValueError("Missing or repeated native record identity")
            ids.add(ref)
            for i, part in enumerate(native_shape_edges(shape), 1):
                table[part].append(f"{ref}#{i}")
        except EXCEPTIONS as exc:
            unknown.append({"id": ref, "reason": str(exc)})
    return table, unknown


def compare_eagle_edges(inventory, native_row):
    source, unknown_source = inventory
    native, unknown_native = native_edges(native_row)
    matches, missing, extra = [], [], []
    for part in sorted(source.keys() | native.keys()):
        left, right = source.get(part, []), native.get(part, [])
        geometry = part.as_dict()
        paired = min(len(left), len(right))
        matches.extend({"source": a, "native": b, **geometry} for a, b in zip(left, right))
        missing.extend({"source": item, **geometry} for item in left[paired:])
        extra.extend({"native": item, **geometry} for item in right[paired:])
    if unknown_source or unknown_native or not (source or native):
        status = "unverified"
    elif missing or extra:
        status = "mismatch"
    else:
        status = "verified"
    return {"status": status, "matches": matches, "missing": missing, "extra": extra,
            "sourceUnparsed": unknown_source, "nativeUnparsed": unknown_native,
            "precision": {"coordinateMil": 1 / SCALE, "widthMil": 1 / SCALE, "sweepDeg": 1 / SCALE}}


def compare_outline(board_xml, native_row):
    return compare_eagle_edges(eagle_edges(board_xml), native_row)


def audit_outline(spec, original, masked):
    kicad = spec.get("path", "").endswith(".kicad_pcb")
    evidence = {"sourceSha256": digest(original), "maskedSha256": digest(masked), "capture": "outline-regression/imported-outlines.json",
                "captureRevision": "ec6308ef3388781e83151d239c6639269d3a36dd"}
    check = {"id": "masked.outline-centerlines", "detail": ("KiCad Edge.Cuts 对原生板边。逐段核对中心线与绘图线宽。"
             if kicad else "EAGLE Dimension 对原生板边线段和圆弧。仅核对中心线端点、带符号扫角及线宽。"),
             "evidence": evidence}
    try:
        data = CAPTURE.read_bytes().replace(b"\r\n", b"\n")
        evidence["captureSha256"] = digest(data)
        if evidence["captureSha256"] != CAPTURE_SHA or evidence["sourceSha256"] != spec["sourceSha256"]:
            return {**check, "status": "mismatch", "reason": "Evidence or frozen source digest differs"}
        rows = [r for r in json.loads(data) if r["id"] == spec["id"]]
        if len(rows) != 1 or rows[0]["maskedSha256"] != evidence["maskedSha256"]:
            return {**check, "status": "mismatch", "reason": "Native outline inventory is not bound to this masked input"}
        if kicad:
            from kicad_outline_fidelity import compare_kicad_outline, source_edges
            source, mask = source_edges(original), source_edges(masked)
            result = compare_kicad_outline(source, rows[0])
        else:
            source_board, mask_board = (ElementTree.fromstring(raw).find("./drawing/board") for raw in (original, masked))
            if source_board is None or mask_board is None:
                raise ValueError("Missing EAGLE board")
            source, mask = eagle_edges(source_board), eagle_edges(mask_board)
            result = compare_eagle_edges(source, rows[0])
        if source != mask:
            return {**check, "status": "mismatch", "reason": "Mask changed the source outline inventory"}
        status = result.pop("status")
        return {**check, "status": status, "evidence": {**evidence, **result}}
    except (OSError, ElementTree.ParseError, ValueError, KeyError, TypeError) as exc:
        return {**check, "status": "unverified", "reason": str(exc)}
