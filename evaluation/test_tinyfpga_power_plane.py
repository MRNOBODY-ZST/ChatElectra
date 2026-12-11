"""Failures must be visible when a fill neck, drill, layer or fanout is missing."""

import json
import unittest
from copy import deepcopy
from zipfile import ZipFile

from tinyfpga_power_plane import (CASE, CORRIDORS, FANOUT, PCB_NAME, RESULT, branch_upper_bound,
                                 measure_corridor, pt, review, source_copper)


class PowerPlaneTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ZipFile(CASE/"project-input.zip") as archive:
            cls.source = source_copper(archive.read(PCB_NAME))

    def test_frozen_report(self):
        report = json.loads((RESULT/"power-plane/report.json").read_bytes())
        self.assertEqual(json.loads(json.dumps(review())), report)
        self.assertEqual(report["targetLineComparison"]["matched"], 139)
        self.assertEqual([r["certifiedWidthLowerMm"] for r in report["sourceInnerPlaneWitnesses"]],
                         [0.11733, 0.043658])
        self.assertEqual([r["nativeVia"] for r in report["frontFanouts"].values()], ["ie850", "ie851", "ie867"])
        self.assertEqual(sorted(report["originalNoConnectionPins"]), sorted(FANOUT))

    def test_missing_fill_is_not_conductivity(self):
        points = list(map(pt, next(iter(CORRIDORS.values()))))
        with self.assertRaisesRegex(ValueError, "Incomplete plane geometry"):
            measure_corridor(points, [], self.source["holes"])

    def test_drill_intersects_path_between_two_inside_endpoints(self):
        points = list(map(pt, next(iter(CORRIDORS.values()))))
        middle = tuple((a+b)//2 for a,b in zip(*points))
        with self.assertRaisesRegex(ValueError, "crosses a fill contour or drill"):
            measure_corridor(points, self.source["contour"], [*self.source["holes"], (middle, middle, 100_000)])

    def test_two_ends_in_copper_but_path_crosses_cutout(self):
        # U-shape with both points inside the arms and a void between them.
        contour = [(0,0), (6,0), (6,6), (4,6), (4,2), (2,2), (2,6), (0,6)]
        with self.assertRaisesRegex(ValueError, "crosses a fill contour or drill"):
            measure_corridor([(1,5),(5,5)], contour, [((99,99),(99,99),1)])

    def test_same_xy_bridge_on_different_layer(self):
        src = deepcopy(self.source)
        a, b = [pt(src["pads"][k]["centerMm"]) for k in ("U1.C6", "U1.C8")]
        src["lines"][823] = (a,b,100000,"F.Cu")
        with self.assertRaisesRegex(ValueError, "overlap across branches"):
            branch_upper_bound(src)
        src["lines"][823] = (a,b,100000,"In1.Cu")
        with self.assertRaisesRegex(ValueError, "Unrepresented source branch"):
            branch_upper_bound(src)


if __name__ == "__main__":
    unittest.main()
