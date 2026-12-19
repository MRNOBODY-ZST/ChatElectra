import json
import math
import tempfile
import unittest

from test_pcb_geometry import HAS_GEOMETRY, L2A, RESULTS, fixture
from test_route_audit import chain, pad, via

if HAS_GEOMETRY:
    from pcb_geometry import read_layout
    from pin_paths import Review, audit
    from plane_projection import contour, projection, read_plane
    from shapely.geometry import LineString, Point


@unittest.skipUnless(HAS_GEOMETRY, "install shapely==2.1.2 for route audits")
class PinPaths(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.directory = work.name

    def layout(self, *items):
        path = fixture(self.directory, *items)
        return path, read_layout(path, clearance=6, edge=12)

    def test_split_T_without_counting_the_other_arm(self):
        _, board = self.layout(
            pad("A", 0, 0),
            pad("B", 100, 30),
            *chain("trunk", [(0, 0), (200, 0)]),
            *chain("branch", [(100, 0), (100, 30)]),
        )
        r = Review(board).pair("A", "B")
        self.assertAlmostEqual(r["lineMm"], 130 * 0.0254)
        self.assertEqual(r["terminalOffsetsMm"], 0)
        self.assertEqual(r["vias"], [])

    def test_layer_change_requires_a_via(self):
        data = [
            pad("A", 0, 0),
            pad("B", 100, 50, layer=2),
            *chain("h", [(0, 0), (200, 0)]),
            *chain("v", [(100, -50), (100, 50)], layer=2),
        ]
        _, b = self.layout(*data)
        self.assertEqual(Review(b).pair("A", "B")["status"], "no-explicit-centerline")
        _, b = self.layout(*data, via("v", 100, 0))
        p = Review(b).pair("A", "B")
        self.assertEqual(p["vias"], ["v"])
        self.assertEqual(p["layerChanges"], 1)
        self.assertAlmostEqual(p["lineMm"], 3.81)

    def test_width_only_contact_and_offset_are_explicit(self):
        _, b = self.layout(pad("A", 0, 0), pad("B", 100, 8), *chain("l", [(0, 0), (100, 0)]))
        p = Review(b).pair("A", "B")
        self.assertEqual(p["contactReview"], {"B": "copper-edge"})
        self.assertAlmostEqual(p["terminalOffsetsMm"], 8 * 0.0254)

    def test_old_board_corner_contact_and_usb_orientation(self):
        out = audit(
            L2A,
            pairs=[("U1.7", "C2.1"), ("USB1.B6", "U1.4")],
            projects=[("USB1.A6", "U1.4")],
            bypasses=[("U4.5", "C5.1", "C5.2", "U4.2")],
        )
        self.assertEqual(out["pairs"][0]["contactReview"], {"C2.1": "corner"})
        self.assertEqual(out["pairs"][1]["layerChanges"], 2)
        self.assertAlmostEqual(out["projectedPairs"][0]["lineMm"], 7.929, places=3)
        self.assertEqual(out["bypasses"][0]["returnProjection"]["status"], "review")

    def test_wrong_pins_or_net_fail(self):
        rev = Review(read_layout(L2A))
        for endpoints in [("U1.6", "C4.2"), ("U1.6", "U1.6"), ("U1.9", "R99.2")]:
            with self.assertRaises(ValueError):
                rev.pair(*endpoints)
        with self.assertRaises(ValueError):
            rev.bypass("U1.6", "C4.1", "C3.2", "U1.3")

    def test_run04_saved_pin_reports_and_reference_plane(self):
        for name, count in [("L2A-CP2102-Run04", 5), ("L2B-CH340N-Run04", 4)]:
            with self.subTest(board=name):
                path = RESULTS / name / (name + "-PCB.epro")
                saved = json.loads((path.parent / "PinPaths.json").read_text(encoding="utf-8"))
                result = audit(
                    path,
                    pairs=[p["pins"] for p in saved["pairs"]],
                    projects=[p["pins"] for p in saved["projectedPairs"]],
                    bypasses=[
                        b["supply"]["pins"] + [p["pad"] for p in b["returns"]] for b in saved["bypasses"]
                    ],
                )
                self.assertEqual(result, saved)
                self.assertEqual(len(result["bypasses"]), count)
                self.assertEqual({p["net"] for p in result["projectedPairs"]}, {"USB_P", "USB_N"})
                for pair in result["projectedPairs"]:
                    self.assertEqual(pair["projection"]["status"], "inside")
                for b in result["bypasses"]:
                    self.assertTrue(b["powerEndNearer"])
                    self.assertEqual(b["supply"]["layerChanges"], 0)
                    self.assertFalse(b["supply"]["contactReview"])
                    self.assertEqual(b["returnProjection"]["status"], "inside")

    def test_missing_fill_and_cutout_are_not_reported_as_copper(self):
        outline = [0, 0, "L", 0, 100, 200, 100, 200, 0, 0, 0]
        pour = ["POUR", "p", 0, "GND", 2, 0.2, "ground", 1, [outline], ["SOLID", 8], 0, 0]
        path, b = self.layout(pour)
        with self.assertRaises(ValueError):
            read_plane(path, b, "GND")
        outer = [0, 0, "L", 0, 10, 20, 10, 20, 0, 0, 0]
        hole = [10, 7, "ARC", 180, 10, 3, "ARC", 180, 10, 7]
        path, b = self.layout(pour, ["POURED", "a", "p", 0, True, [outer, hole]])
        plane = read_plane(path, b, "GND")
        self.assertAlmostEqual(plane.area, 20000 - math.pi * 20**2, delta=0.4)
        self.assertEqual(projection(plane, Point(40, 50))["status"], "inside")
        chord = LineString([(40, 50), (160, 50)])
        self.assertEqual(projection(plane, chord)["status"], "review")
        with self.assertRaises(ValueError):
            contour([0, 0, "L", 1, 0, 1, 1, 0, 1])
