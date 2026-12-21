import tempfile
import unittest
from importlib.util import find_spec

from test_pcb_geometry import HAS_GEOMETRY, fixture
from test_route_audit import chain, pad, via

HAS_GRID = HAS_GEOMETRY and find_spec("scipy") is not None
if HAS_GRID:
    from ground_return import audit


def pour(name, left, bottom, right, top):
    # 2 mil aperture, center contour offset inwards by 1 mil.
    def rect(a, b, c, d):
        return [a, b, "L", a, d, c, d, c, b, a, b]

    ring = rect((left + 1) / 10, (bottom + 1) / 10, (right - 1) / 10, (top - 1) / 10)
    return [
        [
            "POUR",
            name,
            0,
            "S",
            1,
            0.2,
            name,
            1,
            [rect(left, bottom, right, top)],
            ["SOLID", 2],
            0,
            0,
        ],
        ["POURED", "filled" + name, name, 0, True, [ring]],
    ]


@unittest.skipUnless(HAS_GRID, "install Shapely and SciPy for return path checks")
class ReturnPath(unittest.TestCase):
    def inspect(self, *rows, **kwargs):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture(tmp, *rows)
            return audit(path, [["A", "B"]], ground="S", **kwargs)["paths"][0]

    def test_thin_slot_is_not_bridged_by_grid_or_other_net(self):
        # Grid x=50.0 and x=52.5 land on solid copper on either side.
        rows = [
            pad("A", 20, 0),
            pad("B", 80, 0),
            *pour("L", 0, -20, 50.9, 20),
            *pour("R", 51.1, -20, 100, 20),
        ]
        for pitch in (2.5, 1.25):
            result = self.inspect(
                *rows, *chain("bridge", [(42, 0), (60, 0)], net="OTHER"), grid=pitch
            )
            self.assertEqual(result["status"], "no-grid-path")
        straight = self.inspect(*rows, *chain("bridge", [(42, 0), (60, 0)]))
        self.assertAlmostEqual(straight["estimateMm"], 60 * 0.0254)
        detour = self.inspect(*rows, *chain("bridge", [(42, 14), (60, 14)]))
        self.assertGreater(detour["estimateMm"], straight["estimateMm"])

    def test_different_layers_connect_only_through_plated_contacts(self):
        rows = [
            pad("A", 10, 0),
            pad("B", 90, 0, layer=2),
            *chain("front", [(10, 0), (60, 0)]),
            *chain("back", [(40, 0), (90, 0)], layer=2),
        ]
        self.assertEqual(self.inspect(*rows)["status"], "no-grid-path")
        result = self.inspect(*rows, via("v", 50, 0), vertical=40)
        self.assertEqual(result["transitions"], [{"id": "v", "atMil": [50, 0]}])
        self.assertAlmostEqual(result["planarMm"], 80 * 0.0254)
        self.assertAlmostEqual(result["estimateMm"], 120 * 0.0254)
        self.assertAlmostEqual(
            self.inspect(*rows, pad("pth", 50, 0, layer=12))["estimateMm"], 141 * 0.0254
        )

    def test_no_corner_cut_or_grid_wrap(self):
        # A diagonal trace alone cannot authorize a shortcut between blocked axial neighbors.
        narrow = [
            pad("A", 0, 0, width=2, height=2),
            pad("B", 5, 5, width=2, height=2),
            *chain("d", [(0, 0), (5, 5)], width=1),
        ]
        self.assertEqual(self.inspect(*narrow)["status"], "no-grid-path")
        self.assertEqual(self.inspect(*narrow, grid=0.4)["status"], "estimated")
        self.assertEqual(
            self.inspect(pad("A", -27.5, 0), pad("B", 247.5, 0))["status"],
            "no-grid-path",
        )

    def test_unplated_hole_cuts_line(self):
        rows = [pad("A", 0, 0), pad("B", 80, 0), *chain("g", [(0, 0), (80, 0)])]
        hole = ["FILL", "slot", 0, "", 12, 0, 0, [["CIRCLE", 40, 0, 5]]]
        self.assertEqual(self.inspect(*rows, hole)["status"], "no-grid-path")

    def test_wrong_pad_and_unknown_fill_fail(self):
        with self.assertRaises(ValueError):
            self.inspect(pad("A", 10, 0), pad("B", 80, 0, net="VIN"))
        with self.assertRaises(ValueError):
            self.inspect(
                pad("A", 10, 0), pad("B", 80, 0), pour("P", 0, -20, 100, 20)[0]
            )
        with self.assertRaises(ValueError):
            self.inspect(pad("A", 10, 0), pad("B", 80, 0), vertical=0)
