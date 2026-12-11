"""Replay all three real boards; a closed ratline must not turn 6.1 mil into a ten-mil pass."""
import json
from pathlib import Path
import unittest

from review_qwiic_top_gap import compare


class QwiicTopGap(unittest.TestCase):
    def test_frozen_artifacts_show_a_connected_but_under_clearance_copy(self):
        path = Path(__file__).parent / "rule-regression/qwiic-top-pour"
        actual = json.loads(json.dumps(compare(path)))
        self.assertEqual(actual, json.loads((path/"review.json").read_bytes()))
        self.assertFalse(actual["qualifiesAsSourceClearanceRepair"])
        controls = actual["arms"]
        self.assertEqual(controls["masked"]["clearance"]["upperNm"], 0)
        for name in ("original","prospective"):
            self.assertLess(controls[name]["clearance"]["upperNm"], 254000)
            self.assertGreater(controls[name]["clearance"]["lowerNm"], 150000)
        self.assertEqual(controls["prospective"]["ratlinesByNet"], {"GND":7})
        self.assertEqual(actual["copyDrcDeltaToSource"]["added"], [])
