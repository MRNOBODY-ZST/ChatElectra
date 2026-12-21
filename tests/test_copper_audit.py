import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from zipfile import ZipFile

from test_pcb_geometry import HAS_GEOMETRY, L3, fixture
from test_route_audit import chain, pad, via

HAS_CAM = HAS_GEOMETRY and find_spec("gerbonara") is not None

if HAS_GEOMETRY:
    from copper_audit import audit, via_review
    from pcb_geometry import Item, Point, box


def solid():
    outer = [0, 0, "L", 0, 100, 100, 100, 100, 0, 0, 0]
    center = [0.4, 0.4, "L", 0.4, 9.6, 9.6, 9.6, 9.6, 0.4, 0.4, 0.4]
    return [
        ["POUR", "p", 0, "S", 1, 0.2, "supply", 1, [outer], ["SOLID", 8], 0, 0],
        ["POURED", "a", "p", 0, True, [center]],
    ]


@unittest.skipUnless(HAS_GEOMETRY, "install shapely==2.1.2 for saved copper checks")
class CopperTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.tmp = work.name

    def test_swept_width_real_edge_and_layer(self):
        path = fixture(
            self.tmp,
            *solid(),
            *chain("full", [(12, 20), (94, 20)], width=10, lock=True),
            *chain("cap", [(20, 40), (98, 40)], width=10),
            *chain("branch", [(20, 60), (120, 60)], width=10),
            *chain("opposite", [(12, 80), (94, 80)], layer=2),
            *chain("other", [(12, 90), (94, 90)], net="T"),
        )
        report = audit(path)
        self.assertIsNone(report["viaCheck"])
        self.assertEqual(
            report["lineCounts"],
            {"covered": 1, "exposed-cap": 1, "partial": 1, "outside": 1},
        )
        full, cap, _, _ = report["linesOnPourNets"]
        self.assertTrue(full["locked"])
        self.assertEqual(cap["caps"][0]["atMil"], [98, 40])
        self.assertGreater(cap["caps"][0]["exposedMil2"], 19)

    def test_same_net_land_via_and_bend_mask_caps(self):
        path = fixture(
            self.tmp,
            *solid(),
            *chain("pad", [(20, 20), (98, 20)], width=10),
            pad("A", 98, 20),
            *chain("via", [(20, 40), (98, 40)], width=10),
            via("B", 98, 40),
            *chain("bend", [(20, 60), (98, 60), (130, 60)], width=10),
            *chain("inside", [(92, 80), (98, 80)]),
            pad("C", 95, 80, width=16),
        )
        self.assertEqual(
            audit(path)["lineCounts"], {"partial": 4, "inside-terminal": 1}
        )

    def test_missing_fill_and_thermal(self):
        with self.assertRaisesRegex(ValueError, "重铺"):
            audit(fixture(self.tmp, solid()[0]))
        report = audit(L3)
        self.assertGreater(report["skippedNonSolid"], 0)
        self.assertGreater(report["lineCounts"]["covered"], 0)
        self.assertGreater(report["lineCounts"]["exposed-cap"], 0)

    def test_isolated_nearby_copper_does_not_count(self):
        point = Point(100, 50)
        item = Item("A", "via", "GND", 0, point, 9, drill=10)
        layers = {
            1: point.buffer(9).union(box(109.5, 46, 150, 54)),
            2: box(80, 30, 120, 70),
        }
        result = via_review(item, layers)
        self.assertEqual(result["reviewLayers"], [1])
        self.assertEqual((result["topPercent"], result["bottomPercent"]), (0, 100))


def image(side, x=254000, width="0.4572", track=True):
    header = f"""G04 Layer: {side}Layer*
G04 Scale: 100 percent, Rotated: No, Reflected: No*
%FSLAX45Y45*%
%MOMM*%
%ADD10C,{width}*%
%ADD11C,0.1524*%
G75*
G04 Via Start*
G54D10*
G01X{x}Y127000D03*
G04 Via End*
"""
    if track:
        header += """G04 Track Start*
G54D11*
G01X254000Y127000D02*
G01X381000Y127000D01*
G04 Track End*
"""
    return header + "M02*\n"


def drill(role, x="2.54"):
    return f""";TYPE=PLATED
;Layer: {role}
M48
METRIC,LZ,0000.00000
T01C0.254
%
G05
G90
T01
X{x}Y1.27
M30
"""


@unittest.skipUnless(
    HAS_CAM, "install shapely==2.1.2 and gerbonara==1.6.3 for Gerber checks"
)
class RegisteredPlots(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = fixture(
            work.name, via("v", 100, 50), *chain("l", [(100, 50), (150, 50)])
        )
        self.cam = Path(work.name) / "plots.zip"

    def plot(self, top=None, bottom=None, primary_x="2.54", via_x="2.54"):
        with ZipFile(self.cam, "w") as z:
            z.writestr("Gerber_TopLayer.GTL", top or image("Top"))
            z.writestr("Gerber_BottomLayer.GBL", bottom or image("Bottom", track=False))
            z.writestr("Drill_PTH_Through.DRL", drill("PTH_Through", primary_x))
            z.writestr("Drill_PTH_Through_Via.DRL", drill("PTH_Through_Via", via_x))
        return audit(self.path, self.cam)

    def test_single_sided_contact(self):
        result = self.plot()["viaCheck"]
        self.assertEqual(result["reviewIds"], ["v"])
        self.assertEqual(result["vias"][0]["reviewLayers"], [2])
        self.assertAlmostEqual(result["vias"][0]["topPercent"], 9.70, delta=0.02)
        self.assertEqual(result["vias"][0]["bottomPercent"], 0)

    def test_actual_fill_taps_bottom_half_of_ring(self):
        pour, region = solid()
        pour[4] = 2
        self.path = fixture(
            self.path.parent,
            via("v", 100, 50),
            *chain("l", [(100, 50), (150, 50)]),
            pour,
            region,
        )
        with self.assertRaisesRegex(ValueError, "Copper"):
            self.plot()  # drill and flash agree but the fill is missing
        contour = """G01X10160Y10160D02*
G01X10160Y243840D01*
G01X243840Y243840D01*
G01X243840Y10160D01*
G01X10160Y10160D01*
"""
        copper = (
            "G04 Copper Start*\nG36*\n"
            + contour
            + "G37*\nG54D12*\n"
            + contour
            + "G04 Copper End*\n"
        )
        bottom = image("Bottom", track=False).replace("G75*", "%ADD12C,0.2032*%\nG75*")
        result = self.plot(bottom=bottom.replace("M02*", copper + "M02*"))["viaCheck"]
        self.assertEqual(result["reviewIds"], [])
        self.assertAlmostEqual(result["vias"][0]["bottomPercent"], 50, places=2)

    def test_reject_stale_or_unsupported_cam(self):
        for changes in (
            {"primary_x": "2.64"},
            {"via_x": "2.64"},
            {"top": image("Top", x=274000)},
            {"top": image("Top", width="0.36")},
            {"top": image("Bottom")},
            {"top": image("Top", track=False)},
            {"bottom": image("Bottom")},
            {"top": image("Top").replace("MOMM", "MOIN")},
            {"top": image("Top").replace("G54D10*", "%LPC*%\nG54D10*")},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.plot(**changes)
