"""Replay the frozen ESP32-PoE Rev D source, native board and manufacturing drill comparison."""
import argparse
from collections import Counter
import io
import json
import math
from pathlib import Path
from zipfile import ZipFile

from drill_excellon import read_drills
from drill_match import compare_holes
from drill_source_kicad import extract_holes
from holdout import MANIFEST, ROOT, digest


FIXTURE = ROOT / "esp32-poe-drills"
ARCHIVE_SHA = "cb130a7efa03f351423dcc56bd6e358ec91dc515af5113663c9c079b9e971087"
MILLIMETRES_PER_MIL = 0.0254
HALF_UPSTREAM_INCH_DIGIT_MM = 0.00005 * 25.4
DRILL_FILES = {"Drill_PTH_Through.DRL", "Drill_NPTH_Through.DRL", "Drill_PTH_Through_Via.DRL"}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def sdk_holes(native):
    require(native["unit"] == "mil" and native["equalInventoriesBeforeAfterExport"] is True, "Unstable SDK snapshot")
    components = {c["id"]:c for c in native["components"]}
    via_ids = {v["id"] for v in native["vias"]}
    counts = native["bridge"]["counts"]
    require(len(components) == len(native["components"]) == counts["components"] and
            len(via_ids) == len(native["vias"]) == counts["vias"], "Incomplete SDK component or via inventory")
    grouped = {False:{}, True:{}}
    by_owner = {}
    for pad in native["pads"]:
        owner = pad["owner"]
        group = grouped[owner is not None]
        require(pad["id"] not in group, "Duplicate pad id within an SDK enumeration")
        if owner is not None:
            require(owner in components, "Unknown pad owner")
            by_owner[pad["id"]] = components[owner]["ref"]
        group[pad["id"]] = {k:v for k,v in pad.items() if k != "owner"}
    require(grouped[False].keys() == grouped[True].keys(), "SDK drilled-pad identity sets differ")
    for id_, a in grouped[False].items():
        b = grouped[True][id_]
        require(abs(a["rotation"]-b["rotation"]) < 1e-10 and all(a[k] == b[k] for k in a if k != "rotation"),
                "SDK drilled-pad readbacks differ for "+id_)
    rows = []
    for id_, pad in grouped[True].items():
        require(pad["layer"] == 12 and pad["offset"] == [0,0] and isinstance(pad["plated"], bool),
                "Unsupported through-pad layer, offset or plating")
        x,y = [c*MILLIMETRES_PER_MIL for c in pad["xy"]]
        shape, *size = pad["hole"]
        require(all(math.isfinite(v) and v > 0 for v in size), "Invalid hole dimensions")
        row = {"id":id_, "ref":by_owner[id_], "pointMm":[x,y], "plating":"PTH" if pad["plated"] else "NPTH"}
        if shape == "ROUND" and len(size) == 1:
            row["diameterMm"] = size[0]*MILLIMETRES_PER_MIL
        elif shape == "SLOT" and len(size) == 2 and size[1] > size[0]:
            row["diameterMm"] = size[0]*MILLIMETRES_PER_MIL
            # The SDK reports cutter width and overall length in mil, then the
            # hole angle relative to the board-space pad rotation (CAM Y up).
            radius = (size[1]-size[0])*MILLIMETRES_PER_MIL/2
            angle = math.radians(pad["rotation"] + pad["holeRotation"])
            dx,dy = radius*math.cos(angle), radius*math.sin(angle)
            row.update(pointMm=[x-dx,y-dy],endMm=[x+dx,y+dy])
        else:
            raise ValueError("Unmodeled through-pad drill shape")
        rows.append(row)
    for via in native["vias"]:
        require(via["viaType"] == 0 and via["id"] not in grouped[True], "Unsupported via type/identity")
        rows.append({"id":via["id"], "pointMm":[c*MILLIMETRES_PER_MIL for c in via["xy"]],
                     "diameterMm":via["hole"]*MILLIMETRES_PER_MIL, "plating":"PTH"})
    return rows


def native_vias(document, board_id):
    rows, headers, unknown = [], [], []
    for line in document.decode("utf8").splitlines():
        if not line:
            continue
        head, payload = line.removesuffix("|").split("||",1)
        h = json.loads(head)
        if h["type"] not in ("DOCHEAD", "VIA"):
            continue
        r = json.loads(payload)
        if h["type"] == "DOCHEAD":
            headers.append((r["docType"],r["uuid"]))
        elif r["viaType"] != "NORMAL":
            unknown.append(h["id"])
        else:
            rows.append({"id":h["id"],"plating":"PTH",
                         "pointMm":[r[k]*MILLIMETRES_PER_MIL for k in ("centerX","centerY")],
                         "diameterMm":r["holeDiameter"]*MILLIMETRES_PER_MIL})
    require(headers == [("PCB",board_id)] and not unknown, "Unknown native board or via span")
    return rows


def source_to_cam(rows):
    # KiCad PCB coordinates grow down. Both archived CAM outputs use board
    # absolute XY (Y up). Do not subtract aux_axis_origin or search for a fit.
    return [{**row, **{k:[row[k][0],-row[k][1]] for k in ("pointMm","endMm") if k in row}} for row in rows]


def compare(expected, observed, tolerance):
    data = compare_holes(expected, observed, tolerance, tolerance)
    deltas = data["matches"]
    data["maxMatchedCoordinateDeltaMm"] = max((r["maxCoordinateDeltaMm"] for r in deltas), default=None)
    data["maxMatchedDiameterDeltaMm"] = max((r["diameterDeltaMm"] for r in deltas), default=None)
    data["axisAndDiameterToleranceMm"] = tolerance
    return data


