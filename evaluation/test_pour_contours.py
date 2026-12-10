import json
import math
import unittest
from unittest.mock import patch

from pour_contours import measure_trace_clearances as measure_registered


def measure_trace_clearances(fills, traces):
    return measure_registered(fills, traces, source_frame="registered-svg-mil")


def polygon(points):
    # Fixtures are specified in PCB coordinates. Encode the actual SVG frame
    # of IPCB_ComplexPolygon.getSourceStrictComplex() at the input boundary.
    x, y = points[0]
    return [x, -y, "L", *(v for x, y in [*points[1:], points[0]] for v in (x, -y))]


def rectangle(x, y, w, h, reverse=False):
    coords = [(x, y), (x+w, y), (x+w, y+h), (x, y+h)]
    return polygon(coords[::-1] if reverse else coords)


def fill(*paths):
    return {"fill": True, "width": 0, "paths": list(paths)}


def line(a, b, width=2, name="track"):
    return {"id": name, "a": a, "b": b, "widthMil": width}


class PourContours(unittest.TestCase):
    def test_unregistered_source_has_no_distance(self):
        result = measure_registered([fill(rectangle(0, 0, 10, 10))], [line([12, 3], [12, 7])])
        self.assertEqual(result, {"status":"unknown","reason":"unregistered-contour-coordinate-frame","traces":[]})
    def test_actual_svg_y_is_inverted_and_distance_includes_radius(self):
        # Place the polygon strictly above Y=0 in PCB space. Mixing the two
        # frames would report a clearance of 219 mil rather than 9 mil.
        result = measure_trace_clearances([fill(rectangle(100, 100, 20, 10))],
                                          [line([103, 120], [117, 120])])
        row = result["traces"][0]
        self.assertEqual((result["status"], result["edgeCount"]), ("measured", 4))
        self.assertEqual((row["edgeClearanceMil"], row["edgeClearanceLowerBoundMicroMil"]), (9, 9_000_000))
        self.assertEqual({tuple(row["nearestContourEdge"][k]) for k in ("a", "b")}, {(100, 110), (120, 110)})
        self.assertFalse(row["startHasNonzeroWinding"])
        json.dumps(result, allow_nan=False)

    def test_hole_and_nested_equal_winding(self):
        outer = rectangle(0, 0, 100, 100)
        hole = rectangle(10, 10, 80, 80, reverse=True)
        island = rectangle(40, 40, 20, 20)
        inside_hole = line([20, 20], [20, 30])
        result = measure_trace_clearances([fill(hole, outer, island)], [inside_hole])
        self.assertEqual((result["outerContourCount"], result["holeContourCount"]), (2, 1))
        self.assertEqual(result["traces"][0]["edgeClearanceMil"], 9)
        self.assertEqual(result["traces"][0]["nearestContourEdge"]["boundary"], "hole")
        inside_island = measure_trace_clearances([fill(outer, hole, island)], [line([45, 45], [55, 45])])
        self.assertEqual(inside_island["traces"][0]["edgeClearanceMil"], 0)
        nested = measure_trace_clearances([fill(outer, rectangle(10, 10, 80, 80))], [inside_hole])
        self.assertEqual((nested["holeContourCount"], nested["internalContourCount"]), (0, 1))
        self.assertEqual(nested["traces"][0]["edgeClearanceMil"], 0)

    def test_different_fill_records_are_a_union(self):
        outer = rectangle(0, 0, 80, 80)
        inside_reversed = rectangle(20, 20, 40, 40, reverse=True)
        row = measure_trace_clearances([fill(outer), fill(inside_reversed)], [line([35, 30], [45, 30])])
        self.assertEqual(row["holeContourCount"], 0)
        self.assertEqual(row["traces"][0]["edgeClearanceMil"], 0)
        # Intersection between two independently filled solids is valid, unlike
        # crossing subpaths within a single nonzero fill.
        overlap = measure_trace_clearances([fill(outer), fill(rectangle(60, 60, 30, 30))],
                                          [line([91, 72], [91, 75])])
        self.assertEqual(overlap["traces"][0]["edgeClearanceMil"], 0)

    def test_caps_diagonal_crossing_contact_and_binary_tails(self):
        shape = [fill(rectangle(0, 0, 10, 10))]
        lines = [line([13, 14], [20, 21], 2, "round-endcap"),
                 line([-2, 6], [12, 6], 1, "crossing"),
                 line([0, 11], [10, 11], 2, "tangent"),
                 line([-2, 9], [9, -2], 1, "angled"),
                 line([10 + math.ulp(10), 4], [10 + math.ulp(10), 6], math.ulp(10), "sub-grid")]
        rows = measure_trace_clearances(shape, lines)["traces"]
        self.assertEqual(rows[0]["edgeClearanceMil"], 4)
        self.assertTrue(rows[1]["centerlineTouchesContour"])
        self.assertEqual([r["edgeClearanceMil"] for r in rows[1:4]], [0, 0, 0])
        self.assertGreater(rows[4]["edgeClearanceMil"], 0)
        self.assertEqual(rows[4]["edgeClearanceLowerBoundMicroMil"], 0)

    def test_interior_projection_and_inexact_sqroot_lower_bound(self):
        # Segment from [0, 0] to [10, 10] is the sloping polygon edge.
        tri = polygon([(0, 0), (10, 10), (0, 10)])
        row = measure_trace_clearances([fill(tri)], [line([5, 3], [8, 6], 0.5)])["traces"][0]
        self.assertAlmostEqual(row["edgeClearanceMil"], math.sqrt(2) - 0.25)
        self.assertEqual(row["edgeClearanceLowerBoundMicroMil"], 1_164_213)

    def test_ambiguous_contours_or_incomplete_dataset_return_no_measurement(self):
        good = rectangle(0, 0, 10, 10)
        cases = [
            [], [fill()], [{**fill(good), "fill": False}], [{**fill(good), "width": 1}],
            [fill([0, 0, "L", 10, 0, 10, 10])], [fill([0, 0, "ARC", 90, 1, 1])],
            [fill([0, 0, "L", 10, 0, "C", 8, 2, 0, 0])], [fill(["CIRCLE", 0, 0, 10])],
            [fill(polygon([(0, 0), (10, 10), (0, 8), (8, 0)]))],
            [fill(good, rectangle(0, 0, 10, 10, reverse=True))],
            [fill(good, rectangle(5, 5, 10, 10))], [fill(good, rectangle(10, 10, 4, 4))],
            [fill(good, polygon([(1, 1), (5, 1), (3, 1), (5, 5)]))],
            [fill(good), fill([0, False, "L", 10, 0, 10, 10, 0, 0])],
        ]
        for data in cases:
            with self.subTest(fills=data):
                result = measure_trace_clearances(data, [line([20, 0], [20, 5])])
                self.assertEqual(result["status"], "unknown")
                self.assertEqual(result["traces"], [])

    def test_input_identity_budget_and_finite_numbers(self):
        shape = [fill(rectangle(0, 0, 10, 10))]
        trace = line([15, 1], [15, 9])
        for traces in ([], [trace, trace], [line([5, 5], [5, 5])], [line([float("nan"), 2], [5, 5])],
                       [line([6, 5], [5, 5], 0)], [line([14, 2], [15, 3], math.inf)]):
            with self.subTest(traces=traces):
                self.assertEqual(measure_trace_clearances(shape, traces)["status"], "unknown")
        with patch("pour_contours.MAX_WORK", 2):
            result = measure_trace_clearances(shape, [trace])
            self.assertEqual(result["reason"], "geometry-work-budget-exhausted")


if __name__ == "__main__":
    unittest.main()
