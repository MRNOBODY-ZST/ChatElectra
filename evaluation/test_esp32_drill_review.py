import json
import unittest
from zipfile import ZipFile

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


if __name__ == "__main__":
    unittest.main()
