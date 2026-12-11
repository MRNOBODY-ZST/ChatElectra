"""Independent positive and falsification cases for the paired TinyFPGA LED trial."""
import copy
import json
import unittest

from tinyfpga_pair_acceptance import EMPTY_DRAWING, PREFLIGHT, review


FROZEN = next(b for b in json.loads(PREFLIGHT.read_bytes())["boards"] if b["id"] == "tinyfpga-bx")
REF = FROZEN["targetCopperDiff"]["removedGeometryMil"][0]
SHA = "a" * 64


def pair(pcb):
    return {"projectId": "project", "boardName": pcb, "pcbId": pcb,
            "schematicId": pcb+"-sch", "pageIds": [pcb+"-page"]}


def page(pcb):
    uid = pcb+"-page"
    return {"name": "P1", "uuid": uid, "documentUuid": uid, "docType": "SCH_PAGE", "drawingRecords": 0,
            "drawingKinds": {}, "drawingSha256": EMPTY_DRAWING,
            "electrical": {"status": "observed-empty-components", "components": 0, "pins": 0,
                           "returnedNetlistSha256": SHA}}


def trace(uid, a, b):
    return {"id": uid, "net": "LED", "layer": 1, "width": REF[3], "locked": False, "a": a, "b": b}


def object_key(kind, uid):
    return json.dumps({"type": kind, "id": uid})


def evidence():
    _, start, end, _ = REF
    a, b = (dict(zip(("x", "y"), p)) for p in (start, end))
    target = {"net": "LED", "startId": "a", "endId": "b", "start": a, "end": b, "primitiveId": "rat-ab"}
    other = {**target, "net": "+3V3", "startId": "x", "endId": "y", "primitiveId": "rat-xy"}
    errors = [{"kind": "Netlist Error", "rule": "Import Changes", "objects": [["Schematic Netlist", ""]],
               "layers": [], "position": {"x": 0, "y": 0}}]
    opens = [{"kind": "No Connection", "rule": "Common", "objects": [["Track", uid]], "layers": [1],
              "position": p} for uid, p in (("a", a), ("b", b))]
    plan = {"boardId": "src", "copyScope": "board-with-schematic", "status": "planned", "baselineId": SHA,
            "layer": 1, "net": "LED", "widthMil": REF[3], "points": [a, b], "endpointIds": ["a", "b"]}
    write = {"sourceBoardId": "src", "copyId": "cop", "requestId": "request", "saved": True, "state": "completed",
             "layer": 1, "net": "LED", "widthMil": REF[3], "copyScope": "board-with-schematic", "copyBoardName": "cop",
             "sourcePair": pair("src"), "copyPair": pair("cop"), "segments": [{"id": "repair", "start": a, "end": b}]}
    query = {"boardId": "src", "nets": ["LED"], "layer": 1, "session": "session", "copyScope": "board-with-schematic"}
    report = {"sourceSha256": FROZEN["sourceSha256"], "maskedSha256": FROZEN["maskedSha256"],
              "query": query, "preview": plan, "write": write, "originalSchematicImported": False,
              "persistentReceiptMatches": True}
    for stage, pcb, owners in (("original", "orig", ["orig"]), ("before", "src", ["src"]),
                               ("source", "src", ["src", "cop"]), ("copy", "cop", ["src", "cop"])):
        open_gap = stage in ("before", "source")
        anchors = [trace("a", start, [0, 0]), trace("b", [1, 1], end)]
        for i in range(2, FROZEN["masked"]["nativeCounts"]["targetLines"]):
            anchors.append(trace("c"+str(i), [i, 7], [i+1, 8]))
        if stage == "original":
            anchors[0]["id"] = "original-anchor-a"
            anchors[1]["id"] = "original-anchor-b"
        lines = anchors if open_gap else [*anchors, trace("design" if stage == "original" else "repair", end, start)]
        hashes = {object_key("LINE", r["id"]): SHA for r in lines}
        hashes[object_key("VIA", "protect")] = SHA
        links = {"pcb": pcb, "project": "project", "parentBoardName": pcb,
                 "boards": [{"name": p, "pcb": p, "schematic": p+"-sch", "project": "project"} for p in owners],
                 "schematics": [{"uuid": p+"-sch", "parentBoardName": p, "project": "project",
                                 "pages": [{"uuid": p+"-page", "parentSchematicUuid": p+"-sch"}]} for p in owners]}
        report[stage] = {"boardId": pcb, "projectLinks": links, "ruleHash": SHA, "recordHashes": hashes,
                         "lines": lines, "ratlineCalculation": "active", "rats": [other, target] if open_gap else [other],
                         "drc": [*errors, *opens] if open_gap else list(errors)}
        report[stage+"Pages"] = [page(pcb)]
    return copy.deepcopy(report)


