import math
import unittest

from test_pcb_geometry import HAS_GEOMETRY, L2A
from test_route_audit import chain, layout, loop, pad

if HAS_GEOMETRY:
    from pcb_geometry import read_layout
    from route_audit import Budget, ViaSize, analyze
    from shapely.geometry import LineString, Point


@unittest.skipUnless(HAS_GEOMETRY, "install shapely==2.1.2 for route audits")
class BridgeTests(unittest.TestCase):
    def test_opt_in_only_and_excludes_protected_or_locked(self):
        board = layout(*loop(), pad("wall", 90, 0, "Q", 1, 18, 95))

        def first(**kw):
            return analyze(board, nets=["S"], **kw)["networks"][0]["branches"][0]

        self.assertNotIn("bridge", first(signals=["S"]))
        self.assertNotIn("bridge", first(bridge=ViaSize(10, 20), special=["S"]))
        self.assertNotIn("bridge", first(bridge=ViaSize(10, 20)))
        rows = loop()
        rows[2][2] = 1
        board = layout(*rows)
        self.assertNotIn("bridge", first(bridge=ViaSize(10, 20), signals=["S"]))
        for text in ("20,10", "20,20", "NaN,12", "-1,10", "10", "12,inf"):
            with self.assertRaises(ValueError):
                ViaSize.parse(text)

    def test_bottom_obstacle_also_blocks_jump_and_finite_budget(self):
        wall = chain("wall", [(90, -85), (90, 60)], net="Q")
        opposite = chain("wall2", [(90, -100), (90, 150)], net="P", layer=2)

        def trial(extra=(), states=12000):
            board = layout(*loop(), *wall, *extra)
            j = analyze(
                board, signals=["S"], nets=["S"], bridge=ViaSize(10, 20), budget=Budget(states=states)
            )
            return j["networks"][0]["branches"][0]["bridge"]

        self.assertIn("candidate", trial())
        self.assertNotIn("candidate", trial(opposite))
        self.assertEqual(trial(states=1)["status"], "budget-exhausted")

    def test_two_via_route_has_real_clearance_on_both_layers(self):
        b = read_layout(L2A)
        size = ViaSize.parse("12,20")
        j = analyze(b, nets=["RXD"], signals=["RXD"], bridge=size)
        row = max(j["networks"][0]["branches"], key=lambda p: p["lengthMm"])
        c = row["bridge"]["candidate"]
        self.assertEqual(c["viaDelta"], 2)
        self.assertGreater(c["savedMm"], 8)
        self.assertGreater(c["bottomDeltaMm"], 0)
        self.assertGreater(row["candidate"]["lengthMm"], c["lengthMm"])
        self.assertEqual(c["anchors"], [["U1.25"], ["U4.3"]])
        a, bottom, d = c["routes"]
        self.assertEqual([r["layer"] for r in c["routes"]], [1, 2, 1])
        self.assertAlmostEqual(sum(r["lengthMm"] for r in c["routes"]), c["lengthMm"], places=5)
        p, q = c["viaCentersMil"]
        self.assertEqual((a["pointsMil"][-1], bottom["pointsMil"][0]), (p, p))
        self.assertEqual((bottom["pointsMil"][-1], d["pointsMil"][0]), (q, q))
        self.assertGreaterEqual(math.dist(p, q), size.outer + 6)
        for item in b.items:
            if item.id in row["ids"]:
                continue
            for via in [Point(p), Point(q)]:
                self.assertGreaterEqual(
                    via.distance(item.geom) - item.radius - size.outer / 2, 6 - 1e-6, item.id
                )
            if item.net == "RXD":
                continue
            for r in c["routes"]:
                if item.layer not in (0, r["layer"]):
                    continue
                distance = LineString(r["pointsMil"]).distance(item.geom) - item.radius - r["widthMil"] / 2
                self.assertGreaterEqual(
                    distance, 4.0157 - 1e-6 if item.kind == "line" else 6 - 1e-6, item.id
                )
