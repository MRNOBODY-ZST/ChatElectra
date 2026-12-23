"""Exercise symbol, gate, package and physical-pin identities without vendor files."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / ".agents/skills/review-imported-netlist/scripts/compare_netlists.py"
SCH = """<!DOCTYPE eagle SYSTEM "eagle.dtd">
<eagle version="6.5.0"><drawing><schematic>
<libraries><library name="L">
<symbols><symbol name="CELL"><pin name="X"/></symbol>
<symbol name="POWER"><pin name="P" direction="sup"/></symbol>
<symbol name="ART"/></symbols>
<packages><package name="PK"><smd name="1"/><pad name="2"/></package>
<package name="TARGET"><smd name="mark"/></package></packages>
<devicesets>
<deviceset name="DUAL"><gates><gate name="A" symbol="CELL"/><gate name="B" symbol="CELL"/></gates>
<devices><device name="ALT" package="PK"><connects>
<connect gate="A" pin="X" pad="2"/><connect gate="B" pin="X" pad="1"/>
</connects></device></devices></deviceset>
<deviceset name="SUP"><gates><gate name="G" symbol="POWER"/></gates>
<devices><device name=""/></devices></deviceset>
<deviceset name="DOT"><gates><gate name="G" symbol="ART"/></gates>
<devices><device name="" package="TARGET"/></devices></deviceset>
</devicesets></library></libraries>
<parts><part name="U1" library="L" deviceset="DUAL" device="ALT"/>
<part name="P1" library="L" deviceset="SUP" device=""/>
<part name="M1" library="L" deviceset="DOT" device=""/></parts>
<sheets><sheet><instances><instance part="U1" gate="A"/><instance part="U1" gate="B"/>
<instance part="P1" gate="G"/><instance part="M1" gate="G"/></instances>
<nets><net name="V"><segment><pinref part="P1" gate="G" pin="P"/>
<pinref part="U1" gate="A" pin="X"/></segment></net>
<net name="OUT"><segment><pinref part="U1" gate="B" pin="X"/></segment></net></nets>
</sheet></sheets></schematic></drawing></eagle>"""
AFTER = json.dumps({"sch": [{"ref": "U1", "uid": "u", "pins": [["1", "OUT"], ["2", "V"]]}]})


class EagleTest(unittest.TestCase):
    def compare(self, source, host=AFTER):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "input.sch", Path(tmp) / "host.json"
            src.write_text(source, encoding="utf-8")
            dst.write_text(host, encoding="utf-8")
            run = subprocess.run([sys.executable, "-B", str(SCRIPT), str(src), str(dst)], capture_output=True)
            return run.returncode, json.loads(run.stdout)

    def test_physical_pads_and_non_electrical_inventory(self):
        code, report = self.compare(SCH)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["source"]["supplySymbols"], {"P1": "V"})
        self.assertEqual(report["source"]["pinlessGraphicsPads"], {"M1": ["mark"]})
        self.assertEqual(report["source"]["endpoints"], 2)
        self.assertIsNone(report["explicitNoConnectMatch"])

    def test_swapped_pads_do_not_match(self):
        code, report = self.compare(SCH.replace('pad="2"', 'pad="x"').replace(
            'pad="1"', 'pad="2"').replace('pad="x"', 'pad="1"'))
        self.assertEqual(code, 1)
        self.assertEqual(len(report["renamedWithIdenticalMembers"]), 2)

    def test_incomplete_inventory(self):
        for needle, change in [
            ('pad="2"', 'pad="1"'), ('pad="2"', 'pad="2 3"'), ('pin="X"', 'pin="Y"'),
            ('<smd name="1"/>', ''), ('<pin name="X"/>', '<pin name="X"/><pin name="Y"/>'),
            ('<pinref part="U1" gate="A" pin="X"/>', ''),
            ('<instance part="U1" gate="B"/>', ''), ('<sheets>', '<module/><sheets>'),
            ('direction="sup"', 'direction="in"'), ('eagle.dtd', 'other.dtd'),
            ('<sheets>', '<variantdef/><sheets>'), ('<nets>', '<nets/><nets>'),
            ('<net name="OUT">', '<net name="V">'),
            ('<pinref part="P1"', '<pinref part="U1" gate="A" pin="X"/><pinref part="P1"'),
        ]:
            with self.subTest(needle=needle, change=change):
                self.assertIn(needle, SCH)
                code, report = self.compare(SCH.replace(needle, change))
                self.assertEqual((code, report["status"]), (2, "incomplete"))
