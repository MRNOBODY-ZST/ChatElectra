"""Measure plotted outer-layer circular lands against the two bound single-board Qwiic drill exports."""
import argparse
from collections import Counter
from importlib.metadata import version
import io
import json
import math
import re
from warnings import catch_warnings, simplefilter
from zipfile import ZipFile

from crosscheck_gap_plot import block
from drill_excellon import read_drills
from drill_source_eagle import extract_holes
from esp32_drill_review import require
from holdout import digest, inspect_eagle
from qwiic_drill_review import FIXTURE, review as drill_review


def flash_positions(lines, section):
    points = Counter()
    for cmd in block(lines, section):
        if not cmd or re.fullmatch(r"G54D\d+\*", cmd):
            continue
        match = re.fullmatch(r"G01X(-?\d+)Y(-?\d+)D03\*", cmd)
        require(match, f"Unmodeled {section} command: "+cmd)
        points[int(match[1])/100000, int(match[2])/100000] += 1
    return points


def bbox_distance(point, bbox):
    (x0,y0),(x1,y1) = bbox
    x,y = point
    return math.hypot(max(x0-x,0,x-x1), max(y0-y,0,y-y1))


def check_layer(raw, side, source, drills, pairs):
    from gerbonara.apertures import CircleAperture
    from gerbonara.graphic_objects import Flash
    from gerbonara.rs274x import GerberFile
    from gerbonara.utils import MM

    lines = raw.decode("ascii").strip().splitlines()
    require(f"G04 Layer: {side}Layer*" in lines and "%MOMM*%" in lines and "%FSLAX45Y45*%" in lines
            and "G04 Scale: 100 percent, Rotated: No, Reflected: No*" in lines and lines[-1] == "M02*",
            "Unrecognized copper plot registration")
    sections = {k:flash_positions(lines, k) for k in ("Pad","Via")}
    with catch_warnings():
        simplefilter("error")
        objects = GerberFile.from_string(raw.decode("ascii")).objects
    clears = [o.bounding_box(unit=MM) for o in objects if not o.polarity_dark]
    rows = []
    for hole in source["rows"]:
        if hole["plating"] != "PTH":
            continue
        uid = hole["id"]
        hit = drills[pairs[uid]]
        xy = hit["pointMm"]
        # Match emitted drill and copper positions on this 4.5-decimal grid.
        # A near-centre flash can still be an eccentric annulus.
        matches = [(i,o) for i,o in enumerate(objects,1) if isinstance(o,Flash) and math.dist((o.x,o.y),xy) <= 0.00001]
        require(len(matches) == 1, "Expected a unique land flash for "+uid)
        index, flash = matches[0]
        center = flash.x, flash.y
        section = "Via" if hole["source"] == "via" else "Pad"
        require(sections[section][center] == 1 and flash.polarity_dark and isinstance(flash.aperture,CircleAperture)
                and flash.unit == flash.aperture.unit == MM and not flash.aperture.hole_dia, "Unsupported flash for "+uid)
        outer = flash.aperture.diameter
        require(all(bbox_distance(center,b) > outer/2 for b in clears), "Clear polarity could clip "+uid)
        require(all(math.dist(center,other["pointMm"]) > (outer+other["diameterMm"])/2
                    for other in drills.values() if other["id"] != hit["id"]), "Neighboring drill could clip "+uid)
        offset = math.dist(xy, center)
        ring = (outer-hit["diameterMm"])/2 - offset
        require(ring > 0, "Drill extends outside land on "+uid)
        explicit = source["explicitLandDiametersMm"].get(uid)
        rows.append({"sourceId":uid, "net":hole.get("net"), "section":section, "plotObject":index,
                     "drillHit":hit["id"], "plottedCenterMm":center, "centerOffsetMm":round(offset,9),
                     "landDiameterMm":outer, "drillDiameterMm":hit["diameterMm"], "minimumFlashRingMm":round(ring,9),
                     "explicitSourceDiameterMm":explicit,
                     "explicitDiameterMatches":None if explicit is None else abs(explicit-outer) <= 0.00001})
    return {"plotSha256":digest(raw), "clearObjectsChecked":len(clears), "features":len(rows),
            "minimumFlashRingMm":min(r["minimumFlashRingMm"] for r in rows),
            "explicitDiameters":sum(r["explicitDiameterMatches"] is not None for r in rows),
            "matchingExplicitDiameters":sum(r["explicitDiameterMatches"] is True for r in rows), "lands":rows}


def review():
    audited = drill_review()
    result = {}
    with ZipFile(FIXTURE/"evidence.zip") as z:
        original = z.read("upstream/Qwiic Twist.brd")
        for stage, snapshot in audited["stages"].items():
            raw = original if stage == "original" else inspect_eagle(original,"ENCODER_A")[2].encode()
            require(digest(raw) == snapshot["inputSha256"], "Wrong EAGLE input")
            check = snapshot["checks"]["sourceToPrimary"]
            require(check["status"] == "matched", "Unregistered drill inventory")
            pairs = {p["expectedId"]:p["observedId"] for p in check["matches"]}
            source = extract_holes(raw)
            with ZipFile(io.BytesIO(z.read(stage+"/gerber.zip"))) as cam:
                drills = {}
                for key in ("PTH","NPTH"):
                    name = f"Drill_{key}_Through.DRL"
                    for hit in read_drills(cam.read(name),name)["rows"]:
                        require("endMm" not in hit, "Slot drill in round-land inventory")
                        drills[hit["id"]] = hit
                result[stage] = {side:check_layer(cam.read(f"Gerber_{side}Layer.G{side[0]}L"),side,source,drills,pairs)
                                 for side in ("Top","Bottom")}
    return {"archiveSha256":audited["archiveSha256"], "gerbonara":version("gerbonara"), "stages":result}


def summary(result):
    stages = {}
    for stage, sides in result["stages"].items():
        stages[stage] = {}
        for side, layer in sides.items():
            brief = {k:v for k,v in layer.items() if k != "lands"}
            brief["groundPads"] = [r for r in layer["lands"] if r["net"] == "GND" and r["section"] == "Pad"]
            stages[stage][side] = brief
    return {**result, "stages":stages}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--detail", action="store_true")
    args = parser.parse_args()
    result = review()
    print(json.dumps(result if args.detail else summary(result), ensure_ascii=False, indent=2))
