"""Check the explicit-decimal LCEDA and KiCad Excellon subsets against programs and control cases."""
import io
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"evaluation"))
from drill_excellon import read_drills


KICAD = """M48
; FORMAT={-:-/ absolute / inch / decimal}
; #@! TF.FileFunction,Plated,1,2,PTH
FMAT,2
INCH
T1C0.0157
T2C0.0236
%
G90
G05
T1
X1.25Y-1.5
T2
G00X3.9579Y-6.3483
M15
G01X3.9579Y-6.4034
M16
G05
T1
X1.0Y2.0
T0
M30"""

LCEDA = """;TYPE=NON_PLATED
;Layer: NPTH_Through
M48
METRIC,LZ,0000.00000
T01C0.60000
T02C1.20000
%
G05
G90
T01
X25.0Y-30.1
T02
X3.1Y5.2G85X2.3Y4.2
M30"""


class ExcellonPrograms(unittest.TestCase):
    def test_kicad_explicit_inches_round_and_routed_slot(self):
        r = read_drills(KICAD.encode(), "board-PTH.drl")
        self.assertEqual((r["role"],r["dialect"],r["plating"]), ("primary","KiCad-inch","PTH"))
        hole, slot, resumed = r["rows"]
        self.assertEqual(hole["id"], "board-PTH.drl#1")
        self.assertAlmostEqual(hole["pointMm"][0], 31.75)
        self.assertAlmostEqual(hole["pointMm"][1], -38.1)
        self.assertAlmostEqual(hole["diameterMm"], .0157*25.4)
        self.assertEqual((slot["pointMm"],slot["endMm"]), ([3.9579*25.4,-6.3483*25.4], [3.9579*25.4,-6.4034*25.4]))
        self.assertEqual([v["tool"] for v in r["rows"]], [1,2,1])
        self.assertNotIn("endMm", resumed)
        npth = KICAD.replace("Plated,1,2,PTH", "NonPlated,1,2,NPTH")
        self.assertEqual(read_drills(npth.encode(),"npth.drl")["plating"], "NPTH")

    def test_lceda_metric_round_and_g85_slot(self):
        r = read_drills(LCEDA.encode(), "hole.drl")
        self.assertEqual((r["role"], r["dialect"], r["plating"]), ("primary","LCEDA-metric","NPTH"))
        a, b = r["rows"]
        self.assertEqual((a["pointMm"],a["diameterMm"],a["plating"]), ([25,-30.1],.6,"NPTH"))
        self.assertEqual((b["pointMm"],b["endMm"],b["diameterMm"]), ([3.1,5.2],[2.3,4.2],1.2))
        self.assertNotIn("endMm", a)

    def test_malformed_or_contradictory_modes(self):
        cases = [(KICAD, "INCH", "METRIC,LZ"), (LCEDA, "METRIC,LZ,0000.00000", "METRIC,TZ,0000.00000"),
                 (KICAD, "G90", "G91"), (LCEDA, "G90", ""),
                 (KICAD, "T1\nX1.25", "T1\nM71\nX1.25"), (LCEDA, "T01\nX25", "T01\nG91\nX25"),
                 (LCEDA, "T01\nX25", "T01\nINCH\nX25"),
                 (KICAD, "1,2,PTH", "1,3,PTH"), (LCEDA, "NPTH_Through", "NPTH_Blind"),
                 (LCEDA, "NON_PLATED", "PLATED"), (LCEDA, "%\n", "%\n;Layer: PTH_Through\n"),
                 (KICAD, "FMAT,2", "; FORMAT={-:-/ incremental / mm / decimal}\nFMAT,2"),
                 (KICAD, "FMAT,2", ";TYPE=NON_PLATED\nFMAT,2"),
                 (LCEDA, "M48", "; #@! TF.FileFunction,Plated,1,2,PTH\nM48"),
                 (KICAD, "X1.25Y-1.5", "X125Y-150"), (LCEDA, "X25.0Y-30.1", "X25.0")]
        for data, before, after in cases:
            with self.subTest(before=before, after=after), self.assertRaises(ValueError):
                read_drills(data.replace(before, after).encode(), "bad.drl")

    def test_tools_and_slot_sequence_fail_closed(self):
        cases = [(LCEDA, "T02C1.20000", "T1C1.20000"), (KICAD, "T2C0.0236", "T2C0.0"),
                 (KICAD, "T1\nX1.25", "X1.25"), (LCEDA, "T02\nX3", "T99\nX3"),
                 (KICAD, "M15", "M16"), (KICAD, "M16\nG05", "M16"),
                 (KICAD, "G01X3.9579Y-6.4034", "G01X3.9579Y-6.3483"),
                 (LCEDA, "G85X2.3Y4.2", "G85X3.1Y5.2"), (LCEDA, "M30", ""),
                 (KICAD, "T2\nG00", "T0\nG00"),
                 (LCEDA, "X3.1Y5.2G85X2.3Y4.2", "G00X3.1Y5.2\nM15\nG01X2.3Y4.2\nM16\nG05"),
                 (KICAD, "G00X3.9579Y-6.3483\nM15\nG01X3.9579Y-6.4034\nM16\nG05",
                  "X3.9579Y-6.3483G85X3.9579Y-6.4034")]
        for data,before,after in cases:
            with self.subTest(before=before, after=after), self.assertRaises(ValueError):
                read_drills(data.replace(before,after).encode(), "bad.drl")

    def test_primary_and_via_supplement_keep_overlapping_raw_hits(self):
        main = LCEDA.replace("NON_PLATED","PLATED").replace("NPTH_Through","PTH_Through")
        main = main.replace("T02\nX3.1Y5.2G85X2.3Y4.2", "X25.0Y-30.1")
        extra = main.replace(";Layer: PTH_Through",";Layer: PTH_Through_Via")
        core = read_drills(main.encode(),"main.drl")
        vias = read_drills(extra.encode(),"via.drl")
        self.assertEqual((core["role"], vias["role"]), ("primary","via-only"))
        raw = [*core["rows"], *vias["rows"]]
        self.assertEqual(len({r["id"] for r in raw}), 4)
        self.assertEqual({tuple(r["pointMm"]) for r in raw}, {(25,-30.1)})

    def test_archived_esp32_through_drill_members(self):
        archive = ROOT/"evaluation"/"esp32-poe-drills"/"evidence.zip"
        if not archive.exists():
            self.skipTest("ESP32-PoE drill archive unavailable")
        with ZipFile(archive) as z:
            vendor = [read_drills(z.read(n), n) for n in z.namelist() if n.endswith(".drl")]
            with ZipFile(io.BytesIO(z.read("native/gerber.zip"))) as g:
                native = [read_drills(g.read(n), n) for n in g.namelist() if n.lower().endswith(".drl")]
        self.assertEqual({r["plating"]: len(r["rows"]) for r in vendor}, {"NPTH":10,"PTH":299})
        self.assertEqual(sum("endMm" in h for r in vendor for h in r["rows"]), 6)
        self.assertEqual({(r["role"],r["plating"]): len(r["rows"]) for r in native},
                         {("primary","PTH"):299, ("primary","NPTH"):10, ("via-only","PTH"):234})
        self.assertEqual(sum("endMm" in h for r in native for h in r["rows"]), 6)


if __name__ == "__main__":
    unittest.main()
