import io
from importlib.util import find_spec
import re
import unittest
from zipfile import ZipFile

from review_qwiic_explicit_lands import CHANGED_PLOTS, FIXTURE, compare_plot, review


@unittest.skipUnless(find_spec("gerbonara"), "install gerbonara==1.5.0 for CAM verification")
class ExplicitLandReviewTests(unittest.TestCase):
    def test_four_layers_localize_all_eight_changes_and_all_drills_match(self):
        result = review()
        j7 = {f"J7/pad/{n}" for n in range(1,7)}
        mounts = {"SW1/pad/M1","SW1/pad/M2"}
        for name, stage in result["stages"].items():
            self.assertEqual((stage["primaryHolesMatched"],stage["supplementaryViaDuplicates"],
                              stage["sdkPadIdentities"],stage["matchingLandSides"]), (59,33,22,110))
            self.assertEqual([r["minimumFlashRingMm"] for r in stage["lands"] if r["sourceId"] in mounts], [0.508]*4)
            self.assertEqual([r["minimumFlashRingMm"] for r in stage["lands"] if r["sourceId"] in j7], [0.1778]*12)
            self.assertEqual(stage["plots"]["Gerber_TopLayer.GTL"]["drawnObjects"], 289 if name=="original" else 288)
            self.assertEqual(stage["plots"]["Gerber_BottomLayer.GBL"]["drawnObjects"], 142)
            for file, plot in stage["plots"].items():
                changes = plot["changedFlashes"]
                self.assertEqual(set(changes), j7 | mounts if file in CHANGED_PLOTS else set())
                for uid, row in changes.items():
                    self.assertEqual((row["beforeMm"],row["afterMm"]), (1.016,0.8636) if uid in j7 else (2.608,3.116))

    def test_non_target_copper_move_fails_even_when_counts_agree(self):
        with ZipFile(FIXTURE/"evidence.zip") as source, ZipFile(io.BytesIO(source.read("original/gerber.zip"))) as cam:
            before = cam.read("Gerber_TopLayer.GTL")
        pattern = rb"(G01X)(-?\d+)(Y-?\d+D01\*)"
        after, count = re.subn(pattern, lambda m: m[1]+str(int(m[2])+1).encode()+m[3], before, count=1)
        self.assertEqual(count, 1)
        with self.assertRaisesRegex(ValueError, "Unexpected object change"):
            compare_plot(before,after,{})


if __name__ == "__main__":
    unittest.main()
