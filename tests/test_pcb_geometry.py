import csv
import json
import sys
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "evaluation/AgenticPCBDesignBenchmark/Results"
ARCHIVE = [
    RESULTS / name / (name + "-PCB.epro")
    for design, revisions in (("L0-RGB", 1), ("L1-Heart", 3), ("L2A-CP2102", 4), ("L2B-CH340N", 4))
    for name in (f"{design}-Run{revision:02}" for revision in range(1, revisions + 1))
]
L2A = next(path for path in ARCHIVE if path.stem == "L2A-CP2102-Run03-PCB")
L3 = RESULTS / "L3-STM32F411-Run01" / "L3-STM32F411-Run01.epro"
ARCHIVE.append(L3)
sys.path.insert(0, str(ROOT / ".agents/skills/pcb-routing-style/scripts"))
HAS_GEOMETRY = find_spec("shapely") is not None
if HAS_GEOMETRY:
    from pcb_geometry import Item, LineString, Point, read_layout


def fixture(directory, *rows):
    path = Path(directory) / "test.epcb"
    data = [
        ["DOCTYPE", "PCB", "1.8"],
        ["LAYER", 1, "TOP"],
        ["LAYER", 2, "BOTTOM"],
        ["LAYER", 11, "OUTLINE"],
        ["LAYER", 12, "MULTI"],
        ["POLY", "frame", 0, "", 11, 1, [-30, -100, "L", 250, -100, 250, 150, -30, 150, -30, -100]],
        *rows,
    ]
    path.write_text("\n".join(map(json.dumps, data)), encoding="utf-8")
    return path


