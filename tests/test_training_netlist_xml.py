"""Synthetic KiCad export fixtures. No vendor project or local paths required."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / ".agents/skills/review-imported-netlist/scripts/compare_netlists.py"
XML = """<export version="E"><components>
<comp ref="U1"><units>
<unit name="A"><pins><pin num="1"/></pins></unit>
<unit name="B"><pins><pin num="2"/></pins></unit>
</units></comp>
<comp ref="J1"><units><unit name="A"><pins><pin num="A1"/></pins></unit></units></comp>
</components><nets>
<net code="1" name="A&amp;B"><node ref="U1" pin="1" pintype="input"/>
<node ref="J1" pin="A1" pintype="passive"/></net>
<net code="2" name="solo"><node ref="U1" pin="2" pintype="output+no_connect"/></net>
</nets></export>"""


class NetlistXML(unittest.TestCase):
    def compare(self, host, *args):
        with tempfile.TemporaryDirectory() as folder:
            source, dest = Path(folder) / "source.xml", Path(folder) / "host.net"
            source.write_text(XML, encoding="utf-8-sig")
            dest.write_text(host, encoding="utf-8")
            proc = subprocess.run([sys.executable, "-B", str(SCRIPT), str(source), str(dest), *args],
                                  capture_output=True)
            return proc.returncode, json.loads(proc.stdout)

    def test_multisection_match_and_rename(self):
        code, report = self.compare(XML)
        self.assertEqual((code, report["status"], report["sameNameAndMembers"]), (0, "match", 2))
        self.assertTrue(report["explicitNoConnectMatch"])
        self.assertEqual(report["source"]["explicitNoConnect"], [["U1", "2"]])
        code, report = self.compare(XML.replace("A&amp;B", "ALT"))
        self.assertEqual((code, report["status"]), (1, "equivalent-groups-with-renamed-nets"))
        self.assertEqual(report["renamedWithIdenticalMembers"][0]["sourceNet"], "A&B")

    def test_marker_loss_is_visible_even_when_members_match(self):
        code, report = self.compare(XML.replace("+no_connect", ""))
        self.assertEqual((code, report["status"], report["sameNameAndMembers"]), (1, "different", 2))
        self.assertFalse(report["explicitNoConnectMatch"])
        self.assertEqual(report["host"]["explicitNoConnect"], [])

    def test_other_formats_do_not_supply_markers(self):
        code, report = self.compare(json.dumps({"sch": [
            {"ref": "U1", "uid": "u", "pins": [["1", "A&B"], ["2", "solo"]]},
            {"ref": "J1", "uid": "j", "pins": [["A1", "A&B"]]},
        ]}))
        self.assertEqual((code, report["status"]), (0, "match"))
        self.assertIsNone(report["explicitNoConnectMatch"])

    def test_incomplete_exports(self):
        for text in (
            XML[:-5], '<!DOCTYPE export [<!ENTITY a "b">]>' + XML,
            XML.replace('version="E"', 'version="D"'),
            XML.replace("<nets>", "<nets/><nets>"),
            XML.replace('name="B"', 'name="A"'),
            XML.replace('num="2"', 'num="1"'),
            XML.replace('pin="2"', 'pin="1"'),
            XML.replace('pin="A1"', 'pin="A2"'),
            XML.replace('code="1"', 'code="2"'),
            XML.replace('name="solo"', 'name="A&amp;B"'),
            XML.replace('<node ref="J1" pin="A1" pintype="passive"/>', ""),
            XML.replace('pintype="input"', 'pintype="input+no_connect"'),
            XML.replace('pintype="passive"', ""),
            XML.replace("</nets>", '<net code="3" name="orphan"/></nets>'),
            XML.replace("</net>", "<ignored/></net>"),
        ):
            with self.subTest(host=text):
                code, report = self.compare(text)
                self.assertEqual((code, report["status"], report["input"]), (2, "incomplete", "host"))
        self.assertEqual(self.compare(XML, "--host-at", "/nets")[0], 2)
