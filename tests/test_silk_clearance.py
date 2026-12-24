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
class SyntheticZip(unittest.TestCase):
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


class SilkTest(SyntheticZip):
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

    def test_native_rotated_rectangle_pad(self):
        # Positive primitive 21 at the aperture origin, not a layer transform.
        for angle, sign in [(45, 1), (135, -1)]:
            source = flash("GTS", 300000).replace(
                "%ADD10C,1.0*%", "%AMRect*21,1,$1,$2,0,0,$3*%\n"
                f"%ADD10Rect,1.5X0.3X{angle}.0*%")
            with self.subTest(angle=angle):
                shape = silk.layer(source, "GTS")
                self.assertAlmostEqual(shape.area, .45)
                self.assertTrue(shape.contains(silk.Point(3.4, 1 + sign * .4)))
                self.assertFalse(shape.contains(silk.Point(3.4, 1 - sign * .4)))

    def test_rect_definition_and_parameters_are_bounded(self):
        source = flash("GTS", 300000).replace(
            "%ADD10C,1.0*%", "%AMRect*21,1,$1,$2,0,0,$3*%\n%ADD10Rect,1.5X0.3X45.0*%")
        for old, new in [("21,1", "21,0"), ("0,0,$3", "1,0,$3"), ("21,1", "20,1"),
                         ("$3*", "$3*1,1,1,0,0*"), ("1.5X", "0X"), ("X45.0", ""),
                         ("X45.0", "X45.0X2"), ("X45.0", "Xinf"), ("X45.0", "X999"),
                         ("AMRect", "AMRect2"), ("1.5X", "-1.5X"),
                         ("%MOMM*%", "%MOMM*%\n%AMRect*21,1,$1,$2,0,0,$3*%")]:
            with self.subTest(old=old, new=new), self.assertRaises(ValueError):
                silk.layer(source.replace(old, new), "GTS")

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
                report = silk.audit(path, drill_minimum=0)
                drills = report["drills"]
                count = 104 if rev == "04" else 100
                self.assertEqual(drills["via_duplicates"], count)
                self.assertEqual(drills["physical_count"], count + 49)
                self.assertEqual(drills["slots"], 4)
                for row in drills["sides"].values():
                    self.assertEqual((row["status"], row["gap_mm"]), ("conflict", 0))
                sides = report["sides"]
                # Run04 README and Run05 Assembly document both raw overlaps.
                self.assertAlmostEqual(sides["top"]["overlap_mm2"], 0.0225, places=4)
                self.assertAlmostEqual(sides["bottom"]["overlap_mm2"], 0.0288, places=4)


def drill(layer, hits):
    plating = "NON_PLATED" if layer == "NPTH_Through" else "PLATED"
    return f""";TYPE={plating}
;Layer: {layer}
;EasyEDA Pro Client v4.1.128, 2025-01-01 00:00:01
M48
METRIC,LZ,0000.00000
T01C0.40000
%
G05
G90
T01
{hits}
M30"""


