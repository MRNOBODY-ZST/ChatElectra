import io
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from check_kicad_drills import audit
from esp32_drill_review import FIXTURE, review, sdk_holes, summary


class NativeDrillReviewTests(unittest.TestCase):
    def test_archive_replays_the_two_fabrication_outputs_and_sdk_difference(self):
        result = summary(review())
        self.assertEqual(result, json.loads((FIXTURE/"summary.json").read_bytes()))
        for name, count in [("sourceToUpstreamDrl",309), ("sourceToLcedaPrimaryDrl",309),
                            ("sourceViasToNativeDocument",234), ("nativeDocumentViasToSupplement",234),
                            ("nativeSdkPadsToLcedaPrimaryPads",75)]:
            self.assertEqual((result["checks"][name]["status"],result["checks"][name]["matchedCount"]),("matched",count))
        self.assertEqual(result["checks"]["sourceToSdk"]["matchedCount"],193)
        self.assertEqual(result["viaSupplementHitsInPrimary"],234)

    def test_sdk_duplicate_view_requires_the_same_physical_pad(self):
        with ZipFile(FIXTURE/"evidence.zip") as archive:
            native = json.loads(archive.read("native/native.json"))
        global_pad = next(p for p in native["pads"] if p["owner"] is None)
        global_pad["plated"] = not global_pad["plated"]
        with self.assertRaisesRegex(ValueError, "readbacks differ"):
            sdk_holes(native)

    def test_generic_audit_uses_requested_origin_and_rejects_via_supplement(self):
        with tempfile.TemporaryDirectory() as temp, ZipFile(FIXTURE/"evidence.zip") as archive:
            root = Path(temp)
            board = root/"board.kicad_pcb"
            board.write_bytes(archive.read("upstream/ESP32-PoE_Rev_D.kicad_pcb"))
            with ZipFile(io.BytesIO(archive.read("native/gerber.zip"))) as gerber:
                files = [root/name for name in
                         ("Drill_PTH_Through.DRL","Drill_NPTH_Through.DRL","Drill_PTH_Through_Via.DRL")]
                for f in files:
                    f.write_bytes(gerber.read(f.name))
            self.assertEqual(audit(board, files[:2], "board", 0.00001)["matchedCount"],309)
            self.assertEqual(audit(board, files[:2], "aux", 0.00001)["matchedCount"],0)
            with self.assertRaisesRegex(ValueError, "supplemental"):
                audit(board, files[1:], "board", 0.00001)


if __name__ == "__main__":
    unittest.main()
