"""Cross-check native two-layer LCEDA manufacturing exports against a board readback."""
import argparse
from collections import Counter
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import re
import sys
import zipfile


def require(ok, message):
    if not ok:
        raise ValueError(message)


def table(path):
    data = path.read_bytes()
    text = data.decode("utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
    first = text.splitlines()[0]
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter="\t" if "\t" in first else ",")
    require(len(set(reader.fieldnames)) == len(reader.fieldnames), f"Duplicate column in {path.name}")
    return list(reader)


def inventory(rows, grouped=False):
    result = {}
    for row in rows:
        refs = [ref.strip() for ref in row["Designator"].split(",")] if grouped else [row["Designator"].strip()]
        if grouped:
            require(int(row["Quantity"]) == len(refs), "BOM quantity differs for " + row["Designator"])
        for ref in refs:
            require(ref and ref not in result, "Duplicate or empty designator: " + ref)
            result[ref] = row
    return result


def millimetres(value):
    require(value.endswith("mm"), "Expected explicit mm in placement table: " + value)
    number = float(value[:-2])
    require(math.isfinite(number), "Non-finite placement coordinate")
    return number


NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)"


def drill_holes(data):
    lines = [line.strip() for line in data.splitlines() if line.strip()]
    plated = {";TYPE=PLATED":"PTH", ";TYPE=NON_PLATED":"NPTH"}.get(lines[0])
    require(plated and "M48" in lines and "G90" in lines and lines[-1] == "M30" and
            any(x.startswith("METRIC,") for x in lines), "Unrecognized absolute metric Excellon file")
    tools, holes = {}, []
    tool = None
    for line in lines:
        if line.startswith(";") or line in {"M48", "%", "G90", "G05", "M30"} or line.startswith("METRIC,"):
            continue
        definition = re.fullmatch(r"T(\d+)C("+NUMBER+")",line)
        if definition:
            name, diameter = definition.groups()
            require(name not in tools and float(diameter)>0, "Invalid drill tool")
            tools[name] = float(diameter)
            continue
        select = re.fullmatch(r"T(\d+)",line)
        if select:
            tool = tools[select[1]]
            continue
        point = re.fullmatch(r"X("+NUMBER+")Y("+NUMBER+")",line)
        # The LCEDA decimal variant spells the decimal separator even at 0.
        # Implied decimal or slotted/routed drill commands need another reader.
        require(tool is not None and point and "." in point[1] and "." in point[2],
                "Unsupported drill record: " + line)
        holes.append((float(point[1]),float(point[2]),tool))
    return plated,holes


def fabrication(path, expected_holes):
    holes, layers = {"PTH":[], "NPTH":[]}, {}
    with zipfile.ZipFile(path) as archive:
        for entry in archive.infolist():
            suffix = Path(entry.filename).suffix.upper()
            if suffix not in {".GTL",".GBL",".GKO",".DRL"}:
                continue
            require(entry.file_size <= 50_000_000, "Export member exceeds supported size")
            data = archive.read(entry).decode("ascii")
            if suffix == ".DRL":
                kind, hits = drill_holes(data)
                holes[kind].extend(hits)
            else:
                require(suffix not in layers and "%MOMM*%" in data and data.rstrip().endswith("M02*") and
                        re.search(r"(?:X|Y)[+-]?\d+[^*\n]*D0[13]\*", data), "Invalid or empty Gerber "+entry.filename)
                layers[suffix] = entry.filename
    require(set(layers)=={".GTL",".GBL",".GKO"}, "Missing top, bottom or outline Gerber")
    observed = Counter(tuple(round(k,4) for k in hole) for hole in holes["NPTH"])
    expected = Counter(tuple(round(k*0.0254,4) for k in hole) for hole in expected_holes)
    require(observed == expected, "NPTH drill centres or diameters differ from the board manifest")
    return {"layers":layers,"platedDrillRecords":len(holes["PTH"]),"nonPlatedDrillRecords":len(holes["NPTH"]),
            "npthMm":sorted(holes["NPTH"])}


def audit(folder, expected_bom, board):
    require(board["unit"]=="mil" and board["copperLayerIds"]==[1,2] and board["boardId"], "Expected two-layer board manifest in mil")
    expected = inventory(table(expected_bom))
    bill = inventory(table(folder/"eda-bom.csv"), grouped=True)
    placements = inventory(table(folder/"pick-and-place.csv"))
    components = {c["designator"]:c for c in board["components"]}
    require(len(components)==len(board["components"]) and expected and expected.keys()==bill.keys()==placements.keys()==components.keys(),
            "Designators differ between approved BOM, board and exports")
    for ref, part in expected.items():
        row, placed, actual = bill[ref], placements[ref], components[ref]
        require(part["Footprint"] and part["Footprint"] == row["Footprint"] == placed["Footprint"], "Footprint differs: "+ref)
        require(part["Manufacturer part"] and part["Manufacturer part"].casefold() == row["Manufacturer Part"].casefold(), "MPN differs: "+ref)
        require(actual["layer"] in (1,2) and placed["Layer"]=={1:"T",2:"B"}[actual["layer"]], "Placement side differs: "+ref)
        error = (float(placed["Rotation"])-actual["rotation"]+180)%360-180
        require(abs(error)<=0.01, "Placement rotation differs: "+ref)
        for key in ("x","y"):
            mm = millimetres(placed["Ref "+key.upper()])
            require(abs(actual[key]*0.0254-mm)<=0.001, "Placement reference coordinate differs: "+ref)
    gerber = fabrication(folder/"gerber.zip", board["nonPlatedRoundHolesMil"])
    digests = {f:hashlib.sha256((folder/f).read_bytes()).hexdigest() for f in ("gerber.zip","pick-and-place.csv","eda-bom.csv")}
    return {"status":"passed","boardId":board["boardId"],"designators":len(expected),"files":digests,**gerber}


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--bom",type=Path,required=True)
    parser.add_argument("--board",type=Path,required=True)
    args=parser.parse_args()
    try:
        print(json.dumps(audit(args.folder,args.bom,json.loads(args.board.read_bytes())),indent=2,ensure_ascii=False))
    except (OSError,KeyError,TypeError,IndexError,ValueError,zipfile.BadZipFile) as exc:
        print(json.dumps({"status":"failed","reason":str(exc)},ensure_ascii=False))
        sys.exit(1)
