"""Read-only reroute probe: check evidence, old copper and two physical endpoints."""
import tempfile
import unittest

from test_pcb_geometry import HAS_GEOMETRY, RESULTS, fixture

if HAS_GEOMETRY:
    from pcb_geometry import read_layout
    from route_probe import probe
    from route_search import Budget


def pad(name, x, net="SIG"):
    return ["PAD", name, 0, net, 1, name, x, 0, 0, None, ["RECT", 12, 12, 0]]


@unittest.skipUnless(HAS_GEOMETRY, "requires shapely 2")
class ProbeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.params = dict(net="SIG", pins=["a", "b"], layer=1, width=6,
                           window=(-20, -75, 220, 75), evidence="fixture")

    def board(self, *rows):
        file = fixture(self.tmp.name, pad("a", 0), pad("b", 200), *rows)
        return read_layout(file, clearance=5, edge=10)

    def test_empty_net_detour_and_budget(self):
        board = self.board(pad("obstacle", 110, "GUARD"))
        result = probe(board, sha256=board.sha256, **self.params)
        self.assertEqual(result["status"], "grid")
        self.assertEqual(result["straightBlockers"][0]["id"], "obstacle")
        self.assertGreater(result["candidate"]["lengthMm"], 200 * .0254)
        self.assertNotIn("baselineId", result)
        self.assertIsNone(result["hostDrc"])
        small = probe(board, sha256=board.sha256, budget=Budget(states=1), **self.params)
        self.assertEqual(small["status"], "budget-exhausted")
        self.assertNotIn("candidate", small)

    def test_fail_closed(self):
        board = self.board()
        for change in (dict(sha256="wrong"), dict(pins=["a", "x"]), dict(layer=2),
                       dict(evidence=" "), dict(window=(5, -20, 180, 20)), dict(width=-4)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                probe(board, **(self.params | dict(sha256=board.sha256) | change))
        for net in ["HSE_IN", "USB_DP", "GND", "CLK"]:
            archive = fixture(self.tmp.name, pad("a", 0, net), pad("b", 200, net))
            protected = read_layout(archive, clearance=5, edge=10)
            with self.assertRaisesRegex(ValueError, "专项保护"):
                probe(protected, sha256=protected.sha256, **(self.params | dict(net=net)))

    def test_explicit_lift_never_unlocks_or_changes_width(self):
        line = ["LINE", "l1", 0, "SIG", 1, 0, 0, 200, 0, 6]
        board = self.board(line)
        for change in [{}, dict(lift=["l1", "l1"]), dict(lift=["l1"], width=7)]:
            with self.assertRaises(ValueError):
                probe(board, sha256=board.sha256, **(self.params | change))
        line[2] = 1
        board = self.board(line)
        with self.assertRaisesRegex(ValueError, "锁定"):
            probe(board, sha256=board.sha256, lift=["l1"], **self.params)

    def test_rotated_pad_real_export(self):
        name = "L3-STM32F411-Run05"
        path = RESULTS / name / (name + ".epro")
        before = path.read_bytes()
        board = read_layout(path, clearance=4, edge=11.811)
        result = probe(board, sha256=board.sha256, net="PA1", pins=["J2.16", "U1.11"],
                       window=(0, 0, 1950, 1230), layer=1, width=6, evidence="Run05 GPIO",
                       lift=[f"e{i}" for i in range(473, 479)], budget=Budget(states=20000))
        self.assertEqual(result["status"], "grid")
        self.assertAlmostEqual(result["candidate"]["lengthMm"], 19.855916, places=5)
        self.assertEqual(path.read_bytes(), before)
