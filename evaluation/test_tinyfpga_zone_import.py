"""Regression checks for the three-arm, raw-record TinyFPGA zone comparison."""
from decimal import Decimal
import unittest

from review_tinyfpga_zone_import import verify, verify_contour


class ZoneImportTest(unittest.TestCase):
    def test_saved_three_arms(self):
        actual = verify()
        self.assertEqual([v["rats"] for v in actual.values()], [2,0,2])
        self.assertEqual(actual["distinct-timestamps"]["fills"]["+3V3"],
                         {"vertices":1438,"maxAxisErrorNm":1.26,"sourceMotherVertexCounts":[5,12],
                          "nativeMotherVertexCounts":[12],"sourceMotherIndicesPresent":[2]})

    def test_equal_count_can_hide_moved_or_reordered_vertex(self):
        path = [0,0,"L",10,0,5,2,0,0]
        pts = [(0,0),(Decimal("2.54"),0),(Decimal("1.27"),Decimal("-0.508"))]
        self.assertEqual(verify_contour(path,pts)["maxAxisErrorNm"],0)
        with self.assertRaisesRegex(ValueError, "departs"):
            verify_contour([0,0,"L",5,2,10,0,0,0],pts)
        with self.assertRaisesRegex(ValueError, "Unclosed"):
            verify_contour(path[:-1]+[1],pts)


if __name__ == "__main__":
    unittest.main()
