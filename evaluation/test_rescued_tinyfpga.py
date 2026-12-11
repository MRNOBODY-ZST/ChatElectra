import unittest

from review_rescued_tinyfpga import replay


class TinyFpgaSymbolRescue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.observed = replay()

    def test_netlist_before_and_after_lceda(self):
        before, after = self.observed["kicad"], self.observed["lceda"]
        for reading in (before, after):
            self.assertTrue(reading["referenceSetExact"])
            self.assertEqual((reading["componentRecords"], reading["uniquePins"], reading["commonPins"]), (44, 224, 224))
            self.assertEqual(reading["nativeLED"], [["D2", "2"], ["J5", "3"], ["U1", "B3"]])
        self.assertEqual((before["matchingEndpointGroups"], before["exactNetNamesAtPin"]), (70, 196))
        self.assertEqual((after["namedNativeGroups"], after["matchingEndpointGroups"], after["exactNetNamesAtPin"]),
                         (61, 59, 192))
        self.assertEqual(self.observed["zipReturned"], {"returned": None})
        self.assertEqual(self.observed["zipFiles"], [])

    def test_ground_split_and_blank_pins(self):
        groups = self.observed["originalGroundByNativeNet"]
        self.assertEqual(set(groups), {"GND", "$1N66"})
        self.assertEqual(len(groups["GND"]), 31)
        self.assertEqual(groups["$1N66"], [[f"C{i}", "2"] for i in range(1, 5)])
        blank = self.observed["sourceSingletonsWithBlankNativeNet"]
        self.assertEqual(len(blank), 10)
        self.assertEqual(len({p["sourceNet"] for p in blank}), 10)
        self.assertTrue(all(p["kicadNet"].startswith("unconnected-") and p["nativeNet"] == ""
                            and p["sourceNoConnectMarkers"] == [] for p in blank))
        first, second = self.observed["crossings"]
        self.assertTrue(all(row["kicadJunctionPresent"] for row in (first, second)))
        self.assertEqual({e["wire"] for e in first["nativeLineEnds"]}, {"ie1385", "ie1444"})
        self.assertEqual({e["wire"] for e in second["nativeLineEnds"]}, {"ie1385", "ie1360"})
