"""Expand eight EAGLE automatic circular pad diameters on a frozen Qwiic input."""
import argparse
import json
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from capture_esp32_drills import capture_input
from drill_source_eagle import extract_holes
from holdout import digest, inspect_eagle
from pad_layer_fidelity import unique
from qwiic_drill_review import ARCHIVE_SHA, FIXTURE
from qwiic_land_crosscheck import source_outer


TARGETS = {"J7": tuple("123456"), "SW1": ("M1", "M2")}


def frozen_input(masked):
    archive = FIXTURE / "evidence.zip"
    if digest(archive.read_bytes()) != ARCHIVE_SHA:
        raise ValueError("The frozen Qwiic single-board archive has changed")
    with ZipFile(archive) as z:
        original = z.read("upstream/Qwiic Twist.brd")
    return inspect_eagle(original, "ENCODER_A")[2].encode() if masked else original


def expand_lands(raw):
    board = ET.fromstring(raw).find("drawing/board")
    params = {p.attrib["name"]: p.attrib["value"] for p in board.findall("designrules/param")}
    inventory = extract_holes(raw)
    if inventory["status"] != "observed" or params["psTop"] != "-1" or params["psBottom"] != "-1":
        raise ValueError("Expected modeled two-layer round lands with package-defined shapes")
    holes = {h["id"]: h for h in inventory["rows"]}
    expanded = raw
    edits = []
    elements = board.findall("elements/element")
    for ref, pins in TARGETS.items():
        element = unique([e for e in elements if e.get("name") == ref], ref)
        lib, pkg = element.attrib["library"], element.attrib["package"]
        users = [e.get("name") for e in elements if e.get("library") == lib and e.get("package") == pkg]
        if users != [ref]:
            raise ValueError("Package edit would change additional instances: "+str(users))
        library = unique([l for l in board.findall("libraries/library") if l.get("name") == lib], lib)
        package = unique([p for p in library.findall("packages/package") if p.get("name") == pkg], pkg)
        for pin in pins:
            uid = f"{ref}/pad/{pin}"
            pad = unique([p for p in package.findall("pad") if p.get("name") == pin], uid)
            if pad.get("shape", "round") != "round" or "diameter" in pad.attrib or len(pad):
                raise ValueError("Expected an automatic round pad: "+uid)
            widths = [source_outer(holes[uid], {}, params, side) for side in ("Top","Bottom")]
            if widths[0] != widths[1]:
                raise ValueError("Cannot express different outer-layer diameters on "+uid)
            # Preserve every other byte (including XML entity spelling and line
            # endings). The exact tag resolved by library/package must be unique.
            tag = ET.tostring(pad, encoding="utf8", xml_declaration=False).strip().replace(b" />",b"/>")
            if not tag.endswith(b"/>") or raw.count(tag) != 1:
                raise ValueError("Frozen pad tag is not byte-unique: "+uid)
            addition = f' diameter="{widths[0]}"'.encode("ascii")
            expanded = expanded.replace(tag,tag[:-2]+addition+b"/>",1)
            edits.append({"id":uid,"library":lib,"package":pkg,"diameterMm":widths[0]})
    return expanded, edits


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--masked", action="store_true")
    outputs = parser.add_mutually_exclusive_group(required=True)
    outputs.add_argument("--export", type=Path, help="write a new standalone EAGLE input")
    outputs.add_argument("--capture", type=Path, help="cold-import and export to a new output directory")
    args = parser.parse_args()
    raw = frozen_input(args.masked)
    expanded, edits = expand_lands(raw)
    receipt = {"sourceSha256":digest(raw), "expandedSha256":digest(expanded),"changes":edits}
    if args.export:
        with args.export.open("xb") as f:
            f.write(expanded)
    else:
        receipt["host"] = capture_input(args.capture, "qwiic-twist", expanded, ".brd")
    print(json.dumps(receipt,indent=2))
