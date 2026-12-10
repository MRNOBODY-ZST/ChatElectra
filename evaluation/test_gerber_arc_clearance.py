"""Entire-arc upper witnesses for production reviews, including rounded Gerber I/J offsets."""

import unittest

from gerber_pour_distance import measure


def arc(start, end, clockwise=False):
    squared_radii = sorted(x * x + y * y for x, y in (start, end))
    return {
        "status": "parsed",
        "objects": [
            {
                "shape": "round-arc",
                "polarity": "dark",
                "sourceLine": 77,
                "diameterNm": 20_000,
                "startNm": start,
                "endNm": end,
                "centerNm": (0, 0),
                "radiusSquaredRangeNm2": squared_radii,
                "clockwise": clockwise,
                "fullCircle": start == end,
            }
        ],
    }


class ArcClearance(unittest.TestCase):
    def test_closest_point_inside_quadrant_far_from_both_caps(self):
        # The trace begins on the 3:4 ray at radius 1.1 mm. Its nearest
        # centerline point is exactly 100,000 nm from this 1 mm arc.
        geometry = arc((1_000_000, 0), (0, 1_000_000))
        result = measure(geometry, (660_000, 880_000), (666_000, 888_000), 20_000, refine_arc_upper=True)
        self.assertLessEqual(result["lowerNm"], 80_000)
        self.assertGreaterEqual(result["upperNm"], 80_000)
        self.assertLessEqual(result["upperNm"] - result["lowerNm"], 21)
        self.assertEqual(result["upperWitness"]["witness"], "bounded-point-on-arc")
        self.assertLess(result["arcBoxesChecked"], 2_000)

    def test_clockwise_major_sweep_and_endpoint_radius_rounding(self):
        geometry = arc((0, 1_000_010), (-1_000_000, 0), clockwise=True)
        result = measure(geometry, (660_000, 880_000), (666_000, 888_000), 20_000, refine_arc_upper=True)
        # At the 3:4 direction the emitted point can be anywhere between these
        # two radii. A monotone radius can complete its transition on either side
        # of that ray, so the interval must cover each limiting clearance.
        self.assertLessEqual(result["lowerNm"], 79_990)
        self.assertGreaterEqual(result["upperNm"], 80_000)
        self.assertLessEqual(result["upperNm"] - result["lowerNm"], 35)
        self.assertEqual(result["upperWitness"]["sourceLine"], 77)
