from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"evaluation"))
from drill_match import compare_holes


def hole(uid, point, diameter=.6, plating="PTH", end=None):
    row = {"id": uid, "pointMm": point, "diameterMm": diameter, "plating": plating}
    if end is not None:
        row["endMm"] = end
    return row


class DrillMatch(unittest.TestCase):
    def test_axis_bounds_are_inclusive_slot_is_undirected_and_rotation_on_round_is_irrelevant(self):
        a = [hole("v1", [1,2]), hole("slot", [2,5], .6, "NPTH", [1,7])]
        b = [hole("s", [1.001,7.001], .601, "NPTH", [2,5]), hole("V22", [.999,2.001], .599)]
        b[1]["padAngleDeg"] = 270
        value = compare_holes(a, b, .001, .001)
        self.assertEqual(value["status"], "matched", value)
        self.assertEqual((value["matchedCount"], value["observedCount"], value["expectedCount"]), (2,2,2))
        m = {r["expectedId"]:r for r in value["matches"]}
        self.assertEqual((m["slot"]["observedId"], m["slot"]["reversedSlot"]), ("s", True))
        self.assertEqual(m["slot"]["endpointDeltasMm"], [[0,0],[.001,.001]])
        self.assertEqual((m["v1"]["diameterDeltaMm"], m["v1"]["maxCoordinateDeltaMm"]), (.001,.001))

    def test_coincident_records_with_distinct_ids_keep_multiplicity_and_never_match(self):
        for b in ([hole("x",[1,2]),hole("y",[1,2])], [hole("x",[1,2])], []):
            a = [hole("a",[1,2]), hole("b",[1,2])]
            r = compare_holes(a,b,0,0)
            self.assertEqual(r["status"], "discrepancies")
            self.assertEqual(r["matchedCount"], 0)
            self.assertEqual(r["duplicateGroups"][0]["ids"], ["a","b"])
            self.assertEqual(r["ambiguousGroups"][0]["expectedIds"], ["a","b"])
            self.assertEqual(r["ambiguousGroups"][0]["observedIds"], sorted(v["id"] for v in b))
        a = [hole("slot1",[1,2],end=[3,4]), hole("slot2",[3,4],.8,"NPTH",end=[1,2])]
        r = compare_holes(a,deepcopy(a),0,0)
        self.assertEqual(r["matchedCount"], 0)
        self.assertEqual(len(r["duplicateGroups"]), 2)

    def test_nonunique_tolerance_graph_has_no_issuable_pairs(self):
        # A greedy traversal could select A→x then B→y. B and x also coincide
        # within tolerance, so this region cannot certify either pairing.
        a = [hole("A",[1,0]), hole("B",[2,0]), hole("outside",[30,30])]
        b = [hole("x",[1.3,0]), hole("y",[2.5,0]), hole("clear",[30,30])]
        r = compare_holes(a,b,.8,0)
        self.assertEqual(([v["expectedId"] for v in r["matches"]],r["matchedCount"]), (["outside"],1))
        self.assertEqual(r["ambiguousGroups"][0]["expectedIds"], ["A","B"])
        self.assertEqual(len(r["ambiguousGroups"][0]["eligiblePairs"]), 3)
        self.assertFalse(r["duplicateGroups"])

    def test_plating_and_diameter_conflicts_diagnosed_without_registration(self):
        a = [hole("pth",[1,1]), hole("slot",[0,0],end=[1,0])]
        b = [hole("wrong-tool",[1.001,1],.604,"NPTH"), hole("translated",[2,0],end=[3,0])]
        r = compare_holes(a,b,.001,.001)
        self.assertEqual(r["matchedCount"], 0)
        issues = {e["kind"]:e for e in r["discrepancies"]}
        conflict = issues["attribute-conflict"]
        self.assertEqual((conflict["expectedIds"],conflict["observedIds"]), (["pth"],["wrong-tool"]))
        delta = conflict["nearbyAttributeConflicts"][0]
        self.assertEqual(delta["fields"], ["plating","diameter"])
        self.assertEqual(delta["diameterDeltaMm"], .004)
        self.assertEqual(issues["extra"]["observedIds"], ["translated"])
        self.assertEqual(issues["missing"]["expectedIds"], ["slot"])

    def test_format_errors_are_distinct_from_physical_discrepancies(self):
        good = hole("one",[1,2])
        for bad in ([good,good], [hole("",[1,2])], [hole("n",[True,0])], [hole("n",[1,float("nan")])],
                    [hole("n",[1,2],0)], [hole("n",[1,2],end=[1,2])], [hole("n",[1,2],plating="unknown")]):
            self.assertEqual(compare_holes([good],bad,0,0)["status"], "invalid-input")
        for tol in (-1,True,float("inf")):
            self.assertEqual(compare_holes([],[],tol,0)["status"], "invalid-input")
        self.assertEqual(compare_holes([],[],0,0)["status"], "matched")
        self.assertEqual(compare_holes([good],[],0,0)["discrepancies"][0]["kind"], "missing")


if __name__ == "__main__":
    unittest.main()
