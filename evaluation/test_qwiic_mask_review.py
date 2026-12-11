import json
from importlib.util import find_spec
import unittest
from zipfile import ZipFile

from drill_source_eagle import extract_holes
from qwiic_mask_review import review, register_panel, outline_bounds, source_artwork, FIXTURE


@unittest.skipUnless(find_spec("gerbonara") and find_spec("shapely"),
                     "install gerbonara==1.5.0 and shapely==2.1.2 for mask review")
class QwiicMaskReviewTests(unittest.TestCase):
    def test_replays_frozen_panel_and_two_lceda_exports(self):
        result = review()
        self.assertEqual(result["panelHoles"], 826)
        self.assertEqual(result["registeredDrills"], 59)
        self.assertEqual(json.loads(json.dumps(result)), json.loads((FIXTURE/"mask-review/results.json").read_bytes()))
        for side in ("Top","Bottom"):
            layer = result["sides"][side]
            self.assertAlmostEqual(layer["wholeBoard"]["explicitVsUnmodified"]["missingOpeningMm2"], 1.34983, places=4)
            targets = {row["id"]:row for row in layer["holes"] if "sourceArtwork" in row}
            self.assertEqual(len(targets), 8)
            self.assertTrue(all(row["stop"] == "no" for row in targets.values()))
            expected = {"SW1/pad/M1","SW1/pad/M2"}
            if side=="Top":
                expected.update(f"J7/pad/{n}" for n in range(1,7))
            self.assertEqual({row["id"] for row in targets.values() if row["sourceArtwork"]}, expected)
        j7 = [row for row in result["sides"]["Bottom"]["holes"] if row["id"].startswith("J7/")]
        self.assertTrue(all(row["drillDiskOpeningFraction"]["panel"] == 0 for row in j7))
        self.assertTrue(all(row["drillDiskOpeningFraction"]["unmodified"] == 1 for row in j7))

    def test_result_is_stable_at_finer_arc_tessellation(self):
        coarse = json.loads((FIXTURE/"mask-review/results.json").read_bytes())
        fine = review(256)
        for side in ("Top","Bottom"):
            for key in ("kicad","unmodified","explicit"):
                for metric in ("missingOpeningMm2","excessOpeningMm2"):
                    self.assertLess(abs(coarse["sides"][side]["wholeBoard"][key][metric] -
                                        fine["sides"][side]["wholeBoard"][key][metric]), 0.001)

    def test_panel_with_one_moved_hole_and_enabled_automatic_mask_are_rejected(self):
        with ZipFile(FIXTURE/"evidence.zip") as z:
            raw = z.read("upstream/Qwiic Twist.brd")
        with ZipFile(FIXTURE/"mask-review/reference.zip") as z:
            drill = z.read("panel/Qwiic Twist-Panel.TXT")
        broken = drill.replace(b"X3175Y5375", b"X3178Y5375", 1)
        self.assertNotEqual(broken,drill)
        with self.assertRaisesRegex(ValueError, "Unregistered panel drill"):
            register_panel(broken, extract_holes(raw)["rows"], outline_bounds(raw))
        with self.assertRaisesRegex(ValueError, "stop=no"):
            source_artwork(raw.replace(b'drill="2.1" stop="no"', b'drill="2.1" stop="yes"'))


if __name__ == "__main__":
    unittest.main()
