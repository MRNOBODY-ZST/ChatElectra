"""Replay both cold imports after expanding eight EAGLE circular land diameters."""
import argparse
from contextlib import ExitStack
from dataclasses import replace
from importlib.metadata import version
import io
import json
from pathlib import Path
from warnings import catch_warnings, simplefilter
from zipfile import ZipFile

from drill_excellon import read_drills
from esp32_drill_review import DRILL_FILES, require
from holdout import digest
from prepare_qwiic_explicit_lands import expand_lands, frozen_input
from qwiic_drill_review import FIXTURE, read_output
from qwiic_land_crosscheck import review as independent_lands
from qwiic_land_review import read_land_plots


ARCHIVE_SHA = "b26c5e46f65b22a985678a725d5a0fbfd46a0bf88f78edd54279d380a65f730f"
TOL_MM = 0.00001
CHANGED_PLOTS = {f"Gerber_{side}{layer}.{ext}":side for side,copper,mask in
                 (("Top","GTL","GTS"), ("Bottom","GBL","GBS"))
                 for layer,ext in (("Layer",copper), ("SolderMaskLayer",mask))}


def compare_plot(before_raw, after_raw, permitted):
    from gerbonara.apertures import CircleAperture
    from gerbonara.graphic_objects import Flash, Region
    from gerbonara.rs274x import GerberFile
    from gerbonara.utils import MM

    with catch_warnings():
        simplefilter("error")
        old, new = [GerberFile.from_string(data.decode("ascii")).objects for data in (before_raw,after_raw)]
    require(len(old) == len(new), "Drawn object count changed")
    changes = {}
    for index, (a,b) in enumerate(zip(old,new),1):
        require(type(a) is type(b), f"Drawn object type changed at {index}")
        # Region equality is identity-based in Gerbonara 1.5.0.
        same_geometry = vars(a) == vars(b) if isinstance(a,Region) else a == b
        if same_geometry:
            continue
        require(isinstance(a,Flash) and a.polarity_dark and a.unit == MM
                and isinstance(a.aperture,CircleAperture) and isinstance(b.aperture,CircleAperture)
                and not a.aperture.hole_dia, f"Unexpected object change at {index}")
        point = (a.x,a.y)
        require(point in permitted, f"Unexpected changed flash at {point}")
        uid, before_diameter, after_diameter = permitted[point]
        require(uid not in changes and abs(a.aperture.diameter-before_diameter) <= TOL_MM
                and abs(b.aperture.diameter-after_diameter) <= TOL_MM, f"Unexpected diameters at {uid}")
        expected = replace(a, aperture=replace(a.aperture, diameter=b.aperture.diameter))
        require(b == expected, f"Flash changed beyond its diameter at {uid}")
        changes[uid] = {"plotObject":index, "beforeMm":a.aperture.diameter, "afterMm":b.aperture.diameter}
    require(set(changes) == {row[0] for row in permitted.values()}, "Missing expected flash change")
    return {"drawnObjects":len(old), "changedFlashes":changes}


def compare_cam(old, new, permitted):
    names = new.namelist()
    require(len(names) == len(set(names)) == len(old.namelist()) and set(names) == set(old.namelist()),
            "Manufacturing file set changed")
    plots, drills = {}, {}
    for name in names:
        before, after = old.read(name), new.read(name)
        if name.startswith("Gerber_"):
            side = CHANGED_PLOTS.get(name)
            plots[name] = compare_plot(before,after,permitted[side] if side else {})
        elif name in DRILL_FILES:
            first, second = read_drills(before,name), read_drills(after,name)
            require(first == second, f"Drill program geometry, tool or order changed in {name}")
            drills[name] = len(first["rows"])
        else:
            require(before == after, "Unmodeled changed manufacturing file: "+name)
    return {"plots":plots, "drillProgramRows":drills}


