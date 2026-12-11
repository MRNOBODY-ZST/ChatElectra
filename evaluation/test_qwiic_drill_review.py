import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile
import io

from check_kicad_drills import audit
from drill_source_eagle import extract_holes
from qwiic_drill_review import FIXTURE, read_output, review, summary


class EagleDrillReviewTests(unittest.TestCase):
    def test_two_independent_imports_and_mirrored_reference(self):
        r = summary(review())
        self.assertEqual(r, json.loads((FIXTURE/"summary.json").read_bytes()))
        for stage in r["stages"].values():
            self.assertEqual([stage["checks"][key]["matchedCount"] for key in ("sourceToPrimary",
                "primaryViasToSupplementExact","sdkPadsAndViasAtCamDigit","sdkPadsAndViasAtHalfTenthMil")],
                [59,33,45,55])
            self.assertEqual(stage["sdkPadIdentitiesMatched"], 22)
            sw = next(p for p in stage["groundThroughPads"] if p["ref"] == "SW1")
            self.assertEqual(sw["primary"]["pointMm"], [22.74,12.7])
            self.assertAlmostEqual(sw["source"]["pointMm"][0], 22.74)
            self.assertAlmostEqual(sw["sdk"]["pointMm"][0], 22.74062)

    def test_matches_exact_names_and_nets_even_if_geometry_unchanged(self):
        with ZipFile(FIXTURE/"evidence.zip") as z:
            snap = json.loads(z.read("original/native.json"))
            for p in snap["pads"]:
                if p["id"] == "ie466ie20":
                    p["net"] = "A"
            r = read_output(z.read("upstream/Qwiic Twist.brd"),snap,z.read("original/native.epcb2"),z.read("original/gerber.zip"))
        self.assertEqual(r["checks"]["sourceToPrimary"]["status"], "matched")
        self.assertEqual(r["sdkPadIdentitiesMatched"], 21)
        self.assertFalse(next(p for p in r["groundThroughPads"] if p["ref"] == "SW1")["sdkIdentityMatches"])

    def test_external_pair_and_unmodeled_source_artwork(self):
        with tempfile.TemporaryDirectory() as temp, ZipFile(FIXTURE/"evidence.zip") as z:
            root = Path(temp)
            board = root/"board.brd"
            raw = z.read("upstream/Qwiic Twist.brd")
            board.write_bytes(raw)
            with ZipFile(io.BytesIO(z.read("masked/gerber.zip"))) as g:
                files = [root/n for n in ("Drill_PTH_Through.DRL","Drill_NPTH_Through.DRL")]
                for f in files:
                    f.write_bytes(g.read(f.name))
            self.assertEqual(audit(board,files,"board",0.00001)["matchedCount"], 59)
            with self.assertRaisesRegex(ValueError, "origin"):
                audit(board,files,"aux",0.00001)
            self.assertEqual(extract_holes(raw.replace(b"<plain>",b'<plain><wire layer="46"/>'))["status"], "unmodeled")


if __name__ == "__main__":
    unittest.main()
