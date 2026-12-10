from decimal import Decimal
from fractions import Fraction
import math
import unittest
from unittest.mock import patch

from arc_chords import flatten_arc


def center_radius(a, b, angle):
    # Independent reference constructed from the endpoint chord and its circle
    # center, rather than the bulge subdivision used by the implementation.
    theta = math.radians(angle)
    dx, dy = b[0]-a[0], b[1]-a[1]
    cot = 1 / math.tan(theta/2)
    center = (a[0]+b[0]-dy*cot)/2, (a[1]+b[1]+dx*cot)/2
    return center, math.dist(a, center), math.atan2(a[1]-center[1], a[0]-center[0])


def distance_to_segment(p, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    t = max(0, min(1, ((p[0]-a[0])*dx + (p[1]-a[1])*dy)/(dx*dx+dy*dy)))
    return math.hypot(p[0]-a[0]-t*dx, p[1]-a[1]-t*dy)


class ArcChords(unittest.TestCase):
    def test_minor_major_orientation_and_bidirectional_error(self):
        a, b = (-173, 86), (601, 229)
        for angle in (32.375, -90, 179.999999, -180, 180.000001, 275.25, -348.75):
            with self.subTest(degrees=angle):
                points, bound = flatten_arc(a, b, angle, 6)
                self.assertEqual((points[0], points[-1]), (a, b))
                self.assertLessEqual(bound, 6)
                self.assertGreater(bound, 0)
                center, radius, start = center_radius(a, b, angle)
                theta = math.radians(angle)
                arcs = [(center[0]+radius*math.cos(start+theta*i/512),
                         center[1]+radius*math.sin(start+theta*i/512)) for i in range(513)]
                segments = list(zip(points, points[1:]))
                arc_to_chain = max(min(distance_to_segment(p, s, t) for s, t in segments) for p in arcs)
                self.assertLessEqual(arc_to_chain, bound + 1e-9)
                last = 0
                for s, t in segments:
                    for i in range(1, 13):
                        p = (s[0] + (t[0]-s[0])*i/12, s[1] + (t[1]-s[1])*i/12)
                        phase = (math.copysign(1, theta)*(math.atan2(p[1]-center[1], p[0]-center[0])-start)) % math.tau
                        self.assertGreaterEqual(phase + 1e-9, last)
                        last = phase
                        if phase <= abs(theta):
                            poly_to_arc = abs(math.dist(p, center)-radius)
                        else:
                            poly_to_arc = min(math.dist(p, a), math.dist(p, b))
                        self.assertLessEqual(poly_to_arc, bound + 1e-9)
                self.assertAlmostEqual(last, abs(theta), places=9)

    def test_major_semicircle_and_signed_bulge(self):
        a, b = (0, 0), (200, 0)
        minor, _ = flatten_arc(a, b, 90, 1)
        major, _ = flatten_arc(a, b, 270, 1)
        reverse, _ = flatten_arc(a, b, -270, 1)
        self.assertIn((100, -41), minor)
        self.assertIn((100, -241), major)
        self.assertIn((100, 241), reverse)
        self.assertGreater(max(x for x, _ in major), 200)
        half, err = flatten_arc(a, b, Fraction(-180), 2)
        self.assertIn((100, 100), half)
        self.assertLessEqual(err, 2)

    def test_tiny_and_near_full_sweeps(self):
        a, b = (0, 0), (10_000, 0)
        for tiny in (math.nextafter(0.0, 1.0), Decimal("-1e-120")):
            self.assertEqual(flatten_arc(a, b, tiny, 1), ([a, b], 1))
        # Just below the largest binary64 sweep less than a full turn.
        near = math.nextafter(360.0, 0.0)
        chain, error = flatten_arc((0, 0), (1, 0), near, 10**13)
        self.assertGreater(len(chain), 3)
        self.assertGreater(-min(y for _, y in chain), 10**15)
        self.assertLessEqual(error, 10**13)
        with self.assertRaisesRegex(ValueError, "precision"):
            flatten_arc(a, b, Fraction(360) - Fraction(1, 2**350), 1000)

    def test_translation_on_pcb_grid_and_scale(self):
        a, b = (1, 4), (9, 16)
        scale = 1 << 80
        first = tuple(i*scale for i in a)
        last = tuple(i*scale for i in b)
        shift = 1 << 135
        offset = lambda p: (p[0]+shift, p[1]-shift)
        regular, error = flatten_arc(first, last, -221, scale//200)
        translated, far_error = flatten_arc(offset(first), offset(last), -221, scale//200)
        self.assertEqual([offset(p) for p in regular], translated)
        self.assertEqual(error, far_error)
        double, bound = flatten_arc(tuple(2*x for x in first), tuple(2*x for x in last), -221, scale//100)
        self.assertEqual(len(double), len(regular))
        for (x, y), (scaled_x, scaled_y) in zip(regular, double):
            self.assertLessEqual((2*x - scaled_x)**2 + (2*y - scaled_y)**2, 4)
        self.assertLessEqual(bound, scale//100)

    def test_limits_and_indeterminate_inputs(self):
        with patch("arc_chords.MAX_CHORDS", 8), self.assertRaisesRegex(ValueError, "budget"):
            flatten_arc((0, 0), (1_000_000, 0), 180, 1)
        with patch("arc_chords.MAX_DEPTH", 1), self.assertRaisesRegex(ValueError, "budget"):
            flatten_arc((0, 0), (1_000_000, 0), 90, 1)
        for invalid in (0, 360, -360, math.inf, math.nan, True, "45"):
            with self.subTest(sweep=invalid), self.assertRaises(ValueError):
                flatten_arc((0, 0), (2, 3), invalid, 1)
        for a, b, tol in (((0, 0), (0, 0), 1), ((0.5, 0), (2, 0), 1),
                          ((1 << 220, 0), (4, 0), 1), ((0, 0), (3, 2), 0)):
            with self.subTest(inputs=(a, b, tol)), self.assertRaises(ValueError):
                flatten_arc(a, b, 45, tol)


if __name__ == "__main__":
    unittest.main()