def review(captures=None):
    reference = independent_lands()
    require(reference["checkedHoleSides"] == reference["kicadMatched"] == 110, "Incomplete KiCad reference")
    stages = {}
    with ExitStack() as stack:
        control = stack.enter_context(ZipFile(FIXTURE/"evidence.zip"))
        if captures is None:
            archive = (FIXTURE/"explicit-lands/evidence.zip").read_bytes()
            require(digest(archive) == ARCHIVE_SHA, "Explicit-land evidence archive changed")
            frozen = stack.enter_context(ZipFile(io.BytesIO(archive)))
            require(frozen.read("upstream/License.md") == control.read("upstream/License.md"), "License changed")
            read = frozen.read
        else:
            read = lambda name: (captures/name).read_bytes()
        for stage in ("original","masked"):
            raw = frozen_input(stage == "masked")
            expanded, edits = expand_lands(raw)
            targets = {e["id"] for e in edits}
            snap = json.loads(read(stage+"/native.json"))
            payload = read(stage+"/gerber.zip")
            measured = read_output(expanded, snap, read(stage+"/native.epcb2"), payload)
            require(snap["equalInventoriesBeforeAfterExport"] and measured["sdkPadIdentitiesMatched"] == 22,
                    "SDK pad inventory differs")
            checks = measured["checks"]
            for key in ("sourceToPrimary","primaryViasToSupplementExact","sourceViasToDocument"):
                require(checks[key]["status"] == "matched", "Drill match failed: "+key)
            require(measured["primaryHits"] == 59 and measured["supplementHits"] == 33, "Incomplete drills")
            with ZipFile(io.BytesIO(payload)) as new, ZipFile(io.BytesIO(control.read(stage+"/gerber.zip"))) as old:
                lands = read_land_plots(new, expanded, checks["sourceToPrimary"])
                permitted, rows = {}, []
                for side, layer in lands.items():
                    expected = {r["id"]:r for r in reference["rows"] if r["side"] == side}
                    require({r["sourceId"] for r in layer["lands"]} == set(expected), "Land inventory differs")
                    permitted[side] = {}
                    for land in layer["lands"]:
                        uid = land["sourceId"]
                        ref = expected[uid]
                        size = land["landDiameterMm"]
                        require(abs(size - ref["sourceDerivedOuterMm"]) <= TOL_MM
                                and abs(size - ref["kicadOuterMm"]) <= TOL_MM, f"Unmatched {side} land: {uid}")
                        if uid in targets:
                            point = tuple(land["plottedCenterMm"])
                            permitted[side][point] = uid, ref["lcedaOuterMm"][stage], size
                        rows.append({"side":side, "sourceDiameterMm":ref["sourceDerivedOuterMm"],
                                     "kicadDiameterMm":ref["kicadOuterMm"], **land})
                cam = compare_cam(old,new,permitted)
            stages[stage] = {"projectId":snap["projectId"], "boardId":snap["boardId"], "session":snap["session"],
                             "sourceSha256":digest(raw), "expandedSha256":digest(expanded), "bridge":snap["bridge"],
                             "primaryHolesMatched":measured["primaryHits"], "sdkPadIdentities":measured["sdkPadIdentitiesMatched"],
                             "supplementaryViaDuplicates":measured["supplementHits"], "matchingLandSides":len(rows),
                             **cam, "lands":rows}
    require(stages["original"]["projectId"] != stages["masked"]["projectId"] and
            stages["original"]["session"] != stages["masked"]["session"], "Expected two independent cold projects")
    return {"gerbonara":version("gerbonara"), "archiveSha256":None if captures else ARCHIVE_SHA,
            "kicadReferenceSha256":reference["archiveSha256"], "stages":stages}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--captures", type=Path, help="replay fresh original/ and masked/ capture directories")
    parser.add_argument("--detail", action="store_true", help="include every plated hole side")
    args = parser.parse_args()
    result = review(args.captures)
    if not args.detail:
        for stage in result["stages"].values():
            del stage["lands"]
    print(json.dumps(result, ensure_ascii=False, indent=2))
