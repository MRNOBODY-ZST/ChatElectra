import json
from pathlib import Path
import unittest

from decoupling import review


CASE = Path(__file__).resolve().parents[1] / "tests/cases/mcu-2l"


class Decoupling(unittest.TestCase):
    def setUp(self):
        self.snapshot = json.loads((CASE / "decoupling/snapshot.json").read_bytes())
        self.pins = json.loads((CASE / "decoupling-pins.json").read_bytes())

    def run_review(self):
        return review(
            self.snapshot,
            self.pins,
            self.snapshot["boardId"],
            self.snapshot["revision"],
        )

    def test_persisted_paths_match_native_witness(self):
        expected = json.loads((CASE / "decoupling/review.json").read_bytes())
        self.assertEqual(self.run_review(), expected)
        with self.assertRaisesRegex(ValueError, "revision"):
            review(self.snapshot, self.pins, self.snapshot["boardId"], "different")

    def test_missing_supply_copper_is_unknown(self):
        supply = self.run_review()["capacitors"][0]["branches"]["supply"]
        self.assertTrue(supply["lineIds"])
        self.snapshot["objects"] = [
            o
            for o in self.snapshot["objects"]
            if o["type"] != "Line" or o["net"] != "VCC"
        ]
        result = self.run_review()["capacitors"][0]["branches"]
        self.assertEqual(result["supply"]["status"], "unknown")
        self.assertEqual(result["return"]["status"], "observed")

    def test_wrong_pin_and_unmodeled_pad(self):
        cap = next(
            o
            for o in self.snapshot["objects"]
            if o.get("designator") == "C1" and o["net"] == "VCC"
        )
        cap["detail"]["shape"] = ["POLYGON"]
        self.assertEqual(
            self.run_review()["capacitors"][0]["branches"]["supply"]["status"],
            "unknown",
        )
        self.pins["capacitors"][0]["supply"]["icPin"] = "999"
        with self.assertRaisesRegex(ValueError, "999"):
            self.run_review()
