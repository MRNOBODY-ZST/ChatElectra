"""Replay two Qwiic Twist single-board exports against their independently parsed EAGLE holes."""
import argparse
import io
import json
from pathlib import Path
from zipfile import ZipFile

from drill_excellon import read_drills
from drill_source_eagle import extract_holes
from esp32_drill_review import DRILL_FILES, compare, native_vias, require, sdk_holes
from holdout import MANIFEST, ROOT, digest, inspect_eagle


FIXTURE = ROOT/"qwiic-twist-drills"
ARCHIVE_SHA = "79fb7458dd9f51ee7245eec5723a08fd228c54b4cf9ab6374191c541b505bb49"
CAM_DIGIT_MM = 0.00001
SDK_HALF_TENTH_MIL_MM = 0.00127


def read_output(raw, snap, document, manufacturing):
    require(digest(raw) == snap["sourceSha256"] and digest(document) == snap["nativeDocumentSha256"]
            and digest(manufacturing) == snap["gerberZipSha256"], "Unbound capture")
    require(snap["bridge"]["host"] == snap["hostVersion"] and snap["bridge"]["boardId"] == snap["boardId"],
            "Unexpected bridge target")
    inventory = extract_holes(raw)
    require(inventory["status"] == "observed", "Unmodeled EAGLE geometry: "+str(inventory["unmodeled"]))
    expected = inventory["rows"]
    with ZipFile(io.BytesIO(manufacturing)) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".drl")]
        require(len(names) == len(DRILL_FILES) and set(names) == set(snap["drillFiles"]) == DRILL_FILES,
                "Unexpected drill program set")
        main, supplement = [], []
        for name in sorted(names):
            payload = z.read(name)
            require(digest(payload) == snap["drillFiles"][name], "Drill SHA-256 mismatch")
            program = read_drills(payload, name)
            (main if program["role"] == "primary" else supplement).extend(program["rows"])

    primary_check = compare(expected, main, CAM_DIGIT_MM)
    vias = [r for r in expected if r["source"] == "via"]
    sdk = sdk_holes(snap)
    document_vias = native_vias(document, snap["boardId"])
    require({r["id"] for r in document_vias} == {v["id"] for v in snap["vias"]}, "Native via identities differ")
    electrical = [r for r in expected if r["source"] in {"pad","via"}]
    checks = {"sourceToPrimary":primary_check, "sourceViasToSupplement":compare(vias,supplement,CAM_DIGIT_MM),
              "sourceViasToDocument":compare(vias,document_vias,CAM_DIGIT_MM),
              "sdkPadsAndViasAtCamDigit":compare(electrical,sdk,CAM_DIGIT_MM),
              "sdkPadsAndViasAtHalfTenthMil":compare(electrical,sdk,SDK_HALF_TENTH_MIL_MM)}
    # Restrict a second exact match to the same physical via hits in the
    # primary drill program. Counting equal tool codes or records is insufficient.
    via_ids = {v["id"] for v in vias}
    via_hits = {m["observedId"] for m in primary_check["matches"] if m["expectedId"] in via_ids}
    checks["primaryViasToSupplementExact"] = compare([r for r in main if r["id"] in via_hits], supplement, 0)
    owners = {c["id"]:c["ref"] for c in snap["components"]}
    pads = {(owners[p["owner"]],p["pin"]):p for p in snap["pads"] if p["owner"] is not None}
    sdk_by_id = {r["id"]:r for r in sdk}
    primary_by_id = {r["id"]:r for r in main}
    matches = {m["expectedId"]:m["observedId"] for m in primary_check["matches"]}
    sdk_matches = {m["expectedId"]:m["observedId"] for m in checks["sdkPadsAndViasAtHalfTenthMil"]["matches"]}
    identities = []
    for hole in (r for r in expected if r["source"] == "pad"):
        ref_pin = hole["ref"],hole["pin"]
        pad = pads.get(ref_pin)
        matched = pad is not None and (pad["net"] or None) == hole["net"] and sdk_matches.get(hole["id"]) == pad["id"]
        identities.append({"id":hole["id"], "ref":ref_pin[0], "pin":ref_pin[1], "net":hole["net"],
                           "source":hole, "sdk":sdk_by_id[pad["id"]] if pad else None,
                           "sdkNet":pad["net"] if pad else None, "sdkIdentityMatches":matched,
                           "primary":primary_by_id.get(matches.get(hole["id"]))})
    return {"inputSha256":digest(raw), "projectId":snap["projectId"], "boardId":snap["boardId"],
            "hostVersion":snap["hostVersion"], "bridgeVersion":snap["bridge"]["version"],
            "sourceCounts":inventory["counts"], "rawDrillHits":len(main)+len(supplement),
            "primaryHits":len(main), "supplementHits":len(supplement), "sdkPadRowsBothViews":len(snap["pads"]),
            "sdkPadIdentitiesMatched":sum(r["sdkIdentityMatches"] for r in identities),
            "groundThroughPads":[r for r in identities if r["net"] == "GND"], "checks":checks}


def review():
    board = next(b for b in MANIFEST["boards"] if b["id"] == "qwiic-twist")
    archive = (FIXTURE/"evidence.zip").read_bytes()
    require(digest(archive) == ARCHIVE_SHA, "Qwiic evidence archive changed")
    with ZipFile(io.BytesIO(archive)) as z:
        original = z.read("upstream/"+Path(board["path"]).name)
        require(digest(original) == board["sourceSha256"] and digest(z.read("upstream/License.md")) == board["licenseSha256"],
                "Upstream board or license changed")
        masked = inspect_eagle(original, board["targetNet"])[2].encode("utf8")
        stages = {}
        for stage,raw in (("original",original), ("masked",masked)):
            stages[stage] = read_output(raw, json.loads(z.read(stage+"/native.json")), z.read(stage+"/native.epcb2"),
                                        z.read(stage+"/gerber.zip"))
    require(stages["original"]["projectId"] != stages["masked"]["projectId"], "Expected two independent projects")
    return {"schema":"chatelectra.qwiic-drills/1", "revision":board["revision"], "archiveSha256":ARCHIVE_SHA, "stages":stages}


def summary(result):
    stages = {}
    detailed = {"matches","discrepancies","duplicateGroups","ambiguousGroups"}
    for name, stage in result["stages"].items():
        checks = {key:{k:v for k,v in check.items() if k not in detailed} for key,check in stage["checks"].items()}
        stages[name] = {**stage, "checks":checks}
    return {**result, "stages":stages}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--detail", action="store_true", help="include all successful and unmatched hole IDs")
    parser.add_argument("--require", help="require a named comparison in both exports")
    args = parser.parse_args()
    result = review()
    checks = result["stages"]["original"]["checks"]
    if args.require and args.require not in checks:
        parser.error("choose a comparison in "+", ".join(checks))
    print(json.dumps(result if args.detail else summary(result), ensure_ascii=False, indent=2))
    if args.require:
        raise SystemExit(int(any(s["checks"][args.require]["status"] != "matched" for s in result["stages"].values())))