def review():
    board = next(b for b in MANIFEST["boards"] if b["id"] == "esp32-poe")
    archive = (FIXTURE/"evidence.zip").read_bytes()
    require(digest(archive) == ARCHIVE_SHA, "Archive SHA-256 mismatch")
    with ZipFile(io.BytesIO(archive)) as z:
        source_file = z.read("upstream/"+Path(board["path"]).name)
        require(digest(source_file) == board["sourceSha256"] and
                digest(z.read("upstream/LICENSE")) == board["licenseSha256"], "Unbound upstream source or license")
        vendor = [read_drills(z.read(name), Path(name).name) for name in z.namelist() if name.endswith(".drl")]
        snap = json.loads(z.read("native/native.json"))
        document = z.read("native/native.epcb2")
        gerber = z.read("native/gerber.zip")
    require(snap["sourceSha256"] == digest(source_file) and digest(gerber) == snap["gerberZipSha256"] and
            digest(document) == snap["nativeDocumentSha256"] and snap["bridge"]["boardId"] == snap["boardId"],
            "Native source and manufacturing archive are not bound")
    with ZipFile(io.BytesIO(gerber)) as z:
        names = [s for s in z.namelist() if s.lower().endswith(".drl")]
        require(len(names) == len(DRILL_FILES) and set(names) == set(snap["drillFiles"]) == DRILL_FILES,
                "Unexpected manufacturing drill members")
        host = []
        for name in names:
            payload = z.read(name)
            require(digest(payload) == snap["drillFiles"][name], "Stale drill file "+name)
            host.append(read_drills(payload, name))
    source = extract_holes(source_file)
    require(source["status"] == "observed", "Unmodeled KiCad hole: "+str(source["unmodeled"]))
    rows = source_to_cam(source["rows"])
    native = sdk_holes(snap)
    vias = native_vias(document, snap["boardId"])
    via_ids = {v["id"] for v in vias}
    require(len(via_ids) == len(vias) and via_ids == {v["id"] for v in snap["vias"]}, "SDK/native via identity mismatch")
    vendor_rows = [r for f in vendor for r in f["rows"]]
    main = [r for f in host if f["role"] == "primary" for r in f["rows"]]
    via_plot = [r for f in host if f["role"] == "via-only" for r in f["rows"]]
    # Assert the source and GERBER side independently. A duplicate supplement
    # must be in the primary program at equal size/coordinates and in the set
    # of native via primitives, not merely have the expected record count.
    by_geometry = lambda r: (r["plating"],tuple(r["pointMm"]),tuple(r.get("endMm",[])),r["diameterMm"])
    primary_at = Counter(map(by_geometry, main))
    via_at = Counter(map(by_geometry, via_plot))
    via_duplicated = sum((primary_at & via_at).values())
    sdk_by_id = {r["id"]:r for r in native}
    via_sizes = Counter((round(v["diameterMm"],6), round(sdk_by_id[v["id"]]["diameterMm"],6)) for v in vias)
    compares = {
        "sourceToUpstreamDrl":compare(rows, vendor_rows, HALF_UPSTREAM_INCH_DIGIT_MM),
        "sourceToLcedaPrimaryDrl":compare(rows, main, 0.00001),
        "sourceToSdk":compare(rows, native, HALF_UPSTREAM_INCH_DIGIT_MM),
        "sourceViasToNativeDocument":compare([r for r in rows if r["source"]=="via"], vias, 0.00001),
        "nativeDocumentViasToSupplement":compare(vias, via_plot, 0.00001),
        "nativeSdkPadsToLcedaPrimaryPads":compare([r for r in native if r["id"] not in via_ids],
                                                  [r for r in main if not via_at[by_geometry(r)]], HALF_UPSTREAM_INCH_DIGIT_MM),
    }
    return {"schema":"chatelectra.holdout-drill-review/1","board":"esp32-poe","revision":board["revision"],
            "sourceSha256":board["sourceSha256"],"nativeBoardId":snap["boardId"],"hostVersion":snap["hostVersion"],
            "archiveSha256":ARCHIVE_SHA,"sourceCounts":source["counts"],"sdkDrilledPadsPerView":len(native)-len(via_ids),
            "numberOfRawSdkPadViews":len(snap["pads"]),"sdkVias":len(via_ids),"nativeManufacturingRawRecords":len(main)+len(via_plot),
            "viaDiametersByIdenticalPrimitiveId":[{"nativeMm":a,"sdkMm":b,"count":n} for (a,b),n in sorted(via_sizes.items())],
            "viaSupplementRecords":len(via_plot),"viaSupplementHitsInPrimary":via_duplicated,"checks":compares}


def summary(result):
    return {**result,"checks":{name:{k:v for k,v in check.items() if k not in
            {"matches","discrepancies","duplicateGroups","ambiguousGroups"}} for name,check in result["checks"].items()}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--detail", action="store_true", help="emit every expected/observed ID and deviation")
    parser.add_argument("--require", metavar="CHECK", help="exit 1 if this named comparison has discrepancies")
    args = parser.parse_args()
    result = review()
    if args.require and args.require not in result["checks"]:
        parser.error("unknown comparison; choose "+", ".join(result["checks"]))
    print(json.dumps(result if args.detail else summary(result), ensure_ascii=False, indent=2))
    if args.require:
        raise SystemExit(int(result["checks"][args.require]["status"] != "matched"))
