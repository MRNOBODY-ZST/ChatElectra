"""Containment is independent of pours, drills, and permission to edit."""
import tempfile
import unittest

from test_pcb_geometry import HAS_GEOMETRY, RESULTS, fixture

if HAS_GEOMETRY:
    from copper_audit import audit, terminal_review
    from pcb_geometry import Board, Item, Point, LineString, read_layout
    from shapely.geometry import Polygon


def track(key, start, end, net="S", layer=1, width=6, lock=False):
    return ["LINE", key, int(lock), net, layer, *start, *end, width]


@unittest.skipUnless(HAS_GEOMETRY, "needs Shapely")
class SingleTerminalTests(unittest.TestCase):
    def check_board(self, *rows):
        with tempfile.TemporaryDirectory() as work:
            path = fixture(work, *rows)
            legacy = audit(path)
            self.assertNotIn('terminalReview', legacy)
            report = audit(path, terminals=True)
            self.assertEqual({k: v for k, v in report.items() if k != 'terminalReview'}, legacy)
        self.assertEqual(report["linesOnPourNets"], [])
        self.assertEqual(report["lineCounts"], {})
        return report["terminalReview"]

    def test_calibration_archives_against_fine_polygon_strokes(self):
        for revision, count in (("04", 428), ("05", 423)):
            name = "L3-STM32F411-Run" + revision
            with self.subTest(revision=revision):
                board = read_layout(RESULTS / name / (name + ".epro"))
                self.assertFalse(board.issues)
                result = terminal_review(board)
                self.assertEqual(result["checkedLines"], count)
                self.assertEqual(result["candidateLines"], 10)
                expected = set()
                for line in board.items:
                    if line.kind != "line" or not line.net:
                        continue
                    stroke = line.geom.buffer(line.radius, quad_segs=256)
                    for land in board.nearby(line.geom, line.radius):
                        if land.kind not in ("via", "pad") or land.net != line.net:
                            continue
                        if land.layer not in (0, line.layer):
                            continue
                        metal = land.geom.buffer(land.radius, quad_segs=256) if land.radius else land.geom
                        if metal.covers(stroke) and metal.boundary.distance(stroke) > result["toleranceMil"]:
                            expected.add((line.id, land.id))
                actual = {(r["id"], r["terminal"]) for r in result["matches"] if r["status"] == "inside"}
                self.assertEqual(actual, expected)

    def test_without_pour_preserves_lock_and_counts_once(self):
        pad = ["PAD", "A", 0, "S", 1, "A", 0, 0, 0, None, ["RECT", 80, 60, 0]]
        other = ["PAD", "B", 0, "S", 1, "B", 0, 0, 0, None, ["RECT", 80, 60, 0]]
        result = self.check_board(
            pad, other, track("hit", (-20, 0), (0, 0), width=10, lock=True),
            track("wrong-net", (-20, 0), (0, 0), "T"),
            track("bottom", (-20, 0), (0, 0), layer=2),
            track("exposed", (-39, 0), (0, 0)),
            track("no-net", (-20, 0), (0, 0), ""),
        )
        self.assertEqual(result["checkedLines"], 4)
        self.assertEqual(result["unnamedLines"], ["no-net"])
        self.assertEqual(result["candidateLines"], 1)
        self.assertEqual(len(result["matches"]), 2)
        for match in result["matches"]:
            self.assertTrue(match["locked"])
            self.assertEqual(match["id"], "hit")
            self.assertEqual(match["marginMil"], 15)
            self.assertEqual(match["lengthMil"], 20)

    def test_through_via_tolerance_and_end_caps(self):
        result = self.check_board(
            ["VIA", "V", 1, "S", "", 0, 0, 10, 18],
            track("bottom", (-2, -1), (4, 3), layer=2),
            track("touch", (0, 0), (6, 0)),
            track("slight", (0, 0), (6.01, 0)),
            track("over", (0, 0), (6.03, 0)),
        )
        self.assertEqual(result["candidateLines"], 1)
        self.assertEqual([m["status"] for m in result["matches"]], ["inside", "boundary", "boundary"])
        self.assertTrue(all(m["terminalLocked"] for m in result["matches"]))

    def test_rotated_oblong_and_diagonal(self):
        result = self.check_board(
            ["PAD", "A", 0, "S", 1, "A", 10, 10, 45, None, ["OVAL", 42, 10]],
            track("axis", (0, 0), (20, 20)),
            track("cross", (0, 20), (20, 0)),
        )
        self.assertEqual([i["id"] for i in result["matches"]], ["axis"])

    def test_reject_bridge_between_two_lands_and_notch(self):
        notch = Polygon([(0, 0), (20, 0), (20, 20), (12, 20),
                         (12, 8), (8, 8), (8, 20), (0, 20)])
        items = [
            Item("L", "line", "S", 1, LineString([(4, 14), (16, 14)]), 1),
            Item("M", "line", "S", 1, LineString([(4, 7.5), (16, 7.5)]), 1),
            Item("A", "pad", "S", 1, notch),
            Item("B", "pad", "S", 1, Point(4, 14), 8),
            Item("C", "pad", "S", 1, Point(16, 14), 8),
        ]
        board = Board("", "", items, None, None, set(), [], {}, {})
        self.assertEqual(terminal_review(board)["matches"], [])
