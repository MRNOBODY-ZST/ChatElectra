"""Validate journal replay against a real archived host result."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import sys

sys.dont_write_bytecode = True
from chatelectra import ROOT, digest, journal, main


class ReplayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Path(temp.name)
        self.work = self.store / "run1"
        self.work.mkdir()
        shutil.copyfile(ROOT/"tests/cases/blocked-channel/board.json",self.work/"fixture.json")
        archived = (ROOT/"docs/evidence/blocked-channel.json").read_bytes()
        self.fixture = json.loads(archived)["fixtureSha256"]
        (self.work/"report.json").write_bytes(archived)
        (self.work/"manifest.json").write_text(json.dumps({"fixture":"blocked-channel","fixtureSha256":self.fixture}))
        db=journal(self.store)
        with db:
            db.execute("INSERT INTO runs(id,fixture,status,started,report_hash) VALUES(?,?,?,?,?)",
                       ("run1","blocked-channel","passed","test",digest(archived)))
        db.close()

    def verify(self):
        with patch.object(sys,'argv',['chatelectra','--runs',str(self.store),'verify','run1']):
            return main()

    def test_replay_original(self):
        self.assertEqual(self.verify()["status"],"passed")

    def test_reject_modified_receipt_and_changed_inputs(self):
        report = self.work/"report.json"
        report.write_bytes(report.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError,"recorded completion"):
            self.verify()
        (self.work/"fixture.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError,"fixture digest"):
            self.verify()


if __name__ == "__main__":
    unittest.main()
