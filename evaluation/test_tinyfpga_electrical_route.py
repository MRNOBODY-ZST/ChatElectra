import json
import unittest

from review_tinyfpga_electrical_route import TRIAL, review


class RealSchematicRoute(unittest.TestCase):
    def test_cold_read_independently_restores_single_led_segment(self):
        result = review(TRIAL)
        self.assertEqual(result, json.loads((TRIAL / "review.json").read_bytes()))
        self.assertTrue(result["verified"], result["checks"])
        self.assertEqual(result["anchors"], ["ie1063", "ie1067"])
        line, = result["addedCopper"]
        self.assertEqual((line["layer"], line["net"], line["width"]), (1, "LED", 3.937))
        self.assertLess(result["newCopperReadbackDifferences"]["maxAxisMil"], 0.00003)
        self.assertGreater(result["newCopperReadbackDifferences"]["absoluteWidthMil"], 0)
        counts = result["counts"]
        for phase, stage in counts.items():
            original_geometry = phase in ("original", "copy")
            with self.subTest(phase=phase):
                self.assertEqual((stage["commonUids"], stage["schematicEndpoints"], stage["physicalPads"]), (44,224,231))
                self.assertEqual(stage["pageDrawing"]["drawingRecords"], 1816)
                self.assertEqual((stage["rats"],stage["ledRats"]), (2,0) if original_geometry else (3,1))
                self.assertEqual(stage["nativeRecords"], 1721 if original_geometry else 1720)
                self.assertEqual(stage["pcbDrc"]["total"], 19 if original_geometry else 21)
                self.assertEqual(stage["pcbDrc"]["importChanges"], 1)
                self.assertEqual(stage["schDrcRecords"], {"CHECKFLOATPIN":1,"MISSFOOTPRINT":51,"SHOWDANDLING":6})
