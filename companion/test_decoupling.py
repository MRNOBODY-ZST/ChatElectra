import json
from pathlib import Path
import unittest

from decoupling import Centerline, endpoint_contacts, review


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


class EndpointCopper(unittest.TestCase):
    def setUp(self):
        root = CASE.parents[2]
        self.board = json.loads((root / "evaluation/claude-mcu/540eb29-1e8057ab/output/source-snapshot.json").read_bytes())
        self.pins = json.loads((CASE / "decoupling-pins.json").read_bytes())

    def supply(self, enabled=True):
        result = review(self.board, self.pins, self.board["boardId"], self.board["revision"], endpoint_copper=enabled)
        return result["capacitors"][1]["branches"]["supply"]

    def test_full_source_c2_supply_has_one_finite_width_join(self):
        self.assertEqual(len(self.board["objects"]), 641)
        vias = [o for o in self.board["objects"] if o["type"] == "Via"]
        self.assertCountEqual([o["net"] for o in vias], ["VCC", "ISP_MOSI", "ISP_SCK", "RESET_N"])
        self.assertTrue(all((o["layer"], o["detail"]["viaType"], o["detail"]["diameterMil"],
                             o["detail"]["holeDiameterMil"]) == (12, 0, 24, 12) for o in vias))
        self.assertEqual(self.supply(enabled=False)["status"], "unknown")
        result = self.supply()
        self.assertEqual((result["status"], result["layer"], result["traceCenterlineMil"]), ("observed", 1, 304.6287))
        self.assertEqual((len(result["lineIds"]), result["noncoincidentContacts"], result["contactDistanceNm"]), (8, 1, 4.2426))
        contact = next(s for s in result["steps"] if s["kind"] == "endpoint-contact")
        self.assertEqual((contact["supportLineId"], contact["incomingLineId"]), ("371f85d5e4113ca4", "99ecba8ea62bf6af"))
        self.board["objects"] = [o for o in self.board["objects"] if o["type"] != "Via"]
        self.assertEqual(self.supply(), result)

    def test_missing_wrong_net_or_wrong_layer_copper_cannot_complete_the_branch(self):
        track = next(o for o in self.board["objects"] if o["id"] == "99ecba8ea62bf6af")
        for field, value in (("layer", 2), ("net", "GND"), ("type", "Arc")):
            with self.subTest(field=field):
                before = track[field]
                track[field] = value
                self.assertEqual(self.supply()["status"], "unknown")
                track[field] = before
        track["detail"]["widthMil"] = 0
        self.assertEqual(self.supply()["status"], "unknown")

    def test_nearness_alone_cannot_connect_lines(self):
        support = Centerline("a", (0, 0), (1000, 0), 100)
        for a, b in [((1001, 0), (2000, 0)), ((990, 51), (990, 501)), ((500, 1), (500, 1000))]:
            with self.subTest(a=a):
                self.assertEqual(list(endpoint_contacts([support, Centerline("b", a, b, 100)])), [])
        self.assertFalse(support.interior((999, 50)))  # edge-only
        inside = Centerline("b", (990, 1), (990, 1000), 100)
        self.assertEqual(len(list(endpoint_contacts([support, inside]))), 1)