class PairedAcceptance(unittest.TestCase):
    def test_repaired_segment_independent_ids_and_empty_sheet(self):
        report = evidence()
        result = review(report, REF)
        self.assertTrue(result["accepted"], result)
        self.assertEqual(result["pageScope"], "adapter-page-content-preserved")
        self.assertEqual(result["upstreamElectricalFidelity"], "unverified")
        self.assertEqual(result["adapterElectrical"]["copy"], "observed-empty-template-netlist")
        self.assertEqual(result["drc"]["stages"]["copy"]["importChanges"], 1)
        self.assertEqual(result["ratlines"]["copy"], {"all": 1, "target": 0})

    def test_partial_or_self_asserted_success(self):
        report = evidence()
        del report["source"]
        report.update(status="passed", acceptance={"accepted": True})
        self.assertFalse(review(report, REF)["accepted"])

    def test_board_identity_geometry_and_protected_data(self):
        cases = [
            lambda r: r["copy"]["recordHashes"].update({object_key("VIA", "protect"): "b"*64}),
            lambda r: r["copy"]["lines"][-1].update(net="LED2"),
            lambda r: r["preview"].update(widthMil=REF[3]*2),
            lambda r: r["write"]["segments"][0].update(id="a"),
            lambda r: r["write"].update(copyScope="pcb-only"),
            lambda r: r["write"]["copyPair"].update(pageIds=["src-page"]),
            lambda r: r["source"]["projectLinks"]["boards"].pop(),
            lambda r: r["source"].update(ratlineCalculation="inactive"),
            lambda r: r["copy"]["rats"].pop(),
            lambda r: r["original"]["lines"].pop(),
            lambda r: r["copy"].update(ruleHash="b"*64),
            lambda r: r.update(sourceSha256=SHA),
            lambda r: r.update(originalSchematicImported=True),
            lambda r: r["write"]["copyPair"].update(pageParents={"cop-page": "src-sch"}),
        ]
        for i, change in enumerate(cases):
            with self.subTest(case=i):
                report = evidence()
                change(report)
                self.assertFalse(review(report, REF)["accepted"])

    def test_duplicate_or_suppressed_drc(self):
        for rows in ([], [*evidence()["copy"]["drc"], *evidence()["copy"]["drc"]]):
            report = evidence()
            report["copy"]["drc"] = rows
            self.assertFalse(review(report, REF)["accepted"])
        report = evidence()
        for stage in ("source", "before"):
            report[stage]["drc"][-1] = report[stage]["drc"][-2]
        self.assertFalse(review(report, REF)["checks"]["targetDrcDelta"])

    def test_reversed_ratline_preserves_anchor_positions(self):
        report = evidence()
        rat = report["source"]["rats"][1] = copy.deepcopy(report["source"]["rats"][1])
        for left, right in (("start", "end"), ("startId", "endId")):
            rat[left], rat[right] = rat[right], rat[left]
        report["preview"]["endpointIds"].reverse()
        report["preview"]["points"].reverse()
        self.assertTrue(review(report, REF)["accepted"])
        rat["start"], rat["end"] = rat["end"], rat["start"]
        self.assertFalse(review(report, REF)["checks"]["ratlines"])

    def test_persistent_receipt_provenance_and_unavailable_netlists(self):
        report = evidence()
        report["persistentReceipt"] = copy.deepcopy(report["write"])
        report["applyRequest"] = {**report["query"], "requestId": report["write"]["requestId"],
                                  "baselineId": report["preview"]["baselineId"]}
        for k in ("originalPages", "beforePages", "sourcePages", "copyPages"):
            report[k][0]["electrical"] = {"status": "no-netlist-returned"}
        result = review(report, REF)
        self.assertTrue(result["accepted"], result)
        self.assertEqual(result["adapterElectrical"]["copy"], "electrical-unavailable")
        self.assertEqual(result["persistentReceiptEvidence"], "matched-full-readback")
        report["persistentReceipt"]["requestId"] = "other"
        self.assertFalse(review(report, REF)["accepted"])

    def test_frame_drawing_and_electrical_evidence(self):
        report = evidence()
        for k in ("originalPages", "beforePages", "sourcePages", "copyPages"):
            report[k][0].update(drawingRecords=34, drawingKinds={"CANVAS": 1, "COMPONENT": 1, "ATTR": 32},
                                drawingSha256=SHA)
        self.assertTrue(review(report, REF)["accepted"])
        for field, value in (("documentUuid", "different"), ("drawingSha256", "c"*64),
                             ("drawingRecords", 35), ("electrical", {"status": "no-netlist-returned"})):
            with self.subTest(field=field):
                changed = copy.deepcopy(report)
                changed["copyPages"][0][field] = value
                self.assertFalse(review(changed, REF)["accepted"])


if __name__ == "__main__":
    unittest.main()
