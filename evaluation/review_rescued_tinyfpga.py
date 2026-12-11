"""Replay the rescued KiCad schematic and LCEDA netlist against the pinned legacy export."""

import argparse
from collections import defaultdict
import gzip
import json
from pathlib import Path
import subprocess
import tempfile
from xml.etree import ElementTree
from zipfile import ZipFile

from holdout import ROOT, digest
from import_live import hidden
from kicad_outline_fidelity import sexpr_tree
from probe_tinyfpga_project_import import compare, convert, electrical_rows, reopen
from probe_whole_board_copy import draw_signature


CASE = ROOT / "rule-regression/tinyfpga-electrical/kicad10-rescue"
SCHEMATIC = "TinyFPGA-BX.kicad_sch"


def json_file(path):
    return json.loads(path.read_bytes())


def reference():
    frozen = json_file(CASE.parent / "upstream-v1.json")
    return frozen, {(r["ref"], r["pin"]): r["exportNet"] for r in frozen["endpointRows"]}


def crossings(schematic, drawing):
    # Each legacy grid unit here is 1 mil. The host page-source API uses 10 mil.
    locations = [(1600, 5150), (3500, 5150)]
    source = sexpr_tree(schematic, "kicad_sch")
    junctions = set()
    for obj in source:
        if isinstance(obj, list) and obj[0] == "junction":
            at = next(field for field in obj[1:] if field[0] == "at")
            junctions.add((float(at[1]), float(at[2])))
    seen = defaultdict(list)
    for line in drawing.splitlines():
        if not line.strip():
            continue
        left, right = line.split("||", 1)
        header = json.loads(left)
        if header["type"] != "LINE":
            continue
        body = json.loads(right.removesuffix("|"))
        for xy in locations:
            for end in ("start", "end"):
                if all(abs(body[end + axis] - value / 10) < 1e-7 for axis, value in zip("XY", xy)):
                    seen[xy].append({"line": header["id"], "wire": body["lineGroup"]})
    result = []
    for xy in locations:
        mm = tuple(round(v * 0.0254, 9) for v in xy)
        result.append({"sourceMil": list(xy), "kicadJunctionMm": list(mm), "kicadJunctionPresent": mm in junctions,
                       "nativePageXY": [v / 10 for v in xy], "nativeLineEnds": seen[xy]})
    return result


def replay():
    frozen, expected = reference()
    schematic = (CASE / SCHEMATIC).read_bytes()
    receipt = json_file(CASE / "upgraded-sheet.json")
    zip_receipt = json_file(CASE / "upgraded-zip.json")
    project_zip = CASE / "project-input.zip"
    with ZipFile(project_zip) as archive:
        if (archive.read(SCHEMATIC) != schematic or digest(schematic) != receipt["sha256"] or
                digest(project_zip.read_bytes()) != zip_receipt["sha256"] or
                digest(archive.read("TinyFPGA-BX.kicad_pcb")) != frozen["sources"]["TinyFPGA-BX.kicad_pcb"]["sha256"]):
            raise ValueError("Frozen inputs do not match the tested files")
    xml = ElementTree.fromstring(gzip.decompress((CASE / "kicad-netlist.xml.gz").read_bytes()))
    krows = {"status": "observed", "refs": [c.attrib["ref"] for c in xml.findall("./components/comp")],
             "pins": [[p.attrib["ref"], p.attrib["pin"], n.attrib["name"]] for n in xml.findall("./nets/net")
                      for p in n.findall("node")]}
    page, = receipt["projects"][0]["pages"]
    drawing = gzip.decompress((CASE / "native-schematic-page.txt.gz").read_bytes()).decode()
    rows = electrical_rows(gzip.decompress((CASE / "native-netlist.json.gz").read_bytes()).decode())
    if (draw_signature(drawing)["drawingSha256"] != page["drawingSha256"] or rows != page["electrical"]
            or compare(rows, expected) != page["comparison"]):
        raise ValueError("Independent host reread differs from the first observation")
    repeat = json.loads(gzip.decompress((CASE / "independent-import.json.gz").read_bytes()))
    second_page, = repeat["upgraded-sheet"]["projects"][0]["pages"]
    if (page["project"] == second_page["project"] or second_page["electrical"]["pins"] != rows["pins"]
            or second_page["drawingSha256"] != page["drawingSha256"] or second_page["comparison"] != page["comparison"]
            or repeat["upgraded-zip"] != zip_receipt):
        raise ValueError("Fresh import differs from the original geometry, pin mapping or zip outcome")
    pins = {(ref, pin): net for ref, pin, net in rows["pins"]}
    upgraded = {(ref, pin): net for ref, pin, net in krows["pins"]}
    gnd = defaultdict(list)
    for pair, name in expected.items():
        if name == "GND":
            gnd[pins[pair]].append(list(pair))
    open_pins = []
    for group in frozen["schematicConnectivity"]["groups"]:
        members = group["pins"]
        if len(members) == 1 and pins[tuple(members[0])] == "":
            pair = tuple(members[0])
            open_pins.append({"pin": members[0], "sourceNet": expected[pair], "kicadNet": upgraded[pair],
                              "nativeNet": "", "sourceNoConnectMarkers": group["noConnect"]})
    return {"page": page["page"], "xmlExportTool": xml.findtext("./design/tool"),
            "kicad": compare(krows, expected), "lceda": compare(rows, expected),
            "originalGroundByNativeNet": {n: sorted(p) for n, p in gnd.items()},
            "sourceSingletonsWithBlankNativeNet": open_pins, "crossings": crossings(schematic, drawing),
            "zipReturned": zip_receipt["sdk"], "zipFiles": zip_receipt["files"]}


def reimport(directory):
    directory.mkdir()
    _, expected = reference()
    with tempfile.TemporaryDirectory(prefix="ce-tinyfpga-rescued-") as scratch:
        work = Path(scratch)
        seed = json.loads(subprocess.check_output(["node", str(ROOT.parent / "extension/scripts/routing-benchmark.mjs"),
                                                   "--export", str(work / "seed")]))
        for label, filename, artifact, mime in [("upgraded-sheet", SCHEMATIC, SCHEMATIC, ""),
                                               ("upgraded-zip", "TinyFPGA-BX.zip", "project-input.zip", "application/zip")]:
            with hidden(Path(seed["projectPath"])) as converter:
                attempt, outputs = convert(work, converter, filename, (CASE / artifact).read_bytes(),
                                           work / label, mime, "KiCad")
            attempt.update(variant=label, projects=[])
            for output in outputs:
                project = {}
                reopen(work, output, expected, project)
                attempt["projects"].append(project)
            (directory / (label + ".json")).write_text(json.dumps(attempt, ensure_ascii=False, indent=2) + "\n",
                                                       encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reimport", type=Path, help="Repeat both LCEDA imports and write observations in a new directory")
    args = parser.parse_args()
    if args.reimport:
        reimport(args.reimport)
    else:
        print(json.dumps(replay(), indent=2, ensure_ascii=True))
