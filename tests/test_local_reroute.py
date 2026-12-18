"""Independent checks against the saved L2A copper, not just candidate counts."""

import unittest
from dataclasses import replace

from test_pcb_geometry import HAS_GEOMETRY, L2A

if HAS_GEOMETRY:
    from pcb_geometry import read_layout
    from route_audit import Pose, analyze
    from shapely.geometry import LineString


@unittest.skipUnless(HAS_GEOMETRY, "install shapely==2.1.2 for route audits")
class LocalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.board = read_layout(L2A)

    def review(self, helpers, poses=()):
        j = analyze(self.board, signals=["RX_L"], nets=["RX_L"], neighbors=helpers, poses=poses)
        self.assertEqual([n["net"] for n in j["networks"]], ["RX_L"])
        return j["networks"][0]["viaPairs"][0]

    def test_fixed_layout_vs_explicit_neighbor_and_mutual_clearance(self):
        self.assertFalse(self.review([])["alternatives"])
        r = self.review(["RXD"])
        self.assertEqual(r["status"], "conditional-candidate")
        self.assertEqual({tuple(t["order"]) for t in r["localTrials"]}, {("RXD", "RX_L"), ("RX_L", "RXD")})
        self.assertTrue(any(a["deltaMm"] < 0 for a in r["alternatives"]))
        self.assertTrue(
            any(all(not c["route"]["longCount"] for c in a["changes"]) for a in r["alternatives"])
        )
        for alt in r["alternatives"]:
            self.assertEqual(alt["viaDelta"], -2)
            self.assertEqual(alt["kind"], "with-neighbor")
            a, b = alt["changes"]
            self.assertEqual((a["net"], b["net"]), ("RX_L", "RXD"))
            removed = set(a["removeIds"] + b["removeIds"])
            self.assertEqual(removed, {"e" + str(k) for k in [*range(69, 76), *range(340, 348)]})
            wires = [LineString(x["route"]["pointsMil"]) for x in (a, b)]
            self.assertGreaterEqual(wires[0].distance(wires[1]), 7 + 4.0157)
            for w, x in zip(wires, (a, b)):
                self.assertEqual(x["route"]["widthMil"], 7)
                self.assertEqual(x["route"]["layer"], 1)
                for item in self.board.items:
                    if item.id not in removed and item.layer in (0, 1) and item.net != x["net"]:
                        min_gap = 4.0157 if item.kind == "line" else 6
                        self.assertGreaterEqual(w.distance(item.geom) - item.radius - 3.5, min_gap - 1e-7)
            self.assertAlmostEqual(alt["bottomDeltaMm"], -1.27)

    def test_component_is_fixed_until_named_and_bad_poses_are_rejected(self):
        original = self.board.by_id["LED3.2"].geom
        fixed = self.review(["$1N41"])
        self.assertFalse(fixed["alternatives"])
        candidates = [Pose.parse(t) for t in ["LED3,0,0,180", "LED3,0,150,90", "LED3,0,-67,0"]]
        review = self.review(["$1N41"], candidates)
        options = review["alternatives"]
        self.assertEqual({o["kind"] for o in options}, {"with-placement"})
        self.assertTrue(all(o["pose"]["angle"] == 180 for o in options))
        self.assertGreaterEqual(len(options), 1)
        self.assertLess(options[0]["deltaMm"], 0)
        self.assertIn("moved-pad-outside-board", {t["status"] for t in review["localTrials"]})
        self.assertTrue(any(t["status"].startswith("moved-pad-conflict") for t in review["localTrials"]))
        self.assertTrue(original.equals(self.board.by_id["LED3.2"].geom))
        self.assertAlmostEqual(original.centroid.x, 670.433)
        for text in ("LED3,0,0,30", "LED3,nan,1,180", "LED3,0,0,0"):
            with self.assertRaises(ValueError):
                Pose.parse(text)
        with self.assertRaises(ValueError):
            self.review([], candidates)

    def test_protected_unselected_and_locked_neighbors(self):
        for helper in ("USB_P", "+3V3", "GND", "unknown"):
            with self.assertRaises(ValueError):
                self.review([helper])
        locked = replace(
            self.board, items=[replace(i, locked=True) if i.id == "e343" else i for i in self.board.items]
        )
        result = analyze(locked, nets=["RX_L"], signals=["RX_L"], neighbors=["RXD"])
        self.assertFalse(result["networks"][0]["viaPairs"][0]["alternatives"])
        with self.assertRaises(ValueError):
            analyze(self.board, signals=["RX_L"], neighbors=["RXD"], special=["RXD"])
