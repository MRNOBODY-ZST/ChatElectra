import importlib.util
import json
from pathlib import Path
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / ".agents/skills/review-imported-netlist/scripts/schematic_wires.py"
SPEC = importlib.util.spec_from_file_location("schematic_wires", PATH)
wires = importlib.util.module_from_spec(SPEC)
try:
    SPEC.loader.exec_module(wires)
except ImportError:
    if importlib.util.find_spec("shapely"):
        raise
    wires = None


def row(kind, uid, **fields):
    return (json.dumps({"type":kind,"id":uid})+"||"+json.dumps(fields)+"|\n").encode()


def line(uid, label, a, b):
    return (row("WIRE",uid)+row("ATTR","attr"+uid,key="NET",parentId=uid,value=label)
            +row("LINE","line"+uid,lineGroup=uid,startX=a[0],startY=a[1],endX=b[0],endY=b[1]))


@unittest.skipUnless(wires, "requires Shapely 2")
class WireGeometry(unittest.TestCase):
    def test_distinguishes_contacts_on_one_page_and_omits_symbols(self):
        data = row("DOCHEAD","s",docType="SYMBOL",uuid="symbol")+line("x","x",(3,2),(3,0))
        data += row("DOCHEAD","first",docType="SCH_PAGE",uuid="page")+line("a","A",(0,0),(10,0))
        data += line("b","B",(2,-1),(2,1))+line("c","A",(5,1),(5,0))
        data += line("d","B",(7,0),(8,0))+line("e","A",(10,0),(11,0))
        data += line("f","A",(0,0),(0,0))
        data += row("DOCHEAD","second",docType="SCH_PAGE",uuid="other")+line("a","A",(3,2),(3,0))
        pages = wires.audit(data, 1)["pages"]
        self.assertEqual(pages["page"]["contacts"], {"cross/different-label":1,"tee/same-label":1,
                                                     "overlap/different-label":1,"ends/same-label":1})
        self.assertEqual(pages["page"]["zeroLengthCount"],1)
        self.assertEqual(pages["page"]["omittedSamples"],3)
        self.assertEqual(pages["other"]["contacts"],{})

    def test_bad_identity_and_nonfinite_geometry_rejected(self):
        doc = row("DOCHEAD","page",docType="SCH_PAGE",uuid="page")
        for data in (b"",doc+doc,doc+line("a","A",(0,0),(float("nan"),2)),doc+row("WIRE","x")*2):
            with self.assertRaises(ValueError):
                wires.audit(data)

    def test_real_tinyfpga_native_page(self):
        path = ROOT/"evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/TinyFPGA-BX-LCEDA.zip"
        with ZipFile(path) as z:
            name, = [p for p in z.namelist() if p.endswith(".esch2")]
            page, = wires.audit(z.read(name))["pages"].values()
        self.assertEqual((page["wires"], page["zeroLengthCount"]), (145,18))
        self.assertEqual(page["segments"] + page["nonWireLines"], 273)
        self.assertEqual(page["unrepresentedWires"], [])
        self.assertEqual(len(page["zeroOnlyWires"]), 18)
