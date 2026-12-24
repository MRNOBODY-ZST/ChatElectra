"""Synthetic metric LCEDA layers, different mask radius and an incorrect unit."""
from contextlib import redirect_stdout
from importlib.util import find_spec
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

HAS_CAM = all(find_spec(k) is not None for k in ("gerbonara", "shapely"))
if HAS_CAM:
    scripts = Path(__file__).resolve().parents[1] / ".agents/skills/review-manufacturing-outputs/scripts"
    sys.path.insert(0, str(scripts))
    try:
        import roundrect_radius as check
    finally:
        sys.path.pop(0)


def fixture(layer, diameter):
    # Orthogonal centre strips with four circular caps. No production artwork.
    return f"""G04 Layer: {layer}*
G04 EasyEDA Pro v4.1.128, 2025-02-01 10:00:00*
G04 Scale: 100 percent, Rotated: No, Reflected: No*
%FSLAX45Y45*%
%MOMM*%
%AMRoundRect*1,1,$1,0.3,0.2*1,1,$1,-0.3,0.2*1,1,$1,0.3,-0.2*1,1,$1,-0.3,-0.2*21,1,0.6,0.4+$1,0,0,0*21,1,0.6+$1,0.4,0,0,0*%
%ADD10RoundRect,{diameter}*%
G75*
G54D10*
G01X200000Y300000D03*
M02*
"""


@unittest.skipUnless(HAS_CAM, "requires gerbonara and shapely")
class RadiusTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.files = {"p.GTL": fixture("TopLayer", "0.16"),
                      "p.GTP": fixture("TopPasteMaskLayer", "0.16"),
                      "p.GTS": fixture("TopSolderMaskLayer", "0.24")}
        self.pads = [{"id": "X1.7", "center_mm": [2, 3],
                      "radius_mm": {"GTL": .08, "GTP": .08, "GTS": .12}}]

    def run_cli(self, expected, *options):
        path = self.folder / "panel.zip"
        data = self.folder / "targets.json"
        data.write_text(json.dumps(self.pads), encoding="utf-8")
        with ZipFile(path, "w") as z:
            for key, value in self.files.items():
                z.writestr(key, value)
        output = StringIO()
        with redirect_stdout(output):
            result = check.main([str(path), str(data), *options])
        report = json.loads(output.getvalue())
        self.assertEqual(result, expected, report)
        return report

    def test_mixed_polygon_and_round_flashes(self):
        macro = "%AMPolygonMacro1*4,1,5,0,0,1,0,1,1,0.5,0.5,0,1,0,0,0*%"
        add = "%ADD11PolygonMacro1*%"
        base = self.files["p.GTL"].replace("M02*", "G54D11*\nG01X600000Y300000D03*\nM02*")

        def layer(definition, aperture=add):
            return base.replace("G75*", f"{definition}\n{aperture}\nG75*")

        self.files["p.GTL"] = layer(macro)
        self.run_cli(0)
        for invalid in (macro.replace("4,1,5", "4,0,5"), macro.replace("4,1,5", "4,1,4"),
                        macro.replace("0.5", "$1"), macro.replace(",0*%", ",90*%"),
                        macro.replace("0,0,0*%", "1,0,0*%"), macro + "\n" + macro,
                        macro.replace("1,0,1,1", "1,1,1,0")):
            with self.subTest(invalid=invalid):
                self.files["p.GTL"] = layer(invalid)
                self.run_cli(2)
        for invalid in (add.replace("1*", "2*"), add.replace("1*", "1,2*")):
            self.files["p.GTL"] = layer(macro, invalid)
            self.run_cli(2)

    def test_radius_not_diameter(self):
        r = self.run_cli(0)
        self.assertEqual(len(r["checks"]), 3)
        self.assertAlmostEqual(r["checks"][0]["measured_mm"], .08)
        self.files["p.GTP"] = fixture("TopPasteMaskLayer", "0.016")
        bad = self.run_cli(1)
        self.assertEqual([c["layer"] for c in bad["checks"] if not c["match"]], ["GTP"])

    def test_missing_duplicate_and_wrong_position(self):
        self.files["extra.gtl"] = self.files["p.GTL"]
        self.run_cli(2)
        del self.files["extra.gtl"]
        self.pads[0]["center_mm"][0] += .1
        self.run_cli(2)
        self.pads[0]["center_mm"][0] = 2
        del self.files["p.GTP"]
        self.run_cli(2)

    def test_ambiguous_or_unsupported(self):
        old = self.files["p.GTS"]
        for a, b in [("MOMM", "MOIN"), ("G75*", "%LPC*%"), ("2025", "2024"),
                     ("M02*", "G01X200000Y300000D03*\nM02*"),
                     ("0.3,-0.2*", "0.3,-0.1*"), ("21,1,0.6,", "21,1,0.5,"),
                     ("TopSolderMaskLayer", "TopLayer"), ("M02*", "")]:
            with self.subTest(change=b):
                self.files["p.GTS"] = old.replace(a, b)
                self.run_cli(2)

    def test_bad_inputs(self):
        with self.assertRaises(ValueError):
            check.unique_fields([("GTP", 0.1), ("GTP", 0.03)])
        for tol in ("-1", "nan", "inf"):
            self.run_cli(2, "--tolerance-mm", tol)
        self.pads *= 2
        self.run_cli(2)
        self.pads = self.pads[:1]
        self.pads[0]["radius_mm"]["GTL"] = True
        self.run_cli(2)
        self.pads = []
        self.run_cli(2)

    def test_bottom_only_and_negative_origin(self):
        self.files = {"b.GBP": fixture("BottomPasteMaskLayer", "0.14").replace("X200", "X-200")}
        self.pads = [{"id": "Q9.2", "center_mm": [-2, 3], "radius_mm": {"GBP": .07}}]
        self.run_cli(0)
        self.pads.append({"id": "Q9.1", "center_mm": [-2.000001, 3], "radius_mm": {"GBP": .07}})
        self.run_cli(2)


if __name__ == "__main__":
    unittest.main()
