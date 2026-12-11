"""Replay Qwiic Twist's local straight repair against the source polygon isolation and native copper plots."""
import argparse
from collections import Counter
from decimal import Decimal
from fractions import Fraction
import json
from pathlib import Path
from xml.etree import ElementTree

from gerber_pour import check
from gerber_pour_distance import matching_plotted_tracks, measure, pour_geometry
from holdout import digest
from review_gap_pour import projected_anchors


def source_rule(raw):
    frames = ElementTree.fromstring(raw).findall("./drawing/board/signals/signal[@name='GND']/polygon[@layer='1']")
    check(len(frames) == 1, "expected a unique EAGLE top GND polygon")
    attributes = dict(frames[0].attrib)
    spacing = Decimal(attributes["isolate"])
    check(spacing > 0 and spacing.is_finite(), "positive EAGLE polygon isolation required")
    return {"sourceSha256": digest(raw), "net": "GND", "layer": 1, "polygon": attributes,
            "unit": "mm", "isolateNm": int(spacing * 1_000_000), "isolateMil": float(spacing / Decimal("0.0254"))}


def drc_delta(a, b):
    def encoded(rows):
        return Counter(json.dumps(row, sort_keys=True) for row in rows)
    before, after = encoded(a), encoded(b)
    return {"added": [json.loads(k) for k in sorted((after-before).elements())],
            "removed": [json.loads(k) for k in sorted((before-after).elements())]}


def compare(directory, *, paired_rule=False):
    def load(name):
        return json.loads((directory/name).read_bytes())
    source = load("source.json")
    rule = source["topGroundRule"]
    check(rule == {"sourceSha256":source["board"]["sourceSha256"],"net":"GND","layer":1,
                   "polygon":{"width":"0.254","layer":"1","isolate":"0.254","rank":"2"},
                   "unit":"mm","isolateNm":254000,"isolateMil":10}, "different source polygon rule")
    threshold = rule["isolateNm"]
    masked = load("masked/capture.json")
    derived = masked["candidate"]
    rat = derived["rat"]
    check(derived["net"] == rat["net"] == "ENCODER_A" and derived["layer"] == 1
          and masked["reopened"]["ratsByNet"].get("ENCODER_A") == 1, "unbound masked candidate")
    gap = {**rat,"widthMil":derived["widthMil"], "anchors":[{**x,"widthMil":x["width"]} for x in derived["anchors"]],
           **{side:[rat[side]["x"],rat[side]["y"]] for side in ("start","end")}}
    reports = {}
    for name in ("masked","prospective","original"):
        cap = load(name+"/capture.json")
        frame = cap["topGround"]
        check(cap["exportWindowStable"] and frame["layer"] == 1 and frame["net"] == "GND" and
              frame["fills"] > 0 and frame["frame"] == frame["region"], "missing bound ground fill")
        raws = {}
        for file, objects in (("top-full.gtl",None),("top-copperfilled.gtl",["CopperFilled"])):
            raw = (directory/name/file).read_bytes()
            receipt = cap["gerber"][file]
            check(len(raw) == receipt["bytes"] and digest(raw) == receipt["sha256"], "capture differs from receipt")
            check(receipt["options"] == {"unit":"mm","digitalFormat":{"integerNumber":4,"decimalNumber":5},
                  "layers":[{"layerId":1,"isMirror":False}],"objects":objects}, "incorrect Gerber export options")
            raws[file] = raw
        geometry, full = pour_geometry(raws, layer_id=1)
        check(all(o["net"] in (None, "GND") for o in geometry["objects"]), "foreign fill net tag")
        anchors, (a,b), diameter, errors = projected_anchors({"gap":gap,"unit":"mil"}, full, layer_id=1)
        tracks = matching_plotted_tracks(full, a,b,diameter,0,expected_net=gap["net"],layer_id=1)
        check(len(tracks) == int(name != "masked"), "expected missing then unique registered repair")
        distances = measure(geometry, a,b,diameter,refine_arc_upper=True)
        reports[name] = {"boardId":cap["reopened"]["boardId"], "designSha256":cap["reopened"]["designSha256"],
            "topGround":frame,"gerberSha256":{key:digest(value) for key,value in raws.items()},
            "identicalFullAndFilteredCopperSection":True,"registeredAnchors":anchors,"anchorTipAbsErrorNm":errors,
            "axisNm":[a,b],"diameterNm":diameter,"matchingTrackStrokes":tracks,
            "objects":dict(Counter(o["shape"] for o in geometry["objects"])),
            "clearance":distances,"satisfiesSourceIsolation":distances["lowerNm"] >= threshold,
            "belowSourceIsolation":distances["upperNm"] < threshold,
            "drcCount":len(cap["reopened"]["drc"]), "ratlinesByNet":cap["reopened"]["ratsByNet"]}
        if name != "prospective" and not paired_rule:
            check(len(cap["recordChanges"]) == 1 and cap["recordChanges"][0]["header"] == {"type":"POURED","id":'["POURED","ie53"]'}
                  and cap["recordChanges"][0]["before"] is None, "rebuild changed non-pour records")
    copy = load("prospective/capture.json")
    trial = load("prospective/trial.json")
    receipt = trial["receipt"]
    source_obs, after = copy["sourceReopened"], copy["reopened"]
    check(receipt["copyId"] == after["boardId"] and receipt["sourceBoardId"] == masked["reopened"]["boardId"]
          and receipt["copyScope"] == "board-with-schematic" and receipt["state"] == "completed" and receipt["saved"]
          and copy["sourceUnchanged"] and source_obs["designSha256"]==masked["reopened"]["designSha256"],
          "copy receipt or source revision mismatch")
    line = receipt["segments"]
    check(len(line)==1 and receipt["net"]==gap["net"] and receipt["layer"]==1
          and line[0]["start"] == rat["start"] and line[0]["end"] == rat["end"]
          and Fraction(str(receipt["widthMil"]))==Fraction(str(gap["widthMil"])), "different copper was requested")
    changes = copy["sourceToCopyChanges"]
    expected_fill = {"type":"POURED","id":'["POURED","ie53"]'}
    check(len(changes)==2 and len(copy["changesOnRefill"])==1 and copy["changesOnRefill"][0]["header"] == expected_fill
          and copy["changesOnRefill"][0] in changes
          and any(x["header"]=={"type":"LINE","id":line[0]["id"]} and x["before"] is None and x["after"] for x in changes),
          "unexpected copy write set")
    source_owner, copy_owner = copy["sourceOwner"],copy["copyOwner"]
    check(source_owner["project"]==copy_owner["project"] and source_owner["pcb"] == receipt["sourceBoardId"]
          and copy_owner["pcb"] == receipt["copyId"] and source_owner["schematic"] != copy_owner["schematic"]
          and not (set(source_owner["pages"]) & set(copy_owner["pages"])), "copy pairing mismatch")
    def pages(key, owner):
        data = copy[key]
        check(sorted(p["uuid"] for p in data)==sorted(owner["pages"]) and len(data)>0, "missing paired page")
        return sorted((p["name"],p["drawingSha256"],p["electrical"]["status"],p["electrical"]["components"]) for p in data)
    check(pages("sourcePages",source_owner)==pages("copyPages",copy_owner), "different schematic templates")
    check(after["ruleSha256"] == source_obs["ruleSha256"], "unexpected rule mutation")
    delta = drc_delta(source_obs["drc"],after["drc"])
    check(not delta["added"] and {n:v for n,v in source_obs["ratsByNet"].items() if n!=gap["net"]} == after["ratsByNet"],
          "DRC or non-target connectivity regression")
    return {"targetNet":gap["net"],"sourceTopGroundIsolationMil":rule["isolateMil"],"arms":reports,
            "sourceBoardId":source_owner["pcb"],"copyBoardId":copy_owner["pcb"],
            "copyDrcDeltaToSource":delta, "intermediateDrcDeltaToSource":drc_delta(source_obs["drc"],copy["beforeRefill"]["drc"]),
            "pairedTemplatePages":len(copy_owner["pages"]),"originalElectricalSchematicImported":False,
            "protectedChanges":changes,"qualifiesAsSourceClearanceRepair":reports["prospective"]["satisfiesSourceIsolation"],
            "frozenBenchmarkScoreChanged":False}


