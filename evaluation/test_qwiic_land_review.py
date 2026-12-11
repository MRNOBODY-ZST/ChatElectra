import io
from importlib.util import find_spec
import json
import unittest
from zipfile import ZipFile

from drill_excellon import read_drills
from drill_source_eagle import extract_holes
from qwiic_land_review import FIXTURE, check_layer, review, summary
from qwiic_drill_review import review as drill_review


@unittest.skipUnless(find_spec("gerbonara"), "install gerbonara==1.5.0 for CAM land verification")
class QwiicAnnularRingTests(unittest.TestCase):
    def test_four_plots_and_every_explicit_source_diameter(self):
        result = summary(review())
        # Materialize tuples as JSON arrays just as in the saved report.
        self.assertEqual(json.loads(json.dumps(result)), json.loads((FIXTURE/"land-summary.json").read_bytes()))
        for sides in result["stages"].values():
            for layer in sides.values():
                self.assertEqual((layer["features"],layer["explicitDiameters"],layer["matchingExplicitDiameters"]), (55,14,14))
                self.assertEqual([x["minimumFlashRingMm"] for x in layer["groundPads"]], [0.4318,0.254,0.35])

    def test_clear_object_cuts_into_registered_ring(self):
        matches = drill_review()["stages"]["original"]["checks"]["sourceToPrimary"]["matches"]
        pairs = {m["expectedId"]:m["observedId"] for m in matches}
        with ZipFile(FIXTURE/"evidence.zip") as z, ZipFile(io.BytesIO(z.read("original/gerber.zip"))) as g:
            source = extract_holes(z.read("upstream/Qwiic Twist.brd"))
            drills = {}
            for name in ("Drill_PTH_Through.DRL","Drill_NPTH_Through.DRL"):
                drills.update({r["id"]:r for r in read_drills(g.read(name),name)["rows"]})
            raw = g.read("Gerber_TopLayer.GTL")
            # Inject a later clear flash next to J3.1. All original dark pad
            # flashes and the drill tables are byte-for-byte unchanged.
            clipped = raw.replace(b"M02*",b"%LPC*%\nG54D13*\nG01X900000Y127000D03*\nM02*")
            with self.assertRaisesRegex(ValueError,"Clear polarity could clip J3/pad/1"):
                check_layer(clipped,"Top",source,drills,pairs)
            with self.assertRaisesRegex(ValueError,"registration"):
                check_layer(raw,"Bottom",source,drills,pairs)


if __name__ == "__main__":
    unittest.main()
