"""Small archived regressions for independently scored PCB routing tasks."""
import shutil
import unittest

from test_pcb_geometry import HAS_GEOMETRY

if HAS_GEOMETRY:
    from evaluation import pcb_bench as bench


@unittest.skipUnless(HAS_GEOMETRY, "requires shapely 2")
class BoardQuality(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = {row["id"]: row for row in bench.tasks()}

    @unittest.skipUnless(shutil.which("node"), "requires node 22+")
    def test_dense_gpio_and_rotated_pad(self):
        self.assertEqual(len(self.work), 89)
        selected = [self.work["L3-STM32F411-Run01/PA8"], self.work["L3-STM32F411-Run05/PA1"]]
        _, results = bench.solve(selected)
        opened, blocked = bench.collect(selected, results)
        self.assertEqual(opened["geometryViolations"], 0)
        self.assertLess(opened["checks"], 2_000_000)
        self.assertAlmostEqual(opened["lengthMm"], 17.366735, places=5)
        self.assertEqual(blocked["reason"], "endpoint-obstructed")
        self.assertNotIn("lengthMm", blocked)
        self.assertEqual(bench.shape_reference(selected[1])["geometryViolations"], 0)

    def test_bad_geometry_and_reference_do_not_score(self):
        task = self.work["L3-STM32F411-Run05/PA1"]
        with self.assertRaisesRegex(ValueError, "wrong endpoints"):
            bench.review(task, [(0, 0), (10, 0)])
        start, end = task["endpoints"]
        with self.assertRaisesRegex(ValueError, "clearance or crossing"):
            bench.review(task, [start, (end[0], start[1]), end])
        # Contract check only. The same solver output is not a human sample.
        current = bench.shape_reference(task)
        sample = dict(pins=task["pins"], layer=1, widthMil=6, sha256=task["space"].board.sha256,
                      reviewEvidence="test only", pointsMil=current["pointsMil"])
        result = bench.compare_reference(task, current, sample)
        self.assertEqual(result["currentMinusReference"]["lengthMm"], 0)
        self.assertIsNone(result["expertGradeVerified"])
        for field, value in (("sha256", "old"), ("widthMil", 5), ("pins", ["wrong"]), ("reviewEvidence", "")):
            with self.assertRaises(ValueError):
                bench.compare_reference(task, current, sample | {field: value})

    def test_zero_drc_does_not_prove_manufacturability_or_timing(self):
        old, new = (bench.archive_metrics(n) for n in ("04", "05"))
        self.assertEqual([old["hostDrc"], new["hostDrc"]], [0, 0])
        self.assertEqual([old["viaDrillToSmdContacts"], new["viaDrillToSmdContacts"]], [8, 0])
        self.assertEqual(new["criticalProjection"]["inside"], 6)
        self.assertEqual(new["usb"]["A"]["layerChanges"], [2, 0])
        self.assertIsNone(new["usb"]["A"]["timingPass"])
        self.assertIsNone(new["manufacturingRelease"])
        self.assertGreater(old["decouplingReturn"]["estimateMm"], new["decouplingReturn"]["estimateMm"])

    def test_fewer_vias_can_make_the_manual_comparison_worse(self):
        result = bench.human_gap()
        self.assertEqual(result["viaDelta"], -1)
        self.assertEqual(result["offPadDeltaMil"], 84.34)
        self.assertEqual(result["bendDelta"], 6)
        self.assertIsNone(result["expertGradeVerified"])