def independent_cam(directory):
    """Numerical cross-check with a second Gerber reader and GEOS. No imports in the standard replay path."""
    from importlib.metadata import version
    from gerbonara import GerberFile
    from shapely import geos_version_string
    from shapely.geometry import LineString
    from crosscheck_gap_plot import MM_PER_MIL, block, estimate, matched_strokes

    probe = json.loads((directory/"masked/capture.json").read_bytes())["candidate"]
    out = {}
    for name in ("masked","prospective","original"):
        path = directory/name
        native = json.loads((path/"capture.json").read_bytes())
        files = [path/file for file in ("top-full.gtl","top-copperfilled.gtl")]
        for file in files:
            check(digest(file.read_bytes()) == native["gerber"][file.name]["sha256"], "unbound CAM input")
        full, filtered = [file.read_text("ascii").splitlines() for file in files]
        check(block(full, "Copper") == block(filtered, "Copper"), "different CAM copper blocks")
        for lines in (full, filtered):
            check("G04 Layer: TopLayer*" in lines and "G04 Layer Configs: 1*" in lines and
                  "G04 Scale: 100 percent, Rotated: No, Reflected: No*" in lines, "wrong CAM coordinate frame")
        full_objects, copper = [GerberFile.open(file).objects for file in files]
        check(full.index("G04 Track Start*")>full.index("G04 Copper End*"), "unexpected CAM draw order")
        tracks = GerberFile.from_string("\n".join(full[:full.index("G04 Copper Start*")] + block(full,"Track") + ["M02*"])).objects
        width = probe["widthMil"] * MM_PER_MIL
        points, widths = [], []
        for stub in probe["anchors"]:
            start, end = [tuple(v*MM_PER_MIL for v in stub[k]) for k in ("a","b")]
            actual, extracted = [matched_strokes(objs,start,end,width) for objs in (full_objects,tracks)]
            check(len(actual) == len(extracted) == 1 and actual[0][1:]==extracted[0][1:], "ambiguous CAM copper registration")
            points.append(actual[0][1] if stub["tip"]==stub["a"] else actual[0][2])
            widths.append(actual[0][3])
        check(widths[0] == widths[1] and points[0]!=points[1], "inconsistent CAM tip/width")
        hits = matched_strokes(tracks, *points, widths[0])
        check(len(hits) == int(name != "masked"), "unexpected CAM Track match count")
        estimates = [estimate(copper,LineString(points),widths[0],tol) for tol in (.0001,.00001,.000001)]
        out[name] = {"estimates":estimates, "matchingTrackStrokes":len(hits), "axisMm":points,"diameterMm":widths[0],
                     "gerberSha256":{file.name:digest(file.read_bytes()) for file in files}}
    return {"method":"Gerbonara plus GEOS; distances are numerical estimates with chorded arcs",
            "gerbonara":version("gerbonara"),"shapely":version("shapely"),"geos":geos_version_string,"arms":out}


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture",type=Path)
    parser.add_argument("--independent-cam", action="store_true")
    args = parser.parse_args()
    print(json.dumps((independent_cam if args.independent_cam else compare)(args.capture), indent=2, ensure_ascii=False))