@unittest.skipUnless(HAS_GEOMETRY, "install shapely==2.1.2 for route audits")
class Geometry(unittest.TestCase):
    def test_locating_hole_clearance_uses_wall_on_both_layers(self):
        from pcb_geometry import ALL, Board, Rules, box
        from route_search import Space

        hole = Item("USB1.h", "hole", "", ALL, Point(25, 25), 12)
        rules = Rules(4, 6, 11.811, "fixture")
        board = Board("", "", [hole], box(0, 0, 120, 120), rules, set(), [], {}, {})
        for layer in (1, 2, ALL):
            for gap, hits in ((10, 1), (11.811, 0)):
                x = 25 + 12 + 4 + gap
                space = Space(board, "VBUS", layer, 8, (x, 24, x + 1, 26), set())
                self.assertEqual(len(space.blockers([(x, 25)])), hits)

    def test_shared_package_pin_keeps_every_land(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "multiple.epro"
            for other_net in ("VIN", "OUT"):
                board = fixture(
                    tmp,
                    ["COMPONENT", "q", 0, 1, 10, 0, 0],
                    ["ATTR", "a", 0, "q", 3, 0, 0, "Designator", "Q1"],
                    ["ATTR", "b", 0, "q", 3, 0, 0, "Footprint", "pkg"],
                    ["PAD_NET", "q", "8", "VIN", "e34"],
                    ["PAD_NET", "q", "8", other_net, "e42"],
                )
                parts = [
                    ["DOCTYPE", "FOOTPRINT", "1.8"],
                    ["PAD", "e34", 0, "", 1, "8", 30, 0, 0, None, ["RECT", 14, 20, 0]],
                    ["PAD", "e42", 0, "", 1, "8", 60, 0, 0, None, ["RECT", 48, 60, 0]],
                ]
                with ZipFile(path, "w") as z:
                    z.write(board, "PCB/test.epcb")
                    z.writestr("FOOTPRINT/pkg.efoo", "\n".join(map(json.dumps, parts)))
                b = read_layout(path, clearance=6, edge=12)
                self.assertEqual(set(b.by_id), {"Q1.8@e34", "Q1.8@e42"})
                self.assertEqual(b.by_id["Q1.8@e42"].geom.centroid.x, 70)
                self.assertEqual(b.by_id["Q1.8@e34"].net, "VIN")
                self.assertEqual(b.issues, [] if other_net == "VIN" else ["conflicting-pad-nets/q.8"])

    def test_bottom_mirrors_local_y_then_rotates_and_swaps_outer_layers(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bottom.epro"
            board = fixture(
                tmp,
                ["COMPONENT", "u", 0, 2, 100, 50, 270],
                ["ATTR", "a", 0, "u", 3, 0, 0, "Designator", "U1"],
                ["ATTR", "b", 0, "u", 3, 0, 0, "Footprint", "pkg"],
                *(["PAD_NET", "u", n, "N" + n, "p" + n] for n in "123"),
            )
            parts = [
                ["DOCTYPE", "FOOTPRINT", "1.8"],
                ["PAD", "p1", 0, "", 1, "1", 10, 30, 0, None, ["RECT", 12, 8, 0]],
                ["PAD", "p2", 0, "", 2, "2", 40, 0, 0, None, ["OVAL", 12, 8]],
                ["PAD", "p3", 0, "", 12, "3", 0, 0, 0, None, ["POLY", [1, 2, "L", 5, 2, 1, 8, 1, 2]]],
                ["FILL", "h", 0, "", 12, 0, 0, [["CIRCLE", -10, 20, 4]]],
            ]
            with ZipFile(path, "w") as z:
                z.write(board, "PCB/test.epcb")
                z.writestr("FOOTPRINT/pkg.efoo", "\n".join(map(json.dumps, parts)))
            b = read_layout(path, clearance=6, edge=12)
            self.assertEqual(b.issues, [])
            self.assertEqual([b.by_id["U1." + n].layer for n in "123h"], [2, 1, 0, 0])
            self.assertEqual(b.by_id["U1.1"].geom.bounds, (66, 34, 74, 46))
            self.assertEqual(b.by_id["U1.2"].geom.bounds, (100, 8, 100, 12))
            self.assertEqual(b.by_id["U1.3"].geom.bounds, (92, 45, 98, 49))
            self.assertEqual(b.by_id["U1.h"].geom, Point(80, 60))

    def test_saved_pin_maps_and_transforms(self):
        for f in ARCHIVE:
            with self.subTest(file=f.name):
                board = read_layout(f)
                self.assertEqual(board.issues, [])
                self.assertTrue(board.outline.is_valid)
                self.assertEqual(board.rules.track, 4.0157)
                self.assertEqual(board.rules.edge, 11.811)
                pins = f.parent / "Pins.csv"
                if not pins.exists():
                    continue
                with pins.open(encoding="utf-8-sig", newline="") as fh:
                    entries = list(csv.DictReader(fh))
                self.assertEqual(len(entries), board.counts["pad"])
                for row in entries:
                    pad = board.by_id[row["Ref"] + "." + row["Pin"]]
                    self.assertEqual(pad.net, row["Net"])
                    expected = Point(float(row["X_mil"]), float(row["Y_mil"]))
                    # The saved pin tables are rounded to 0.1 mil on each axis.
                    self.assertLess(pad.geom.centroid.distance(expected), 0.072, pad.id)

    def test_drill_polygon_and_copper_layers(self):
        b = read_layout(L2A, clearance=8, edge=16)
        self.assertEqual((b.rules.track, b.rules.other, b.rules.edge), (8, 8, 16))
        self.assertEqual((b.counts["line"], b.counts["via"], b.counts["hole"]), (162, 27, 2))
        self.assertEqual(b.by_id["USB1.A1B12"].geom.geom_type, "Polygon")
        self.assertEqual(b.by_id["USB1.1"].layer, 0)
        self.assertAlmostEqual(b.by_id["U1.25"].geom.centroid.y, 108.425)
        self.assertEqual(b.by_id["e70"].drill, 12)
        self.assertEqual(b.pours, {"GND"})
        self.assertFalse(b.by_id["e71"].touches(b.by_id["e317"]))
        self.assertTrue(b.by_id["e70"].touches(b.by_id["e71"]))

    def test_distance_includes_radii(self):
        wire = Item("a", "line", "S", 1, LineString([(0, 0), (100, 0)]), 4)
        self.assertTrue(wire.touches(Item("v", "via", "S", 0, Point(30, 14), 10)))
        self.assertFalse(wire.touches(Item("v", "via", "S", 0, Point(30, 14.1), 10)))

    def test_missing_rules_library_and_unknown_geometry(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = fixture(
                tmp, ["COMPONENT", "U", 0, 1, 0, 0, 0], ["ARC", "curve", 0, "S", 1], ["KEEPOUT", "k"]
            )
            b = read_layout(f)
            self.assertIn("missing-footprint-library", b.issues)
            self.assertIn("missing-clearance-or-edge-rule", b.issues)
            self.assertIn("unsupported-copper/curve", b.issues)
            self.assertIn("unsupported-object/KEEPOUT", b.issues)
            self.assertEqual(read_layout(f, clearance=6, edge=10).rules.other, 6)
            z = Path(tmp) / "many.epro"
            with ZipFile(z, "w") as archive:
                archive.write(f, "PCB/a.epcb")
                archive.write(f, "PCB/b.epcb")
            with self.assertRaises(ValueError):
                read_layout(z)
            self.assertIn("missing-or-duplicate-footprint/U", read_layout(z, "PCB/b.epcb").issues)

    def test_bad_ids_and_dimensions(self):
        with tempfile.TemporaryDirectory() as tmp:
            via = ["VIA", "v", 0, "S", "", 20, 20, 12, 24]
            for rows in [
                [via, via],
                [via[:-1] + [float("nan")]],
                [["LINE", "s", 0, "S", 1, 10, 20, 30, 40, -5]],
            ]:
                with self.assertRaises(ValueError):
                    read_layout(fixture(tmp, *rows))
