from copy import deepcopy
import unittest

from tinyfpga_drc_pad_locations import compare_markers, signed_distance, stage_observation


def point(pin, x, y):
    return {"pin": pin, "pointMil": {"x": x, "y": y}}


class PadLocationWitness(unittest.TestCase):
    def setUp(self):
        self.markers = [point("1", 2, 2), point("2", 0, 10)]
        self.pads = {
            (ref, n): (shape, (x, y), 2)
            for ref, x in [("A", 0), ("B", 100)]
            for n, y, shape in [("1", 0, "rect"), ("2", 10, "circle")]
        }

    def test_corner_inside_square_but_outside_round_pad(self):
        self.assertEqual(signed_distance(self.markers[0]["pointMil"], self.pads["A", "1"]), 0)
        selected = compare_markers(self.markers, ["A", "B"], self.pads)
        self.assertEqual(selected["reference"], "A")
        self.pads["A", "1"] = ("circle", (0, 0), 2)
        self.assertIsNone(compare_markers(self.markers, ["A", "B"], self.pads)["reference"])

    def test_exact_boundary_and_two_different_pins_required(self):
        for samples in (
            [point("1", 0, 0), point("2", 0, 10)],
            [self.markers[0]] * 4,
            [self.markers[0], point("2", 100, 10)],
        ):
            self.assertIsNone(compare_markers(samples, ["A", "B"], self.pads)["reference"])

    def test_alternative_must_be_practically_excluded(self):
        for key, env in [(("B", "1"), None), (("B", "1"), self.pads["A", "1"])]:
            mutated = {**self.pads, key: env, ("B", "2"): self.pads["A", "2"]}
            self.assertIsNone(compare_markers(self.markers, ["A", "B"], mutated)["reference"])

    def test_does_not_use_positive_gap_drc_or_net_names_for_identity(self):
        rows = [
            {"componentId": "h", "padId": m["pin"], "pin": m["pin"], "nativeNet": "incorrect"}
            for m in self.markers
        ]
        inventory = {"owners": {"h": {"reference": None, "candidates": ["A", "B"]}}, "rows": rows}
        snap = {
            "drc": [
                {
                    "objects": [["Device", "j"], ["TH Pad", "h" + m["pin"]]],
                    "kind": "Other Spacing",
                    "rule": "otherClearance",
                    "layers": [2],
                    "position": m["pointMil"],
                    "minDistance": 0,
                }
                for m in self.markers
            ]
        }
        self.assertEqual(stage_observation(snap, inventory, self.pads)["h"]["reference"], "A")
        changed = deepcopy(snap)
        changed["drc"][1]["minDistance"] = 0.01
        self.assertIsNone(stage_observation(changed, inventory, self.pads)["h"]["reference"])
