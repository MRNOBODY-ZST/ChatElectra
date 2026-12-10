"""Validate journal replay against a real archived host result."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import sys

sys.dont_write_bytecode = True
from chatelectra import ROOT, bank_file_hashes, digest, journal, main, verify, verify_bank, verify_bank_reports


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

    def test_barrier_model_replay_requires_the_same_harness_and_board(self):
        source = ROOT / "docs/evidence/blocked-channel-model.json"
        report = json.loads(source.read_bytes())
        manifest = {"fixture":"blocked-channel","fixtureSha256":self.fixture,"model":True}
        (self.work/"report.json").write_bytes(source.read_bytes())
        (self.work/"manifest.json").write_text(json.dumps(manifest))
        self.assertEqual(verify(self.work)["status"], "passed")
        manifest["harness"] = "claude"
        (self.work/"manifest.json").write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "harness"):
            verify(self.work)
        manifest["harness"] = "codex"
        (self.work/"manifest.json").write_text(json.dumps(manifest))
        report["model"]["answer"]["boardId"] = report["sourceBoardId"]
        (self.work/"report.json").write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError, "model decision"):
            verify(self.work)

    def test_model_timeout_is_not_a_pass_even_if_the_source_was_restored(self):
        report = json.loads((self.work/"report.json").read_bytes())
        report.update(modelFailure={"harness":"claude","reason":"model-timeout"})
        (self.work/"report.json").write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError, "evaluation failed"):
            verify(self.work)

    def test_reject_modified_receipt_and_changed_inputs(self):
        report = self.work/"report.json"
        report.write_bytes(report.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError,"recorded completion"):
            self.verify()
        (self.work/"fixture.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError,"fixture digest"):
            self.verify()


class BankReplayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        archive = ROOT / "tests/cases/eco-4l/bank"
        self.contract = json.loads((archive / "contract.json").read_bytes())
        for folder, files in (("output", ("bank-report.json", "schematic-readback.json")),
                              ("reopened", ("reopen-report.json",))):
            (self.work / folder).mkdir()
            for name in files:
                shutil.copyfile(archive / name, self.work / folder / name)

    def test_real_bank_reports(self):
        verify_bank_reports(self.work, self.contract, False)
        with self.assertRaisesRegex(ValueError, "decision source"):
            verify_bank_reports(self.work, self.contract, True)

    def test_reject_swapped_finished_boards(self):
        path = self.work / "reopened/reopen-report.json"
        report = json.loads(path.read_bytes())
        north, south = report["boards"][1:]
        north["boardId"], south["boardId"] = south["boardId"], north["boardId"]
        path.write_text(json.dumps(report), encoding="utf8")
        with self.assertRaisesRegex(ValueError, "positions differ"):
            verify_bank_reports(self.work, self.contract, False)

    def test_detect_deleted_files_and_reports_without_project(self):
        receipt = {"model": False, "files": bank_file_hashes(self.work)}
        with self.assertRaisesRegex(ValueError, "incomplete saved ECO project"):
            verify_bank(self.work, self.contract, receipt, False)
        (self.work / "output/bank-report.json").unlink()
        with self.assertRaisesRegex(ValueError, "digest differs"):
            verify_bank(self.work, self.contract, receipt, False)


if __name__ == "__main__":
    unittest.main()
