import base64
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

from capture_pour_clearance import capture_and_review


CAPTURE = Path(__file__).parent / "rule-regression" / "bmp280-copper-capture"


def session_reply():
    # Replay already captured GBL/SDK bytes through the new publication path.
    # The test supplies time-window receipts, not measurements of a live session.
    obj = json.loads((CAPTURE / "native.json").read_bytes())
    inventory = "7dbcb9c91f750ab28b59239d44780a4ef48d27bd10a317052cbb668f3ef139b2"
    witness = {"boardId": obj["boardId"], "designSha256": obj["normalizedRecordSha256"], "fillInventorySha256": inventory}
    obj.update(sessionId="mock", captureStart=witness, captureEnd=dict(witness), observedFillInventorySha256=inventory,
               traceNet="CS", pourNet="GND", plots=[])
    for name, receipt in obj.pop("gerber").items():
        archive = BytesIO()
        with ZipFile(archive, "w", ZIP_DEFLATED) as out:
            out.writestr(receipt["archiveMember"], (CAPTURE/name).read_bytes())
        obj["plots"].append({"name": name[:-4], "options": receipt["options"],
                             "archiveBase64": base64.b64encode(archive.getvalue()).decode("ascii")})
    return obj


class CaptureFiles(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dest = Path(self.temp.name) / "evidence"
        self.obs = session_reply()
        self.args = {"session": "mock", "board_id": self.obs["boardId"], "trace_id": self.obs["trace"]["id"],
                     "trace_net": "CS", "pour_net": "GND"}

    def run_capture(self):
        with patch("capture_pour_clearance.read_active", return_value=self.obs):
            return capture_and_review(self.dest, **self.args)

    def test_writes_three_complete_files_then_runs_the_normal_review(self):
        review = self.run_capture()
        self.assertEqual(review["status"], "bounded", review)
        self.assertEqual(review["captureDir"], str(self.dest.absolute()))
        self.assertEqual({p.name for p in self.dest.iterdir()}, {"native.json", "bottom-full.gbl", "bottom-copperfilled.gbl"})
        for name in ("bottom-full.gbl", "bottom-copperfilled.gbl"):
            self.assertEqual((self.dest/name).read_bytes(), (CAPTURE/name).read_bytes())
        saved = json.loads((self.dest/"native.json").read_bytes())
        self.assertEqual(saved["captureStart"], saved["captureEnd"])
        self.assertNotIn("plots", saved)

    def test_bad_second_archive_does_not_publish_partial_files(self):
        self.obs["plots"][1]["archiveBase64"] = "b29wcw=="
        with self.assertRaises(BadZipFile):
            self.run_capture()
        self.assertEqual(list(Path(self.temp.name).iterdir()), [])

    def test_rejects_different_identity_and_existing_output(self):
        self.obs["captureEnd"]["boardId"] = "elsewhere"
        with self.assertRaisesRegex(ValueError, "identity"):
            self.run_capture()
        self.assertFalse(self.dest.exists())
        self.dest.mkdir()
        (self.dest/"existing").write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            self.run_capture()
        self.assertEqual((self.dest/"existing").read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()
