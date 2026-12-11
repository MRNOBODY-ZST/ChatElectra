"""Review the saved TinyFPGA LED repair against an independently frozen copper segment."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

from native_trial_review import as_multiset, fingerprints, within
from schematic_pair_review import compare_drc, drc_rows, named, need, review_links, summarize_drc


PREFLIGHT = Path(__file__).with_name("holdout-native-import.json")
STAGES = ("original", "before", "source", "copy")
TARGET = "LED"
EMPTY_DRAWING = hashlib.sha256(b"[]").hexdigest()


def digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def point(p):
    return [p["x"], p["y"]]


def near(a, b):
    return len(a) == len(b) == 2 and all(within(x, y) for x, y in zip(a, b))


def ends(a, b, reference):
    _, lo, hi, _ = reference
    return near(a, lo) and near(b, hi) or near(a, hi) and near(b, lo)


def target_line(line, reference):
    layer, _, _, width = reference
    return (line["net"] == TARGET and line["layer"] == layer and within(line["width"], width)
            and line["locked"] is False and ends(line["a"], line["b"], reference))


def line_geometry(line):
    # Independent imports can allocate different native IDs to identical lines.
    return (line["net"], line["layer"], line["width"], line["locked"], *sorted((tuple(line["a"]), tuple(line["b"]))))


def ratline_multiset(rows):
    canonical = []
    for row in rows:
        ends_by_id = sorted(([row[side+"Id"], row[side]] for side in ("start", "end")), key=lambda end: end[0])
        uid = row["primitiveId"]
        # LCEDA derives a ratline ID from its anchors. Reversing the presentation
        # retains its identity, the anchor-to-position association and its length.
        possible = {"rat"+ends_by_id[i][0]+ends_by_id[1-i][0] for i in (0, 1)}
        tail = {k: v for k, v in row.items() if k not in ("primitiveId", "startId", "start", "endId", "end")}
        canonical.append([ends_by_id, None if uid in possible else uid, tail])
    return as_multiset(canonical)


def inventory_pages(pages, binding):
    indexed = {}
    for page in pages:
        uid = page["uuid"]
        need(named(uid) and uid == page["documentUuid"] and uid not in indexed
             and page["docType"] == "SCH_PAGE" and named(page["name"]), "invalid schematic page identity")
        count, kinds, electrical = (page[k] for k in ("drawingRecords", "drawingKinds", "electrical"))
        need(type(count) is int and count >= 0 and isinstance(kinds, dict)
             and all(named(k) and type(v) is int and v > 0 for k, v in kinds.items())
             and sum(kinds.values()) == count and digest(page["drawingSha256"])
             and (count == 0) == (page["drawingSha256"] == EMPTY_DRAWING), "invalid drawing evidence")
        status = electrical["status"]
        if status == "observed-empty-components":
            need(all(type(electrical[k]) is int and electrical[k] == 0 for k in ("components", "pins")),
                 "invalid empty component inventory")
        elif status == "observed":
            need(type(electrical["components"]) is int and electrical["components"] > 0
                 and type(electrical["pins"]) is int and electrical["pins"] >= 0
                 and all(digest(electrical[k]) for k in ("canonicalNetlistSha256", "componentAndPinSha256")),
                 "invalid component inventory")
        else:
            need(status in ("no-netlist-returned", "unrecognized-netlist", "ambiguous-netlist-output",
                            "unrecognized-component", "unrecognized-pin"), "unknown netlist observation")
        need(status == "no-netlist-returned" or digest(electrical["returnedNetlistSha256"]),
             "missing returned netlist digest")
        indexed[uid] = {k: page[k] for k in ("name", "drawingRecords", "drawingKinds", "drawingSha256", "electrical")}
    need(sorted(indexed) == binding["pages"], "page evidence differs from reopened Board tree")
    return indexed


def receipt_matches(receipt, pair):
    if "pageParents" in receipt:
        parents = receipt["pageParents"]
        if isinstance(parents, list):
            observed = sorted((p["uuid"], p["parentSchematicUuid"]) for p in parents)
        elif isinstance(parents, dict):
            observed = sorted(parents.items())
        else:
            return False
        if observed != [(p, pair["schematic"]) for p in pair["pages"]]:
            return False
    return ((receipt["projectId"], receipt["boardName"], receipt["pcbId"], receipt["schematicId"]) ==
            (pair["project"], pair["boardName"], pair["pcb"], pair["schematic"])
            and isinstance(receipt["pageIds"], list) and sorted(receipt["pageIds"]) == pair["pages"])


def review(report, reference):
    checks = {}
    result = {"status": "incomplete", "accepted": False, "checks": checks,
              "upstreamElectricalFidelity": "unverified"}
    try:
        frozen = next(b for b in json.loads(PREFLIGHT.read_bytes())["boards"] if b["id"] == "tinyfpga-bx")
        checks["frozenInputs"] = (report["sourceSha256"] == frozen["sourceSha256"]
                                  and report["maskedSha256"] == frozen["maskedSha256"]
                                  and report["originalSchematicImported"] is False
                                  and frozen["targetNet"] == TARGET
                                  and [reference] == frozen["targetCopperDiff"]["removedGeometryMil"])
        hosts = {k: report[k] for k in STAGES}
        full, before, source, copy = (hosts[k] for k in STAGES)
        records = {k: fingerprints(s) for k, s in hosts.items()}
        pairs = {k: review_links(h, h["boardId"], h["projectLinks"]["project"]) for k, h in hosts.items()}
        result["pairing"] = pairs
        need(all(p["status"] == "paired" for p in pairs.values()), "incomplete Board to schematic pairing")
        plan, write = report["preview"], report["write"]
        query = report["query"]
        checks["previewScope"] = (named(query["session"]) and query["boardId"] == plan["boardId"]
                                  and query["nets"] == [TARGET] and query["layer"] == plan["layer"]
                                  and query["copyScope"] == plan["copyScope"] == "board-with-schematic")
        # Older persisted trials store only the runner's comparison flag.
        checks["storedReceiptComparison"] = report["persistentReceiptMatches"] is True
        result["persistentReceiptEvidence"] = "runner-comparison-only"
        if "applyRequest" in report or "persistentReceipt" in report:
            request = report["applyRequest"]
            checks["requestAndPersistedReceipt"] = (request == {**query, "requestId": write["requestId"],
                                                               "baselineId": plan["baselineId"]}
                                                    and report["persistentReceipt"] == write)
            result["persistentReceiptEvidence"] = ("matched-full-readback" if checks["requestAndPersistedReceipt"]
                                                   else "conflicting-readback")
        a, b = pairs["source"], pairs["copy"]
        ids = [v for p in (a, b) for v in (p["pcb"], p["schematic"], *p["pages"])]
        checks["pairedWrite"] = (a == pairs["before"] and a["project"] == b["project"]
                                 and a["boardName"] != b["boardName"] and len(set(ids)) == len(ids)
                                 and write["state"] == "completed" and write["saved"] is True
                                 and write["copyScope"] == plan["copyScope"] == "board-with-schematic"
                                 and named(write["requestId"]) and write["sourceBoardId"] == a["pcb"] == plan["boardId"]
                                 and write["copyId"] == b["pcb"] and write["copyBoardName"] == b["boardName"]
                                 and receipt_matches(write["sourcePair"], a) and receipt_matches(write["copyPair"], b))
        # Bind both Boards in each independently reopened tree after the write.
        checks["sharedReopenedTree"] = all(
            review_links({"boardId": p["pcb"], "projectLinks": {**h["projectLinks"], "pcb": p["pcb"],
                          "parentBoardName": p["boardName"]}}, p["pcb"], p["project"]) == p
            for h in (source, copy) for p in (a, b))
        pages = {k: inventory_pages(report[k+"Pages"], pairs[k]) for k in STAGES if k != "original" or "originalPages" in report}
        checks["sourcePages"] = pages["before"] == pages["source"]
        checks["copiedPages"] = as_multiset(list(pages["source"].values())) == as_multiset(list(pages["copy"].values()))
        result["pages"] = pages
        if "original" in pages:
            # The two independent imports create fresh frame IDs and document hashes.
            def page_structure(observations):
                return as_multiset([[p["name"], p["drawingRecords"], p["drawingKinds"],
                                     p["electrical"]["status"], p["electrical"].get("components"),
                                     p["electrical"].get("pins")] for p in observations.values()])
            checks["originalAdapterPageStructure"] = page_structure(pages["original"]) == page_structure(pages["before"])
        result["adapterElectrical"] = {}
        for k, observations in pages.items():
            statuses = {p["electrical"]["status"] for p in observations.values()}
            result["adapterElectrical"][k] = (
                "observed-empty-template-netlist" if statuses == {"observed-empty-components"} else
                "observed-component-inventory" if statuses <= {"observed", "observed-empty-components"} else
                "electrical-unavailable")
        checks["rules"] = digest(before["ruleHash"]) and all(h["ruleHash"] == before["ruleHash"] for h in hosts.values())
        checks["sourcePrimitives"] = (records["before"] == records["source"] and
                                      as_multiset(before["lines"]) == as_multiset(source["lines"]))
        checks["frozenTargetLineCount"] = all(sum(r["net"] == TARGET for r in h["lines"]) ==
            frozen[baseline]["nativeCounts"]["targetLines"] for h, baseline in ((full, "original"), (before, "masked")))
        originals = [r for r in full["lines"] if target_line(r, reference)]
        checks["originalToMaskCopper"] = (len(originals) == 1 and not any(target_line(r, reference) for r in before["lines"])
            and Counter(line_geometry(r) for r in full["lines"] if r not in originals) ==
                Counter(line_geometry(r) for r in before["lines"]))
        added = records["copy"].keys() - records["source"].keys()
        checks["protectedNativeRecords"] = (len(added) == 1 and all(k[0] == "LINE" for k in added)
                                           and all(records["copy"].get(k) == v for k, v in records["source"].items()))
        new = [r for r in copy["lines"] if ("LINE", r["id"]) in added]
        kept = [r for r in copy["lines"] if ("LINE", r["id"]) not in added]
        checks["reopenedCopper"] = (len(new) == 1 and target_line(new[0], reference)
                                    and as_multiset(kept) == as_multiset(source["lines"]))
        result["nativeRecords"] = {k: len(v) for k, v in records.items()}
        result["addedCopper"] = new
        segments = write["segments"]
        checks["writtenCopper"] = (write["layer"] == plan["layer"] == reference[0]
                                   and write["net"] == plan["net"] == TARGET
                                   and within(write["widthMil"], reference[3]) and within(plan["widthMil"], reference[3])
                                   and plan["status"] == "planned" and digest(plan["baselineId"])
                                   and len(plan["points"]) == 2 and ends(*(point(p) for p in plan["points"]), reference)
                                   and len(segments) == len(new) == 1 and segments[0]["id"] == new[0]["id"]
                                   and ends(point(segments[0]["start"]), point(segments[0]["end"]), reference))

        rats = {k: h["rats"] for k, h in hosts.items()}
        need(all(isinstance(rs, list) for rs in rats.values()), "incomplete ratline inventories")
        on_net = {k: [r for r in rs if r["net"] == TARGET] for k, rs in rats.items()}
        unrelated = {k: ratline_multiset([r for r in rs if r["net"] != TARGET]) for k, rs in rats.items()}
        checks["ratlines"] = (all(h["ratlineCalculation"] == "active" for h in hosts.values())
                              and len(on_net["before"]) == 1 and not on_net["original"] and not on_net["copy"]
                              and ratline_multiset(rats["before"]) == ratline_multiset(rats["source"])
                              and all(rs == unrelated["before"] for rs in unrelated.values()))
        result["ratlines"] = {k: {"all": len(rs), "target": len(on_net[k])} for k, rs in rats.items()}
        need(len(on_net["before"]) == 1, "missing unique target ratline")
        gap = on_net["before"][0]
        anchors = [gap["startId"], gap["endId"]]
        points = [point(gap[k]) for k in ("start", "end")]
        checks["observedTraceEnds"] = (sorted(anchors) == sorted(plan["endpointIds"]) and all(named(u) for u in anchors)
                                      and len(set(anchors)) == 2 and ends(*points, reference)
                                      and all(any(r["id"] == uid and r["net"] == TARGET and r["layer"] == reference[0]
                                          and within(r["width"], reference[3]) and any(near(p, r[k]) for k in ("a", "b"))
                                          for r in source["lines"]) for uid, p in zip(anchors, points)))
        drc = {k: drc_rows(h, h["boardId"]) for k, h in hosts.items()}
        for rows in drc.values():
            for row in rows:
                need(isinstance(row["layers"], list) and all(type(lid) is int for lid in row["layers"])
                     and isinstance(row["objects"], list) and row["objects"] and all(
                         isinstance(o, list) and len(o) == 2 and named(o[0]) and isinstance(o[1], str) for o in row["objects"])
                     and all(within(n, n) for n in point(row["position"])), "incomplete DRC record")
        changes = {k+"To"+v.title(): compare_drc(drc[k], drc[v]) for k, v in
                   (("original", "before"), ("before", "source"), ("source", "copy"), ("original", "copy"))}
        result["drc"] = {"stages": {k: summarize_drc(rows) for k, rows in drc.items()}, "changes": changes}
        delta = changes["sourceToCopy"]
        checks["sourceDrc"] = not any(changes["beforeToSource"][k] for k in ("added", "removed"))
        # The frozen original is the control for the whole DRC list, including Import Changes.
        checks["restoredDrc"] = not any(changes["originalToCopy"][k] for k in ("added", "removed"))
        checks["targetDrcDelta"] = not delta["added"] and len(delta["removed"]) == 2 and all(
            (r["record"]["kind"], r["record"]["rule"]) == ("No Connection", "Common") and
            r["count"] == 1 and r["record"]["layers"] == [reference[0]] and len(r["record"]["objects"]) == 1 and
            r["record"]["objects"][0][0] == "Track" for r in delta["removed"]) and set(anchors) == {
                r["record"]["objects"][0][1] for r in delta["removed"]}
        result["pageScope"] = ("adapter-page-content-preserved" if checks["sourcePages"] and checks["copiedPages"]
                               else "adapter-page-content-unverified")
        result["accepted"] = all(checks.values())
        result["status"] = "passed" if result["accepted"] else "failed-verification"
    except (AttributeError, IndexError, KeyError, OSError, StopIteration, TypeError, ValueError) as exc:
        result["reason"] = str(exc)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    frozen = next(b for b in json.loads(PREFLIGHT.read_bytes())["boards"] if b["id"] == "tinyfpga-bx")
    result = review(json.loads(args.report.read_bytes()), frozen["targetCopperDiff"]["removedGeometryMil"][0])
    print(json.dumps(result, indent=2))
    return int(not result["accepted"])


if __name__ == "__main__":
    raise SystemExit(main())
