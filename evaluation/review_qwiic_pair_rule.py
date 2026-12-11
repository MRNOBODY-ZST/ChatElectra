"""Check the cold-saved pair rule, protected record scope, plots and diagnostic controls."""

import argparse
import json
from pathlib import Path
import re

from gerber_pour import check
from gerber_pour_distance import copper_block, find_plotted_track, measure, pour_geometry
from holdout import digest
from review_pour_distance import MATCH_TOLERANCE_NM, native_trace
from review_qwiic_top_gap import compare, drc_delta, independent_cam


NAME = "Qwiic_GND_ENCODER_A_top"


def projection(path, name, existing):
    def load(folder, file):
        return json.loads((folder / name / file).read_bytes())

    pre = load(path, "before-config.json")
    saved = load(path, "saved-config.json")
    original = pre["rules"]["Spacing"]["Safe Spacing"]["safeClearance"]
    custom = saved["rules"]["Spacing"]["Safe Spacing"].pop(NAME)
    expected_pair = {
        "net1": {"type": "net", "name": "GND"},
        "net2": {"type": "net", "name": "ENCODER_A"},
        "rule": "safeClearance",
        "copperRuleName": NAME,
        "planeRuleName": None,
    }
    check(
        pre["pairs"] == {"Safe Spacing": [], "Creepage Distance": []}
        and pre["regions"] == []
        and saved.pop("pairs") == {"Safe Spacing": [expected_pair], "Creepage Distance": []}
        and {k: v for k, v in pre.items() if k != "pairs"} == saved,
        "altered default, assignment, region or unrelated pair",
    )
    check(
        original["status"] == 0 and original["unit"] == "mm" and list(original["tables"]) == ["1"],
        "unexpected base rule",
    )
    expected = json.loads(json.dumps(original))
    expected.update(editName=NAME, isSetDefault=False, status=1)
    expected["tables"]["2"] = json.loads(json.dumps(original["tables"]["1"]))
    r, c = expected["row"].index("Copper/Plane Zone"), expected["column"].index("Track")
    expected["tables"]["1"]["content"][r][c] = 0.254
    check(custom == expected, "only the top track-versus-zone cell may change")
    capture = load(path, "capture.json")
    additions = capture["changedOnRule"]
    check(
        len(additions) == 2
        and all(row["before"] is None and row["after"] for row in additions)
        and {row["header"]["id"] for row in additions}
        == {
            json.dumps(["RULE", "SAFE", NAME], separators=(",", ":")),
            '["RULE_SELECTOR",[["NET","GND"],["NET","ENCODER_A"]]]',
        },
        "unexpected native write set while saving the pair rule",
    )
    fill = capture["changedOnRefill"]
    check(
        len(fill) == 1
        and fill[0]["header"] == {"type": "POURED", "id": '["POURED","ie53"]'}
        and fill[0]["before"]
        and fill[0]["after"],
        "unexpected native write set during top refill",
    )
    check(
        capture["reopened"]["ratsByNet"] == existing["reopened"]["ratsByNet"],
        "pair assignment changed non-target connectivity",
    )
    return {
        "pair": expected_pair,
        "defaultRulesUnchanged": True,
        "otherAssignmentsAndRegionsUnchanged": True,
        "otherOriginalMatrixCellsUnchanged": True,
        "topTrackToZoneMm": custom["tables"]["1"]["content"][r][c],
        "bottomTrackToZoneMm": custom["tables"]["2"]["content"][r][c],
        "changedOnRule": additions,
        "changedOnRefill": fill,
        "drcDeltaAgainstUnscoped": drc_delta(existing["reopened"]["drc"], capture["reopened"]["drc"]),
    }


def nonpour(path):
    lines = path.read_bytes().decode("ascii").splitlines()
    copper_block(lines)
    definitions = {}
    header = []
    for line in lines[: lines.index("G04 Copper Start*")]:
        match = re.fullmatch(r"%ADD(\d+)(.+)\*%", line)
        if match:
            check(match[1] not in definitions, "duplicate aperture")
            definitions[match[1]] = match[2]
        elif not line.startswith(("G04 EasyEDA Pro ", "G04 Copper Areas: ")):
            header.append(line)
    # Aperture numbers and unused tool declarations vary even on repeated host exports.
    # Compare every selected tool by its actual geometry and preserve every macro definition.
    commands = []
    for line in lines[lines.index("G04 Copper End*") + 1 :]:
        select = re.fullmatch(r"(?:G54)?D(\d+)\*", line)
        commands.append(("aperture", definitions[select[1]]) if select else line)
    return header, commands


def target_clearances(path, bound_arm):
    native = json.loads((path / "target-top.json").read_bytes())
    check(
        native["boardId"] == bound_arm["boardId"]
        and native["designSha256"] == bound_arm["designSha256"]
        and (native["net"], native["layer"]) == ("ENCODER_A", 1),
        "unbound ENCODER_A inventory",
    )
    raw = {file: (path / file).read_bytes() for file in bound_arm["gerberSha256"]}
    check(
        all(digest(content) == bound_arm["gerberSha256"][name] for name, content in raw.items()),
        "plots changed during replay",
    )
    copper, full = pour_geometry(raw, layer_id=1)
    result = {}
    seen = set()
    for row in native["lines"]:
        uid = row["id"]
        trace = {"trace": {**row, "widthMil": row["width"]}, "unit": "mil"}
        a, b, width = native_trace(trace, uid, native["net"], layer_id=1)
        actual = find_plotted_track(
            full, a, b, width, MATCH_TOLERANCE_NM, expected_net=native["net"], layer_id=1
        )
        check(actual["line"] not in seen and uid not in result, "duplicate ENCODER_A plot witness")
        seen.add(actual["line"])
        distance = measure(
            copper, actual["startNm"], actual["endNm"], actual["diameterNm"], refine_arc_upper=True
        )
        result[uid] = {
            "plotLine": actual["line"],
            "lowerNm": distance["lowerNm"],
            "upperNm": distance["upperNm"],
        }
    check(bool(result), "no registered ENCODER_A lines")
    return result


def review(path, baseline):
    out = compare(path, paired_rule=True)
    out["ruleControls"] = {}
    out["drawingControls"] = {}
    for name in ("masked", "original", "prospective"):
        arm = out["arms"][name]
        arm["targetStraightTraceDistancesToGround"] = target_clearances(path / name, arm)
        existing = json.loads((baseline / name / "capture.json").read_bytes())
        if name != "prospective":
            out["ruleControls"][name] = projection(path, name, existing)
        before = nonpour(baseline / name / "top-full.gtl")
        after = nonpour(path / name / "top-full.gtl")
        check(before == after, "plotted copper or apertures outside the GND fill differ")
        out["drawingControls"][name] = {
            "selectedAperturesAndNonPourDrawCommandsIdentical": True,
            "beforeFullGtlSha256": digest((baseline / name / "top-full.gtl").read_bytes()),
            "afterFullGtlSha256": digest((path / name / "top-full.gtl").read_bytes()),
        }
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("--independent-cam", action="store_true")
    arg = parser.parse_args()
    print(
        json.dumps(
            independent_cam(arg.capture) if arg.independent_cam else review(arg.capture, arg.baseline),
            indent=2,
        )
    )
