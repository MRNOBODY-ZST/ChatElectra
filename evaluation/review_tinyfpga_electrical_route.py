"""Recompute the LED repair's copper, pin/UID and DRC comparisons from four cold native reads."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from holdout import ROOT, digest
from native_trial_review import fingerprints
from probe_tinyfpga_native_pair import ARCHIVE, RESULT, analyze
from probe_tinyfpga_project_import import electrical_rows
from probe_whole_board_copy import canonical, draw_signature
from schematic_pair_review import compare_drc, drc_rows, review_links, summarize_drc
from tinyfpga_pair_acceptance import ends, line_geometry, point, ratline_multiset, receipt_matches, target_line


TRIAL = RESULT / "led-route"
STAGES = ("original", "before", "source", "copy")


def normalized_sch_drc(stage):
    # UUIDs legitimately differ between source and copy. Only replace the verified active sheet UUID.
    page = stage["binding"]["page"]
    records = []
    for row in stage["electrical"]["sch"]["drc"]:
        pins = []
        for item in row["primitives"]:
            if item.get("sheet") != page:
                raise ValueError("Schematic DRC identifies an unexpected sheet")
            pins.append({k: v for k, v in item.items() if k != "sheet"})
        records.append(canonical({**row, "primitives": sorted(pins, key=canonical)}))
    return sorted(records)


def review(folder):
    manifest = json.loads((folder / "workbench.json").read_bytes())
    cold = {k: json.loads(gzip.decompress((folder / f"{k}.json.gz").read_bytes())) for k in STAGES}
    host = {k: cold[k]["host"] for k in STAGES}
    frozen, = [b for b in json.loads((ROOT / "holdout-native-import.json").read_bytes())["boards"] if b["id"] == "tinyfpga-bx"]
    segment, = frozen["targetCopperDiff"]["removedGeometryMil"]
    original = json.loads((RESULT / "report.json").read_bytes())
    checks = {"frozenInputs": (manifest["maskedSha256"] == frozen["maskedSha256"] and manifest["pcbSha256"] == frozen["sourceSha256"]
                               and digest((RESULT / ARCHIVE).read_bytes()) == manifest["originalZipSha256"] == original["zipSha256"]
                               and manifest["splitSchematicSha256"] == original["schematicSha256"] and frozen["targetNet"] == "LED")}
    write, plan, query = (manifest[k] for k in ("write", "preview", "query"))
    req = manifest["applyRequest"]
    checks["savedReceipt"] = (write == manifest["persistentReceipt"] and write["state"] == "completed" and write["saved"] is True
                              and req == {**query, "requestId": write["requestId"], "baselineId": plan["baselineId"]})
    electrical, bindings, drawings, sch_drc = {}, {}, {}, {}
    drc, records, rats = {}, {}, {}
    for k in STAGES:
        stage, q, h = cold[k], cold[k]["binding"], host[k]
        pair = bindings[k] = review_links(h, q["pcb"], q["project"])
        if (pair["status"] != "paired" or pair["schematic"] != q["schematic"] or pair["pages"] != [q["page"]]
                or q["project"] != stage["tree"]["project"] or
                {"name": pair["boardName"], "pcb": q["pcb"], "schematic": q["schematic"]} not in stage["tree"]["boards"]):
            raise ValueError("Inconsistent Board membership for " + k)
        raw = stage["electrical"]
        data = electrical[k] = analyze(raw)
        drawing = drawings[k] = draw_signature(raw["sch"]["data"]["drawing"])
        if drawing["documentUuid"] != q["page"]:
            raise ValueError("Wrong page source UUID")
        if any(json.loads(doc)["projectId"] != q["project"] for doc in (raw["sch"]["data"]["netlist"], raw["pcb"]["netlist"])):
            raise ValueError("Netlist project binding mismatch")
        sch_drc[k] = normalized_sch_drc(stage)
        drc[k], records[k], rats[k] = drc_rows(h, q["pcb"]), fingerprints(h), h["rats"]
        checks[k + "Electrical"] = (data["uids"] == original["analysis"]["uids"] and
            data["pcbOnly"] == original["analysis"]["pcbOnly"] and data["groups"] == original["analysis"]["groups"] and
            data["pcbPhysicalPadNetMultisetEqualsUpstream"] and data["pcbLogicalNetsEqualUpstream"] and
            data["schematicVsUpstream"] == original["analysis"]["schematicVsUpstream"] and data["pcbPhysicalPads"] == 231)
    checks["independentColdReads"] = len({s["session"] for s in cold.values()} | {query["session"]}) == 5
    src, copy = bindings["source"], bindings["copy"]
    checks["boardCopy"] = (bindings["before"] == src and src["project"] == copy["project"] != bindings["original"]["project"]
        and len({src["pcb"], copy["pcb"], src["schematic"], copy["schematic"], *src["pages"], *copy["pages"]}) == 6
        and write["sourceBoardId"] == src["pcb"] and write["copyId"] == copy["pcb"] and
        receipt_matches(write["sourcePair"], src) and receipt_matches(write["copyPair"], copy))
    checks["drawingAndSchematicDrc"] = (len({d["drawingSha256"] for d in drawings.values()}) == 1
                                        and all(v == sch_drc["original"] for v in sch_drc.values()))
    checks["physicalContentsAfterCopy"] = (cold["before"]["electrical"]["pcb"]["data"] == cold["source"]["electrical"]["pcb"]["data"]
                                         == cold["copy"]["electrical"]["pcb"]["data"] == cold["original"]["electrical"]["pcb"]["data"])
    checks["netlistsAfterCopy"] = all(
        electrical_rows(access(cold["original"]["electrical"]))[fields] == electrical_rows(access(s["electrical"]))[fields]
        for s in cold.values() for access in (lambda raw: raw["sch"]["data"]["netlist"], lambda raw: raw["pcb"]["netlist"])
        for fields in ("refs", "pins", "nativeIds"))
    changes = {a + "To" + b.title(): compare_drc(drc[a], drc[b]) for a, b in
               (("original", "before"), ("before", "source"), ("source", "copy"), ("original", "copy"))}
    checks["sourceKept"] = (records["before"] == records["source"] and not changes["beforeToSource"]["added"]
                            and not changes["beforeToSource"]["removed"])
    added = records["copy"].keys() - records["source"].keys()
    new = [line for line in host["copy"]["lines"] if ("LINE", line["id"]) in added]
    checks["oneNewCopperRecord"] = (len(added) == len(new) == 1 and all(records["copy"].get(k) == v for k, v in records["source"].items())
                                    and target_line(new[0], segment))
    lines = {k: Counter(map(line_geometry, v["lines"])) for k, v in host.items()}
    original_line, = [line for line in host["original"]["lines"] if target_line(line, segment)]
    checks["unchangedOtherCopper"] = ((lines["original"] - lines["before"]) == Counter([line_geometry(original_line)])
        and not lines["before"] - lines["original"] and lines["before"] == lines["source"] and
        not lines["source"] - lines["copy"] and (lines["copy"] - lines["source"]) == Counter(map(line_geometry, new))
        and len({v["ruleHash"] for v in host.values()}) == 1)
    gaps = {k: [r for r in rs if r["net"] == "LED"] for k, rs in rats.items()}
    gap, = gaps["before"]
    ids = sorted([gap["startId"], gap["endId"]])
    checks["planFromMaskedAnchors"] = (query["boardId"] == src["pcb"] and query["nets"] == ["LED"] and
        plan["status"] == "planned" and plan["boardId"] == src["pcb"] and plan["net"] == "LED" and
        query["copyScope"] == plan["copyScope"] == write["copyScope"] == "board-with-schematic" and
        sorted(plan["endpointIds"]) == ids and len(plan["points"]) == 2 and ends(*map(point, plan["points"]), segment)
        and len(write["segments"]) == len(new) == 1 and new[0]["id"] == write["segments"][0]["id"])
    other = {k: ratline_multiset([r for r in v if r["net"] != "LED"]) for k, v in rats.items()}
    checks["ratlines"] = (all(v["ratlineCalculation"] == "active" for v in host.values()) and len(gaps["source"]) == 1
        and not gaps["original"] and not gaps["copy"] and all(v == other["original"] for v in other.values()))
    delta = changes["sourceToCopy"]
    checks["drcDelta"] = (not delta["added"] and len(delta["removed"]) == 2 and all(
        r["count"] == 1 and r["record"]["kind"] == "No Connection" and r["record"]["rule"] == "Common" and
        len(r["record"]["objects"]) == 1 and r["record"]["objects"][0][0] == "Track" for r in delta["removed"]) and
        sorted(r["record"]["objects"][0][1] for r in delta["removed"]) == ids and
        not changes["originalToCopy"]["added"] and not changes["originalToCopy"]["removed"])
    deltas = {}
    if len(new) == 1:
        old_ends, new_ends = sorted([original_line["a"], original_line["b"]]), sorted([new[0]["a"], new[0]["b"]])
        deltas = {"maxAxisMil": max(abs(x-y) for a,b in zip(old_ends,new_ends) for x,y in zip(a,b)),
                  "absoluteWidthMil": abs(original_line["width"]-new[0]["width"])}
    return {"checks": checks, "verified": all(checks.values()), "binding": bindings, "addedCopper": new,
            "originalLine": original_line, "newCopperReadbackDifferences": deltas,
            "anchors": ids, "counts": {k: {"nativeRecords": len(records[k]), "rats": len(rats[k]), "ledRats": len(gaps[k]),
            "physicalPads": electrical[k]["pcbPhysicalPads"], "commonUids": len(electrical[k]["uids"]),
            "schematicEndpoints": electrical[k]["schematicVsUpstream"]["commonPins"], "pageDrawing": drawings[k],
            "schDrcRecords": electrical[k]["schematicDrcRecords"], "pcbDrc": summarize_drc(drc[k])} for k in STAGES},
            "pcbDrcChanges": changes}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=TRIAL)
    result = review(parser.parse_args().folder)
    print(json.dumps(result, ensure_ascii=True, indent=2))
    raise SystemExit(0 if result["verified"] else 1)
