"""Decode the explicit-decimal through-drill dialects used by KiCad 5.1 and LCEDA Pro 4.1."""
from math import isfinite
import re


DECIMAL = r"[+-]?\d+\.\d*"
XY = rf"X({DECIMAL})Y({DECIMAL})"
ROLES = {"PTH_Through": ("PTH", "primary"), "NPTH_Through": ("NPTH", "primary"),
         "PTH_Through_Via": ("PTH", "via-only")}


def read_drills(data, filename):
    if not isinstance(filename, str) or not filename.strip():
        raise ValueError("Missing drill file identity")
    lines = [s.strip() for s in data.decode("utf-8-sig").splitlines() if s.strip()]
    comments = [s for s in lines if s.startswith(";")]
    code = [s for s in lines if not s.startswith(";")]
    if not code or code[0] != "M48" or code[-1] != "M30" or code.count("%") != 1:
        raise ValueError(f"{filename}: incomplete drill program")
    i = code.index("%")
    header, body = code[1:i], code[i+1:-1]
    declarations = ("; FORMAT=", ";TYPE=", ";Layer:", "; #@! TF.FileFunction")
    if any(s.startswith(declarations) for s in lines[lines.index("%")+1:]):
        raise ValueError("Drill format and plating declarations must precede the program")
    formats = [s for s in comments if s.startswith("; FORMAT=")]
    attrs = [s for s in comments if "TF.FileFunction" in s]
    types = [s for s in comments if s.startswith(";TYPE=")]
    layers = [s.removeprefix(";Layer: ") for s in comments if s.startswith(";Layer:")]
    if header[:2] == ["FMAT,2","INCH"]:
        if formats != ["; FORMAT={-:-/ absolute / inch / decimal}"] or types or layers:
            raise ValueError("Missing or conflicting KiCad drill format")
        if attrs == ["; #@! TF.FileFunction,Plated,1,2,PTH"]:
            plating = "PTH"
        elif attrs == ["; #@! TF.FileFunction,NonPlated,1,2,NPTH"]:
            plating = "NPTH"
        else:
            raise ValueError("Unknown KiCad drill plating or layer span")
        header, scale, role, dialect = header[2:], 25.4, "primary", "KiCad-inch"
    elif header[:1] == ["METRIC,LZ,0000.00000"]:
        if len(layers) != 1 or layers[0] not in ROLES or attrs or formats:
            raise ValueError("Unknown LCEDA drill layer span or conflicting declaration")
        plating, role = ROLES[layers[0]]
        if types != [";TYPE="+{"PTH":"PLATED","NPTH":"NON_PLATED"}[plating]]:
            raise ValueError("Missing or contradictory LCEDA drill plating")
        header, scale, dialect = header[1:], 1.0, "LCEDA-metric"
    else:
        raise ValueError("Unsupported Excellon unit/format")
    tools = {}
    for line in header:
        m = re.fullmatch(rf"T(\d+)C({DECIMAL})",line)
        if not m or int(m[1]) <= 0 or int(m[1]) in tools:
            raise ValueError("Invalid or duplicate drill tool: "+line)
        diameter = float(m[2])*scale
        if not isfinite(diameter) or diameter <= 0:
            raise ValueError("Invalid tool diameter")
        tools[int(m[1])] = diameter
    if len(body) < 2 or sorted(body[:2]) != ["G05","G90"]:
        raise ValueError("Expected absolute drilling mode")
    rows, tool, pos = [], None, 2

    def point(groups):
        coords = [float(v)*scale for v in groups]
        if not all(map(isfinite, coords)):
            raise ValueError("Non-finite drill coordinates")
        return coords

    while pos < len(body):
        line = body[pos]
        pos += 1
        select = re.fullmatch(r"T(\d+)",line)
        if select:
            tool = int(select[1])
            if tool == 0 and pos == len(body):
                break
            if tool not in tools:
                raise ValueError("Undefined tool: "+line)
            continue
        if tool is None:
            raise ValueError("Hit without a selected tool")
        hit = re.fullmatch(XY,line)
        cycle = re.fullmatch(XY+"G85"+XY,line)
        rapid = re.fullmatch("G00"+XY,line)
        end = None
        if hit:
            start = point(hit.groups())
        elif dialect == "LCEDA-metric" and cycle:
            start, end = point(cycle.groups()[:2]), point(cycle.groups()[2:])
        elif dialect == "KiCad-inch" and rapid and len(body) >= pos+4:
            lower, travel, lift, mode = body[pos:pos+4]
            routed = re.fullmatch("G01"+XY,travel)
            if not routed or (lower, lift, mode) != ("M15","M16","G05"):
                raise ValueError("Unrecognized routed slot sequence")
            start, end = point(rapid.groups()), point(routed.groups())
            pos += 4
        else:
            raise ValueError(f"{filename}: unsupported drill instruction {line}")
        row = {"id":f"{filename}#{len(rows)+1}", "pointMm":start, "diameterMm":tools[tool],
               "plating":plating, "tool":tool}
        if end is not None:
            if start == end:
                raise ValueError("Zero-length routed slot")
            row["endMm"] = end
        rows.append(row)
    return {"filename":filename, "dialect":dialect, "plating":plating, "role":role, "rows":rows}
