"""Geometry and independent frozen-netlist checks for single-sheet legacy KiCad."""
import hashlib
import json
import os
from pathlib import Path
import unittest

from tinyfpga_legacy_schematic import read_connections


LIB = """EESchema-LIBRARY Version 2.4
DEF TEST T 0 40 Y Y 2 L N
DRAW
X IO 1 0 100 0 U 50 50 1 1 B
X IO 2 0 -100 0 U 50 50 2 1 B
ENDDRAW
ENDDEF
DEF GND #PWR 0 40 Y Y 1 L P
ALIAS GROUND
DRAW
X GND 1 0 0 0 U 50 50 1 1 W N
ENDDRAW
ENDDEF"""


def instance(ref, pos, matrix="1 0 0 -1", unit=1, symbol="TEST"):
    x, y = pos
    return f"$Comp\nL {symbol} {ref}\nU {unit} 1 123\nP {x} {y}\n\t{matrix}\n$EndComp"


def sch(*rows):
    return "\n".join(["EESchema Schematic File Version 2", "$Descr A4 10 10", "Sheet 1 1", "$EndDescr",
                      *rows, "$EndSCHEMATC"])


def by_pin(result):
    return {tuple(pin): g for g in result["groups"] for pin in g["pins"]}


class LegacySchematic(unittest.TestCase):
    def test_crossing_and_explicit_junction(self):
        data = [instance("A", (0, 100)), instance("B", (100, 100)), instance("C", (50, 50)),
                instance("D", (50, 150)), "Wire Wire Line\n0 0 100 0", "Wire Wire Line\n50 -50 50 50"]
        open_ = read_connections(sch(*data), LIB)
        self.assertEqual(by_pin(open_)["A","1"]["pins"], [["A","1"], ["B","1"]])
        joined = read_connections(sch(*data, "Connection ~ 50 0"), LIB)
        self.assertEqual(len(by_pin(joined)["A","1"]["pins"]), 4)
        self.assertEqual(read_connections(sch(*data, "Text Label 50 0 0 60 ~ 0\nN"), LIB)["status"], "unknown")

    def test_orientation_unit_and_power_alias(self):
        data = sch(instance("U1", (500, 500), "0 -1 -1 0"), instance("U1", (900, 600), unit=2),
                   instance("#PWR1", (400, 500), symbol="GROUND"), instance("#PWR2", (900, 700), symbol="GND"))
        result = read_connections(data, LIB)
        self.assertEqual(result["status"], "observed", result)
        group = by_pin(result)["U1","1"]
        self.assertEqual(group["labels"], ["GND"])
        self.assertEqual(group["pinLocations"], [{"pin": ["U1","1"], "xy": [400,500]},
                                                 {"pin": ["U1","2"], "xy": [900,700]}])

    def test_labels_keep_isolated_pins_and_reject_unknowns(self):
        comp = [instance("A", (100, 100)), instance("B", (400, 100)), instance("C", (0, 500))]
        labels = ["Text GLabel 100 0 0 50 Input ~ 0\nLED", "Text GLabel 400 0 0 50 Input ~ 0\nLED"]
        result = read_connections(sch(*comp, *labels, "NoConn ~ 0 400"), LIB)
        self.assertEqual(by_pin(result)["A","1"]["pins"], [["A","1"], ["B","1"]])
        self.assertEqual(by_pin(result)["C","1"]["noConnect"], [["C","1"]])
        for entry in ("Wire Bus Line\n0 0 10 0", "Entry Wire Line\n0 0 10 1", "NoConn ~ 100 0",
                      instance("X", (0, 0), symbol="MISSING"), instance("A", (0, 0))):
            with self.subTest(entry=entry):
                result = read_connections(sch(*comp, *labels, entry), LIB)
                self.assertEqual(result["status"], "unknown")
                self.assertTrue(result["unknown"])

    def test_frozen_cached_files_when_available(self):
        cache = Path(os.environ.get("LOCALAPPDATA", Path.home()/".cache"), "ChatElectra", "holdout-v1",
                     "tinyfpga-electrical", "27c97a36958cb65ee7529a5410650d07b9a1a3d2")
        files = [cache/"TinyFPGA-BX.sch", cache/"TinyFPGA-BX-cache.lib"]
        if not all(p.is_file() for p in files):
            self.skipTest("pinned TinyFPGA schematic and symbol library unavailable")
        raw = [p.read_bytes() for p in files]
        self.assertEqual([hashlib.sha256(v).hexdigest() for v in raw],
                         ["274b86a8f7ab0ebb189f8152376e3aacfad540a6abd654af13aa2344ff2d4a16",
                          "e18aad87f8ec9fa743a736e4acd1eba0d15075b86d8489d77af7e424a5b7abab"])
        result = read_connections(*(v.decode("utf8") for v in raw))
        self.assertEqual(result["status"], "observed", result)
        self.assertEqual((result["physicalComponents"], result["physicalPins"], result["groupCount"]), (44, 224, 70))
        # This digest independently enumerates every endpoint set from the frozen Eeschema .net export.
        groups = sorted(g["pins"] for g in result["groups"])
        self.assertEqual(hashlib.sha256(json.dumps(groups, separators=(",", ":")).encode()).hexdigest(),
                         "4b72d860406e607dcc026ee229c8b23fbb719c3ba7d7b4b9fb22a938a2c60af5")
        led = by_pin(result)["D2","2"]
        self.assertEqual((led["labels"], led["pins"], len(led["labelAnchors"]), len(led["wires"])),
                         (["LED"], [["D2","2"], ["J5","3"], ["U1","B3"]], 3, 3))


if __name__ == "__main__":
    unittest.main()
