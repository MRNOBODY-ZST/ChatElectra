"""Compare source annulus rules with KiCad 10.0.8 and LCEDA 4.1.128 plotted circular lands."""
import argparse
from collections import Counter
from decimal import Decimal
import io
import json
import math
from pathlib import Path
import re
from warnings import catch_warnings, simplefilter
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from drill_source_eagle import extract_holes
from esp32_drill_review import require
from holdout import digest
from kicad_outline_fidelity import board_tree
from qwiic_land_review import FIXTURE, review as lceda_lands


KI_ARCHIVE = "19f4461f9162330deb0a4d208cbc2944cdfba0b1752161d26b079aa5198d7b08"
ART_PATHS = {("kicad_pcb","footprint","fp_arc"), ("kicad_pcb","dimension"),
             ("kicad_pcb","dimension","gr_text"), ("kicad_pcb","gr_text")}


def display_copy(raw):
    counts = Counter()

    def visit(node, parents):
        if node == ["layer","UNDEFINED"]:
            require(parents in ART_PATHS, "Undefined layer on non-display object: "+"/".join(parents))
            counts["/".join(parents)] += 1
        for child in node[1:]:
            if isinstance(child,list):
                visit(child, (*parents,node[0]))

    visit(board_tree(raw), ())
    needle = b'(layer "UNDEFINED")'
    require(sum(counts.values()) == raw.count(needle) and counts, "Unbound layer edits")
    return raw.replace(needle,b'(layer "Dwgs.User")'), dict(counts)


def dimension(value):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)(mm|mil)",value)
    require(match, "Missing EAGLE rule unit")
    return Decimal(match[1]) * (Decimal("0.0254") if match[2]=="mil" else 1)


def source_outer(hole, explicit, params, side):
    if hole["id"] in explicit:
        return explicit[hole["id"]]
    key = "ViaOuter" if hole["source"] == "via" else "Pad"+side
    drill = Decimal(str(hole["diameterMm"]))
    scale = Decimal(params["rv"+key])
    low, high = (dimension(params[prefix+key]) for prefix in ("rlMin","rlMax"))
    require(0 <= scale <= 1 and 0 < low <= high, "Invalid source annulus parameters")
    ring = min(high,max(low,drill*scale))
    return float(drill+2*ring)


def kicad_lands(plot, side, holes):
    from gerbonara.apertures import CircleAperture
    from gerbonara.graphic_objects import Flash
    from gerbonara.rs274x import GerberFile
    from gerbonara.utils import MM

    raw = plot.decode("utf8")
    role = "L1,Top" if side == "Top" else "L2,Bot"
    require("%TF.FileFunction,Copper,"+role+"*%" in raw and "%TF.FilePolarity,Positive*%" in raw
            and "%TF.SameCoordinates,Original*%" in raw and "%FSLAX46Y46*%" in raw, "Incorrect X2 image")
    with catch_warnings():
        simplefilter("error")
        objects = GerberFile.from_string(raw).objects
    require(all(o.polarity_dark for o in objects), "Unexpected clear operation in reference plot")
    rows = {}
    for hole in holes:
        matches = [o for o in objects if isinstance(o,Flash) and math.dist((o.x,o.y),hole["pointMm"]) < 0.00001]
        require(len(matches)==1, "Unmatched or ambiguous X2 pad: "+hole["id"])
        obj = matches[0]
        require(isinstance(obj.aperture,CircleAperture) and obj.unit == obj.aperture.unit == MM
                and not obj.aperture.hole_dia, "Unmodeled X2 land")
        kind = "ViaPad" if hole["source"] == "via" else "ComponentPad"
        require(dict(obj.aperture.attrs).get(".AperFunction") == (kind,), "Unexpected X2 land type")
        if kind == "ComponentPad":
            require(obj.attrs.get(".P") == (hole["ref"],hole["pin"]), "X2 ref/pin mismatch")
        rows[hole["id"]] = obj.aperture.diameter
    return rows


def review():
    lceda = lceda_lands()
    archive = (FIXTURE/"kicad-cam.zip").read_bytes()
    require(digest(archive) == KI_ARCHIVE,"KiCad control archive changed")
    with ZipFile(io.BytesIO(archive)) as z, ZipFile(FIXTURE/"evidence.zip") as original:
        source = original.read("upstream/Qwiic Twist.brd")
        binding = json.loads(z.read("binding.json"))
        raw = z.read("qwiic.kicad_pcb")
        mapped, edits = display_copy(raw)
        require(digest(source) == binding["sourceSha256"] and digest(raw) == binding["originalKiCadSha256"]
                and digest(mapped) == binding["displayCopySha256"], "KiCad control binding mismatch")
        runs = json.loads(z.read("cam-log.json"))
        require([(r["operation"],r["exit"]) for r in runs] == [("version",0),("raw",3),("gerbers",0),("drill",0)]
                and runs[0]["stdout"].strip()=="10.0.8", "Unexpected KiCad run")
        inventory = extract_holes(source)
        board = ET.fromstring(source).find("drawing/board")
        params = {p.attrib["name"]:p.attrib["value"] for p in board.findall("designrules/param")}
        require(inventory["status"] == "observed" and params["psTop"] == params["psBottom"] == "-1","Unexpected source land overrides")
        holes = [h for h in inventory["rows"] if h["plating"] == "PTH"]
        rows = []
        for side, name in (("Top","F_Cu.gtl"), ("Bottom","B_Cu.gbl")):
            control = kicad_lands(z.read("cam/display-layer-copy-"+name),side,holes)
            native = {stage:{r["sourceId"]:r for r in sides[side]["lands"]} for stage,sides in lceda["stages"].items()}
            for h in holes:
                uid = h["id"]
                expected = source_outer(h,inventory["explicitLandDiametersMm"],params,side)
                k = control[uid]
                measurements = {stage:features[uid]["landDiameterMm"] for stage,features in native.items()}
                rows.append({"id":uid,"side":side,"drillMm":h["diameterMm"],"explicit":uid in inventory["explicitLandDiametersMm"],
                             "sourceDerivedOuterMm":expected,"kicadOuterMm":k,"lcedaOuterMm":measurements,
                             "kicadMatchesSource":abs(k-expected) <= 0.00001,
                             "bothLcedaMatchSource":all(abs(v-expected)<=0.00001 for v in measurements.values())})
    return {"archiveSha256":KI_ARCHIVE,"displayLayerReferencesMoved":edits,
            "checkedHoleSides":len(rows),"kicadMatched":sum(r["kicadMatchesSource"] for r in rows),
            "bothLcedaMatched":sum(r["bothLcedaMatchSource"] for r in rows),"rows":rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--detail", action="store_true", help="include source and measured diameters for every hole side")
    parser.add_argument("--require-equal", action="store_true", help="exit 1 if any compared outer diameter differs")
    parser.add_argument("--map-display-layers", nargs=2, metavar=("KICAD_PCB","NEW_COPY"), type=Path,
                        help="copy the imported control, remapping only its undefined artwork layer references")
    args = parser.parse_args()
    if args.map_display_layers:
        board, output = args.map_display_layers
        mapped, edits = display_copy(board.read_bytes())
        with output.open("xb") as f:
            f.write(mapped)
        print(json.dumps(edits, indent=2))
        raise SystemExit(0)
    result = review()
    if not args.detail:
        result["differences"] = [r for r in result.pop("rows") if not (r["kicadMatchesSource"] and r["bothLcedaMatchSource"])]
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if args.require_equal:
        raise SystemExit(int(min(result["kicadMatched"],result["bothLcedaMatched"]) != result["checkedHoleSides"]))
