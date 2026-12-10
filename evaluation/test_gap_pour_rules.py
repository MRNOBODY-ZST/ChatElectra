import json
from decimal import Decimal
from pathlib import Path
import unittest

from gap_pour_rules import review_rule_matrices, snapshot_digest
from preview_gap_pour import native_candidate_bounds


ROOT = Path(__file__).resolve().parent / "native-holdout/gap-pour-2"
CAPTURE = ROOT / "captures/f603685c2f7d4d979981b7043485e28d/native.json"


class GapPourRulesTest(unittest.TestCase):
    def setUp(self):
        self.native = json.loads(CAPTURE.read_bytes())
        self.snapshot = self.native["ruleSnapshot"]

    def reseal(self):
        digest = snapshot_digest(self.snapshot)
        for label in ("captureStart", "captureEnd"):
            self.native[label]["ruleSha256"] = digest

    def review(self, lower=202518, upper=202540):
        return review_rule_matrices(self.native, lower, upper)

    def test_registered_native_keygle_candidate(self):
        plotted = json.loads((ROOT / "report.json").read_bytes())["live"]
        bound = native_candidate_bounds(plotted)
        result = self.review(bound["lowerNm"], bound["upperNm"])
        self.assertEqual(result["status"], "meets-nominal-matrix")
        self.assertEqual(result["regionalAndManufacturingApplicability"], "not-certified")
        self.assertEqual({(r["net"], r["field"]) for r in result["matrices"]},
                         {(n, f) for n in ("KEY1", "GND", "VUSB") for f in ("Safe Spacing", "Copper Safe Spacing")})
        self.assertTrue(all(r["nativeUnit"] == "mm" and [(c["row"], c["column"]) for c in r["cells"]] == [(7, 0)]
                            for r in result["matrices"]))
        self.assertEqual(Decimal(result["thresholdNm"]), Decimal("199999.59999999997"))
        self.assertEqual(Decimal(result["lowerMarginNm"]), Decimal("2518.40000000003"))
        self.assertEqual(Decimal(result["upperMarginNm"]), Decimal("2540.40000000003"))

    def test_straddling_and_exact_boundaries(self):
        limit = Decimal("199999.59999999997")
        step = Decimal("0.00000000001")
        self.assertEqual(self.review(limit, limit)["status"], "meets-nominal-matrix")
        self.assertEqual(self.review(limit-step, limit)["status"], "indeterminate")
        self.assertEqual(self.review(limit-step, limit-step)["status"], "below-nominal-matrix")
        self.assertEqual(self.review(limit, limit-step)["status"], "unknown")

    def test_rules_changed_after_capture(self):
        self.snapshot["pairs"].clear()
        self.assertEqual(self.review()["reason"], "rule-snapshot-digest-mismatch")

    def test_wrong_window_and_unbound_snapshot(self):
        self.native["captureStart"]["tabId"] = ""
        self.assertEqual(self.review()["reason"], "unbound-rule-capture")
        del self.native["captureStart"]["ruleSha256"]
        self.assertEqual(self.review()["status"], "unknown")

    def test_changed_membership_or_reference_scope(self):
        self.snapshot["assignments"].append({"type": "netClass", "name": "Power", "sub": [{"name": "GND"}]})
        self.reseal()
        self.assertEqual(self.review()["reason"], "needs-one-direct-assignment:GND")
        self.native["additionalPourNets"] = []
        self.assertEqual(self.review()["status"], "unknown")

    def test_conflicting_assignment_and_layer_modes(self):
        rule = self.snapshot["rules"]["config"]["Spacing"]["Safe Spacing"]["Copper_copperRegion"]
        rule["tables"]["1"]["content"][7][0] = 0.3
        self.reseal()
        self.assertEqual(self.review()["reason"], "different-nominal-thresholds-need-per-net-review")
        rule["tables"]["2"] = rule["tables"]["1"]
        self.reseal()
        self.assertEqual(self.review()["reason"], "unverified-layer-table-mode:Copper_copperRegion")

    def test_unresolved_region_and_pairs(self):
        self.snapshot["pairs"]["Safe Spacing"] = [{"net": "KEY1"}]
        self.reseal()
        self.assertEqual(self.review()["reason"], "net-pair-rules-unresolved")
        self.native["nativeRecordTypes"].append("RULE_REGION")
        self.assertEqual(self.review()["reason"], "regional-rule-applicability-unresolved")
        self.native["nativeRecordTypes"] = []
        self.assertEqual(self.review()["reason"], "regional-rule-applicability-unresolved")


if __name__ == "__main__":
    unittest.main()
