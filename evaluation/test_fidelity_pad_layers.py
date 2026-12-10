"""Check physical layer resolution and ensure absent fields cannot certify a pad."""
import unittest
from xml.etree import ElementTree

from pad_layer_fidelity import compare_net_pin_layers


BOARD = """<board><libraries>
<library name="decoy"><packages><package name="Conn"><smd name="1" layer="1"/></package></packages></library>
<library name="main"><packages><package name="Conn"><smd name="1" layer="16"/><pad name="A" drill="1.016"/>
</package></packages></library></libraries>
<elements><element name="U1" library="main" package="Conn" rot="SMR90"/></elements>
<signals><signal name="N"><contactref element="U1" pad="1"/><contactref element="U1" pad="A"/></signal></signals></board>"""


class PadLayers(unittest.TestCase):
    def setUp(self):
        self.board = ElementTree.fromstring(BOARD)
        self.pins = [{"ref": "U1", "pin": "A", "id": "p1", "layer": 12},
                     {"ref": "U1", "pin": "1", "id": "p2", "layer": 1}]

    def run_check(self):
        return compare_net_pin_layers(self.board, "N", {"reopened": self.pins})

    def test_mirrored_bottom_package_layer_and_multilayer_drill(self):
        report = self.run_check()
        self.assertEqual(report["status"], "verified")
        self.assertEqual(report["sourceLayerCounts"], {"top": 1, "multilayer": 1})
        smd, through = report["sourcePins"]
        self.assertEqual((smd["packageLayer"], smd["side"]), ("16", "top"))
        self.assertEqual(through["sourceDrillMm"], "1.016")

    def test_swapped_layers_and_extra_duplicate_keep_multiplicity(self):
        self.pins[0]["layer"], self.pins[1]["layer"] = 1, 12
        self.pins.append({**self.pins[1], "id": "other"})
        result = self.run_check()["stages"]["reopened"]
        self.assertEqual(result["status"], "mismatch")
        self.assertEqual(result["missing"], [("U1", "1", "top"), ("U1", "A", "multilayer")])
        self.assertEqual(result["extra"].count(("U1", "1", "multilayer")), 2)

    def test_unsupported_layer_missing_probe_or_repeated_id_cannot_pass(self):
        for rows in [None, self.pins + [self.pins[0]], [{**self.pins[0], "layer": 0}], [{**self.pins[0], "layer": True}]]:
            with self.subTest(rows=rows):
                self.assertEqual(compare_net_pin_layers(self.board, "N", {"reopened": rows})["status"], "unverified")
        self.assertEqual(compare_net_pin_layers(self.board, "N", {"reopened": []})["status"], "mismatch")

    def test_unknown_footprint_layer_rotation_or_drill_cannot_pass(self):
        for path, field, invalid in [("elements/element", "rot", "mirror"), ("elements/element", "library", "absent"),
                (".//library[@name='main']//smd", "layer", "4"), (".//pad", "drill", "NaN"),
                (".//library[@name='main']//smd", "rot", "MR90")]:
            with self.subTest(field=field, invalid=invalid):
                board = ElementTree.fromstring(BOARD)
                board.find(path).set(field, invalid)
                self.assertEqual(compare_net_pin_layers(board, "N", {"reopened": self.pins})["status"], "unverified")
