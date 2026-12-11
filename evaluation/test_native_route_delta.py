import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from review_native_route_delta import review


RECEIPT = Path(__file__).parent / "rule-regression/qwiic-native-scope/qwiic-twist-R0-native-1.json"


class NativeScope(unittest.TestCase):
    def test_new_drc_id_belongs_to_added_ground_copper(self):
        result = review(RECEIPT)
        self.assertEqual(result["records"], {"addedTarget": 1, "addedOther": 84, "edited": 0, "removed": 0})
        self.assertEqual(result["otherAddedCopper"], [{"type": "LINE", "net": "GND", "layer": 1, "count": 84}])
        self.assertEqual(result["introducedDrcObjects"], [{
            "violation": "No Connection", "objectType": "Track", "id": "3e29c4e7af46186b",
            "changedTrack": {"group": "addedOther", "net": "GND", "layer": 1}}])

    def test_changed_receipt_and_misclassified_target_are_rejected(self):
        source = json.loads(RECEIPT.read_bytes())
        source["nativeDelta"]["addedOther"][0]["after"]["netName"] = "ENCODER_A"
        with TemporaryDirectory() as folder:
            receipt = Path(folder) / RECEIPT.name
            receipt.write_bytes(json.dumps(source).encode())
            index = receipt.parent / "runs.json"
            index.write_bytes((RECEIPT.parent / "runs.json").read_bytes())
            with self.assertRaisesRegex(ValueError, "differs from runs.json"):
                review(receipt)
            slots = json.loads(index.read_bytes())
            slots[0]["evidenceSha256"] = sha256(receipt.read_bytes()).hexdigest()
            index.write_bytes(json.dumps(slots).encode())
            with self.assertRaisesRegex(ValueError, "wrong target group"):
                review(receipt)