class DrillSilkTest(SyntheticZip):
    def setUp(self):
        super().setUp()
        # Via list intentionally precedes the primary list in the ZIP.
        self.files["via.drl"] = drill("PTH_Through_Via", "X1.0Y-0.5\nX3.0Y2.0")
        self.files["primary.DRL"] = drill("PTH_Through", "X1.0Y-0.5")
        self.files["slots.Drl"] = drill("NPTH_Through", "X2.0Y2.25G85X-1.0Y2.25")

    def check_drills(self, code, *argv, gap="0"):
        return self.check_cli(code, "--drill-min-mm", gap, *argv)["drills"]

    def test_round_slot_and_via_clearances_in_both_directions(self):
        self.assertNotIn("drills", self.check_cli(0))
        report = self.check_drills(0)
        self.assertEqual(report["records"], {"PTH": 1, "NPTH": 1, "via-only": 2})
        self.assertEqual((report["physical_count"], report["via_duplicates"], report["slots"]),
                         (3, 1, 1))
        top, bottom = report["sides"]["top"], report["sides"]["bottom"]
        self.assertEqual((top["id"], bottom["id"]), ("NPTH#1", "via-only#2"))
        self.assertEqual(top["by_source"]["PTH"]["via_id"], "via-only#1")
        self.assertAlmostEqual(top["by_source"]["PTH"]["gap_mm"], .8, delta=.00002)
        self.assertAlmostEqual(top["gap_mm"], 1.25 - .5 - .2, delta=.00002)
        self.assertAlmostEqual(bottom["gap_mm"], 1 - .5 - .2, delta=.00002)
        self.assertAlmostEqual(bottom["by_source"]["NPTH"]["gap_mm"],
                               math.hypot(1, 1.25) - .5 - .2, delta=.00002)
        for s in (top, bottom):
            self.assertAlmostEqual(math.dist(*s["nearest_silk_drill_mm"]), s["gap_mm"])

    def test_empty_face_requires_explicit_and_matching_evidence(self):
        original = self.files.copy()
        for side, silk_ext, mask_ext, other in [("bottom", "GBO", "GBS", "top"),
                                                 ("top", "GTO", "GTS", "bottom")]:
            self.files = original.copy()
            args = ("--empty-silk", side)
            key = "test." + silk_ext
            self.check_cli(2, *args)
            empty = "".join(line for line in self.files[key].splitlines(True)
                            if not line.startswith("G01"))
            self.files[key] = empty
            self.check_cli(2)
            self.check_cli(2, "--empty-silk", other)
            self.check_cli(2, *args, "--empty-silk", other)
            self.check_cli(2, *args, *args)
            result = self.check_cli(0, *args, "--drill-min-mm", ".1")
            for sides in (result["sides"], result["drills"]["sides"]):
                self.assertEqual(sides[side], {"status": "confirmed-empty"})
                self.assertEqual(sides[other]["status"], "clear")
                self.assertGreater(sides[other]["gap_mm"], .1)
            self.check_cli(1, *args, "--min-mm", "1.01")
            self.check_cli(2, *args, "--min-mm", "1")
            for bad in (empty.replace("2025", "2024"), empty.replace("M02*", ""),
                        empty.replace("M02*", "G01X123Y456D02*\nM02*"),
                        empty.replace("MOMM", "MOIN"), empty.replace("G75", "G91")):
                self.files[key] = bad
                self.check_cli(2, *args)
            self.files[key] = empty
            self.files["test." + mask_ext] = empty.replace(
                silk.LAYERS[silk_ext], silk.LAYERS[mask_ext])
            self.check_cli(2, *args)
            self.files["test." + mask_ext] = original["test." + mask_ext]
            del self.files[key]
            self.check_cli(2, *args)

    def test_single_sided_drill_conflict_and_missing_table(self):
        self.files["test.GBO"] = flash("GBO", 300000).replace("G01X300000Y100000D03*", "")
        args = ("--empty-silk", "bottom")
        self.check_drills(1, *args, gap=".9")
        del self.files["slots.Drl"]
        self.check_drills(2, *args)
        self.check_drills(0, *args, "--absent-drill", "NPTH")

    def test_generator_version_not_timestamp(self):
        via = self.files["via.drl"]
        self.files["via.drl"] = via.replace("Pro Client", "Pro")
        report = self.check_drills(0)
        self.assertNotEqual(report["gerber_generator"], report["drill_generators"]["via-only"])
        for mismatch in [via.replace("4.1.128", "4.1.127"), via.replace("EasyEDA", "unknown"),
                         via.replace(";TYPE", ";EasyEDA Pro Client v4.1.128, duplicate\n;TYPE")]:
            self.files["via.drl"] = mismatch
            self.assertIn("generator", self.check_drills(2)["reason"])

    def test_minima_and_contact_are_independent(self):
        self.assertEqual(self.check_drills(1, "--min-mm", "1.01")["status"], "clear")
        self.assertEqual(self.check_drills(2, gap=".3")["status"], "review")
        self.assertEqual(self.check_drills(1, gap=".301")["status"], "conflict")
        for gap in ("nan", "inf", "-1"):
            self.check_cli(2, "--drill-min-mm", gap)
        self.files["primary.DRL"] = drill("PTH_Through", "X1.0Y-0.5\nX-1.0Y1.0G85X2.0Y1.0")
        top = self.check_drills(1)["sides"]["top"]
        self.assertEqual((top["id"], top["gap_mm"]), ("PTH#2", 0))
        self.files["via.drl"] = drill("PTH_Through_Via", "X3.0Y1.0")
        self.assertEqual(self.check_drills(1)["sides"]["bottom"]["status"], "conflict")

    def test_nearest_silk_island_and_slot_do_not_depend_on_order(self):
        self.files["test.GTO"] = flash("GTO", 100000).replace(
            "M02*", "G01X900000Y100000D03*\nM02*")
        for a, b in (("8.0", "10.0"), ("10.0", "8.0")):
            self.files["slots.Drl"] = drill("NPTH_Through", f"X{a}Y1.8G85X{b}Y1.8")
            top = self.check_drills(0)["sides"]["top"]
            self.assertAlmostEqual(top["gap_mm"], .1, delta=.00002)
            self.assertAlmostEqual(top["nearest_silk_drill_mm"][1][0], 9, delta=.01)
        self.files["slots.Drl"] = drill("NPTH_Through",
                                         "X8.0Y1.8G85X10.0Y1.8\nX10.0Y1.8G85X8.0Y1.8")
        self.check_drills(2)

    def test_missing_or_empty_requires_independent_evidence(self):
        self.check_cli(2, "--absent-drill", "NPTH")
        self.check_drills(2, "--absent-drill", "NPTH")
        del self.files["slots.Drl"]
        self.files["via.drl"] = drill("PTH_Through_Via", "")
        report = self.check_drills(2)
        self.assertEqual(report["missing_or_empty"], ["NPTH", "via-only"])
        self.assertEqual(report["physical_count"], 1)
        self.check_drills(0, "--absent-drill", "NPTH", "--absent-drill", "via-only")
        del self.files["primary.DRL"]
        self.check_drills(2, "--absent-drill", "PTH", "--absent-drill", "NPTH",
                          "--absent-drill", "via-only")

    def test_conflicting_or_unsupported_drills_keep_mask_results(self):
        via = self.files["via.drl"]
        for old, new in (("0.40000", "0.41000"), ("G90", "G91"), ("M30", ""),
                         ("METRIC,LZ", "INCH,LZ"), ("Y-0.5", "Y-05"),
                         ("X3.0Y2.0", "X1.0Y-0.5"), ("X3.0Y2.0", "X3.0Y2.0G85X4.0Y2.0"),
                         ("X3.0", "X3.000001"), ("X1.0", "X1.00000000000000001"),
                         ("PLATED", "NON_PLATED")):
            with self.subTest(replacement=new):
                self.files["via.drl"] = via.replace(old, new)
                result = self.check_cli(2, "--drill-min-mm", "0")
                self.assertEqual(result["sides"]["top"]["status"], "clear")
                self.assertTrue(result["drills"]["reason"])
        self.files["via.drl"] = via
        self.files["other.drl"] = via
        self.check_drills(2)
        del self.files["other.drl"]
        self.files["slots.Drl"] = drill("NPTH_Through", "X1.0Y-0.5")
        self.check_drills(2)
        self.files["slots.Drl"] = drill("NPTH_Through", "X2.0Y1.0G85X2.0Y1.0")
        self.check_drills(2)
        del self.files["slots.Drl"]
        self.files["Drill_PTH_Through.DRL"] = drill("NPTH_Through", "X1.0Y-3.0")
        self.assertIn("filename", self.check_drills(2)["reason"])


if __name__ == "__main__":
    unittest.main()
