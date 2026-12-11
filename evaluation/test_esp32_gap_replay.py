import json
from pathlib import Path
import unittest

from preview_gap_pour import preview_gap


CAPTURE = Path(__file__).parent / "rule-regression/esp32-poe-r1-calibrated/manufacturing/gap"
IDENTITY = {
    "board_id": "52caa9452ee66dee",
    "design_sha256": "327fd54b9a0c6df42b0358f7b2f64df5b49d9c06a6597419064e729d2f2ed86f",
    "net": "/ESP_EN",
    "start_id": "ie1509",
    "end_id": "ie1506",
    "pour_net": "GND",
}


class Esp32GapReplay(unittest.TestCase):
    def test_three_pours_bound_geometry_with_unresolved_rule(self):
        receipt = json.loads((CAPTURE / "report.json").read_text(encoding="utf-8"))
        result = preview_gap(CAPTURE / "plots", **IDENTITY, additional_pour_nets=["Earth", "Net-(C2-Pad2)"])
        self.assertEqual(json.loads(json.dumps(result)), receipt["measurement"])
        self.assertEqual(result["status"], "bounded")
        self.assertEqual(result["objectCounts"], {"region": 40})
        clearance = result["nativeCandidateClearance"]
        self.assertEqual((clearance["lowerNm"], clearance["upperNm"]), (431797, 431803))
        self.assertEqual(result["nominalRuleReview"]["status"], "unknown")
        self.assertEqual(result["nominalRuleReview"]["reason"], "regional-rule-applicability-unresolved")

    def test_export_cannot_attribute_distance_to_gnd_alone(self):
        self.assertEqual(preview_gap(CAPTURE / "plots", **IDENTITY),
                         {"status": "unknown", "reason": "gap-pour-scope-mismatch"})
