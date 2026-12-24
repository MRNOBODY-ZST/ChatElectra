"""Synthetic LCEDA metric Gerbers and the two existing calibration exports."""

from contextlib import redirect_stdout
from importlib.util import find_spec, module_from_spec, spec_from_file_location
from io import StringIO
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
HAS_CAM = find_spec("gerbonara") is not None and find_spec("shapely") is not None
if HAS_CAM:
    script = ROOT / ".agents/skills/review-manufacturing-outputs/scripts/silk_clearance.py"
    spec = spec_from_file_location("silk_clearance", script)
    silk = module_from_spec(spec)
    spec.loader.exec_module(silk)


def flash(ext, x):
    return f"""G04 Layer: {silk.LAYERS[ext]}*
G04 EasyEDA Pro v4.1.128, 2025-01-01 00:00:00*
G04 Scale: 100 percent, Rotated: No, Reflected: No*
%FSLAX45Y45*%
%MOMM*%
%ADD10C,1.0*%
G75*
G54D10*
G01X{x}Y100000D03*
M02*
"""


@unittest.skipUnless(HAS_CAM, "requires gerbonara and shapely")
class SilkTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "output.zip"
        self.files = {"test." + k: flash(k, x) for k, x in
                      [("GTO", 100000), ("GTS", 300000), ("GBO", 300000), ("GBS", 100000)]}

    def check_cli(self, code, *args):
        with ZipFile(self.path, "w") as z:
            for name, data in self.files.items():
                z.writestr(name, data)
        text = StringIO()
        with redirect_stdout(text):
            result = silk.main([str(self.path), *args])
        report = json.loads(text.getvalue())
        self.assertEqual(result, code, report)
        return report

    def test_same_side_only_and_guard_band(self):
        report = self.check_cli(0)
        for row in report["sides"].values():
            self.assertAlmostEqual(row["gap_mm"], 1)
            self.assertEqual(row["overlap_mm2"], 0)
        self.check_cli(2, "--min-mm", "1")
        self.check_cli(1, "--min-mm", "1.01")
        for value in ("nan", "inf", "-1"):
            self.check_cli(2, "--min-mm", value)

    def test_bottom_overlap_union_not_sum(self):
        self.files["test.GBO"] = flash("GBO", 100000).replace(
            "M02*", "G01X100000Y100000D03*\nM02*")
        sides = self.check_cli(1)["sides"]
        self.assertEqual(sides["top"]["status"], "clear")
        self.assertAlmostEqual(sides["bottom"]["overlap_mm2"], math.pi/4, delta=0.0001)
        self.assertIsNotNone(sides["bottom"]["contact_bounds_mm"])

    def test_missing_and_duplicate_extension(self):
        self.files["extra.gbo"] = self.files["test.GBO"]
        self.check_cli(2)
        del self.files["extra.gbo"], self.files["test.GBS"]
        self.check_cli(2)

    def test_dialect_and_export_identity(self):
        orig = self.files["test.GTO"]
        for old, new in [("MOMM", "MOIN"), ("FSLAX", "FSLIX"), ("No", "Yes"),
                         ("TopSilkscreen", "BottomSilkscreen"), ("2025", "2024"),
                         ("G75*", "%LPC*%"), ("G75*", "%IPNEG*%"), ("G75*", "G91*"),
                         ("G75*", "%LMX*%"), ("M02*", ""), ("D03*", "D02*"),
                         ("G75*", "G75*\n%MOMM*%"), ("M02*", "G36*\nM02*")]:
            with self.subTest(replacement=new):
                self.files["test.GTO"] = orig.replace(old, new)
                self.check_cli(2)

    def test_arc_and_rotation(self):
        for cw in (True, False):
            pts = list(silk.arc_points((1, 0), (0, 1), (0, 0), cw))
            self.assertEqual(pts[-1], (0, 1))
            self.assertEqual(pts[1][1] < 0, cw)
        with self.assertRaises(ValueError):
            list(silk.arc_points((1, 0), (0, 2), (0, 0), False))
        rect = silk.geometry(silk.gp.Rectangle(1, 1, 2, 0.2, math.pi/4))
        self.assertAlmostEqual(rect.area, 0.4)
        self.assertTrue(rect.contains(silk.Point(1.6, 1.6)))
        self.assertFalse(rect.contains(silk.Point(1.6, 0.4)))

    def test_prior_calibration_exports(self):
        results = ROOT / "evaluation/AgenticPCBDesignBenchmark/Results"
        for rev in ("04", "05"):
            path = results / f"L3-STM32F411-Run{rev}/Gerber.zip"
            with self.subTest(revision=rev):
                sides = silk.audit(path)["sides"]
                # Run04 README and Run05 Assembly document both raw overlaps.
                self.assertAlmostEqual(sides["top"]["overlap_mm2"], 0.0225, places=4)
                self.assertAlmostEqual(sides["bottom"]["overlap_mm2"], 0.0288, places=4)


if __name__ == "__main__":
    unittest.main()
