from math import pi
import unittest

from review_tinyfpga_zone_refill import review, signed_area


class RefillTest(unittest.TestCase):
    def test_two_directed_semicircles(self):
        for sign in (-1,1):
            path = [1,0,"ARC",sign*180,-1,0,"ARC",sign*180,1,0]
            self.assertAlmostEqual(signed_area(path),sign*pi*0.254**2,places=12)
        with self.assertRaisesRegex(ValueError,"Open"):
            signed_area([0,0,"L",2,0,2,2])

    def test_saved_paired_refill(self):
        result = review()
        self.assertEqual(result["drcCounts"],[16,18])
        self.assertEqual(result["before"]["+3V3"]["areaMm2"],389.431922)
        self.assertEqual(result["after"]["+3V3"]["areaMm2"],6.128418)
        self.assertEqual(result["after"]["+1V2"]["contours"],3)
        self.assertEqual(result["before"]["GND"],result["after"]["GND"])


if __name__ == "__main__":
    unittest.main()
