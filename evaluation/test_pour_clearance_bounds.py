import json
import unittest
from pathlib import Path

from pour_clearance_bounds import clearance_bounds, measure_capture

CAPTURE = Path(__file__).parent / "rule-regression" / "bmp280-copper-capture"


def rectangle(left, bottom, right, top):
    return [left, bottom, "L", right, bottom, right, top, left, top, left, bottom]


def measure(fills, a, b, width=2, **kwargs):
    config = {
        "path_frame": "pcb-y-up",
        "positive_sweep": "cartesian-ccw",
        "mil_per_path_unit": 1,
        "mil_per_width_unit": 1,
        **kwargs,
    }
    return clearance_bounds(fills, {"id": "target", "a": a, "b": b, "widthMil": width}, **config)


def solid(*paths):
    return {"id": "s", "fill": True, "width": 0, "paths": list(paths)}


class ClearanceBounds(unittest.TestCase):
    def test_physical_witness_and_radius(self):
        r = measure([solid(rectangle(0, 0, 100, 10))], [20, 20], [80, 20])
        self.assertEqual(r["lowerMicroMil"], 9_000_000)
        self.assertLessEqual(9_000_000, r["upperMicroMil"])
        self.assertLessEqual(r["upperMicroMil"], 9_000_001)
        self.assertEqual(r["upperWitness"]["fillId"], "s")

    def test_hole_reversed_winding_and_independent_solids(self):
        hole = [20, 20, "L", 20, 80, 80, 80, 80, 20, 20, 20]
        group = solid(rectangle(0, 0, 100, 100), hole)
        r = measure([group], [50, 40], [50, 60])
        self.assertEqual(r["lowerMicroMil"], 19_000_000)
        self.assertLessEqual(r["upperMicroMil"], 19_000_001)
        self.assertEqual(
            measure([group, solid(rectangle(30, 30, 70, 70))], [50, 40], [50, 60])["upperMicroMil"], 0
        )

    def test_cancelled_paths_never_make_a_false_upper_bound(self):
        cancelled = [0, 0, "L", 0, 10, 10, 10, 10, 0, 0, 0]
        r = measure([solid(rectangle(0, 0, 10, 10), cancelled)], [12, 3], [12, 7])
        self.assertIsNone(r["upperMicroMil"])

    def test_unknown_caps_keep_zero_lower_bound(self):
        stroke = {"id": "spoke", "fill": False, "width": 2, "paths": [[0, 0, "L", 10, 0]]}
        default = measure([stroke], [13, 4], [15, 8])
        self.assertEqual((default["lowerMicroMil"], default["upperMicroMil"]), (0, 4_000_000))
        round_pen = measure([stroke], [13, 4], [15, 8], stroke_caps="round")
        self.assertEqual(
            (round_pen["lowerMicroMil"], round_pen["upperMicroMil"]), (3_000_000, 3_000_000)
        )

    def test_arc_winding_and_swept_stroke(self):
        # Positive CCW from the right to left endpoint takes the upper semicircle.
        half = [10, 0, "ARC", 180, -10, 0, "L", 10, 0]
        caps = measure([solid(half)], [0, 9], [1, 9], 0.1)
        self.assertEqual(caps["upperMicroMil"], 0)
        stroke = {"fill": False, "width": 2, "paths": [[10, 0, "ARC", 180, -10, 0]]}
        r = measure([stroke], [0, 15], [0, 20], stroke_caps="round")
        self.assertLessEqual(r["lowerMicroMil"], 3_000_000)
        self.assertGreaterEqual(r["upperMicroMil"], 3_000_000)
        self.assertLess(r["upperMicroMil"] - r["lowerMicroMil"], 3000)

    def test_svg_frame_is_explicit_and_unknown_commands_have_no_bounds(self):
        r = measure([solid(rectangle(10, -40, 20, -20))], [12, 42], [15, 42], path_frame="svg-y-down")
        self.assertEqual(r["lowerMicroMil"], 1_000_000)
        self.assertEqual(
            measure([solid([0, 0, "C", 1, 2, 3, 4, 5, 6])], [0, 0], [10, 0])["status"], "unknown"
        )
        self.assertEqual(
            measure([solid(rectangle(0, 0, 1, 1))], [0, 0], [10, 0], path_frame="unspecified")["status"],
            "unknown",
        )

    def test_native_capture_registers_every_fill_and_bounds_the_native_faces(self):
        capture = json.loads((CAPTURE / "native.json").read_bytes())
        result = measure_capture(capture, "GND", (CAPTURE / "bottom-copperfilled.gbl").read_bytes())
        self.assertEqual(result["status"], "bounded")
        self.assertEqual(result["selectedFillCount"], 5)
        self.assertEqual(result["upperWitness"]["fillId"], "3bf3d5743440fe0e")
        self.assertLessEqual(result["lowerMicroMil"], 13_100_000)
        self.assertGreaterEqual(result["upperMicroMil"], 13_100_000)
        self.assertLess(result["upperMicroMil"] - result["lowerMicroMil"], 3_000)
        self.assertEqual(result["registration"]["solidBoundaryStrokeMil"], 10)

    def test_full_artwork_and_unidentified_net_cannot_supply_a_registered_distance(self):
        capture = json.loads((CAPTURE / "native.json").read_bytes())
        with self.assertRaisesRegex(ValueError, "gerber-capture-digest-mismatch"):
            measure_capture(capture, "GND", (CAPTURE / "bottom-full.gbl").read_bytes())
        result = measure_capture(capture, "unknown", (CAPTURE / "bottom-copperfilled.gbl").read_bytes())
        self.assertEqual(result["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
