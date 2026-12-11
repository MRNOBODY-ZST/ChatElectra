"""Replay only a two-net, top-layer polygon-isolation projection on frozen native captures."""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from review_qwiic_pair_rule import projection, review


class QwiicNetPair(unittest.TestCase):
    root = Path(__file__).parent / "rule-regression"
    scoped = root / "qwiic-top-pair-rule"
    baseline = root / "qwiic-top-pour"

    def test_projected_and_unprojected_controls_remain_distinct(self):
        actual = json.loads(json.dumps(review(self.scoped, self.baseline)))
        self.assertEqual(actual, json.loads((self.scoped / "review.json").read_bytes()))
        self.assertTrue(actual["qualifiesAsSourceClearanceRepair"])
        self.assertFalse(
            json.loads((self.baseline / "review.json").read_bytes())["qualifiesAsSourceClearanceRepair"]
        )
        self.assertEqual(actual["arms"]["masked"]["clearance"]["upperNm"], 0)
        for arm in ("original", "prospective"):
            self.assertGreater(actual["arms"][arm]["clearance"]["lowerMil"], 10)

    def test_changed_second_layer_or_unrelated_net_is_detected(self):
        initial = json.loads((self.scoped / "original/saved-config.json").read_bytes())
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory)
            (p / "original").mkdir()
            (p / "original/before-config.json").write_bytes(
                (self.scoped / "original/before-config.json").read_bytes()
            )
            for field in ("layer", "net"):
                with self.subTest(field=field):
                    saved = deepcopy(initial)
                    if field == "layer":
                        saved["rules"]["Spacing"]["Safe Spacing"]["Qwiic_GND_ENCODER_A_top"]["tables"]["2"][
                            "content"
                        ][7][0] = 0.254
                    else:
                        saved["pairs"]["Safe Spacing"][0]["net2"]["name"] = "ENCODER_B"
                    (p / "original/saved-config.json").write_text(json.dumps(saved), encoding="utf8")
                    with self.assertRaises(ValueError):
                        projection(p, "original", {})
