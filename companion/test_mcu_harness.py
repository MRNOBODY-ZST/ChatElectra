import copy
import importlib.util
import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("chatelectra_controller", ROOT / "companion/chatelectra.py")
controller = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(controller)


class McuHarnessReceiptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "tests/cases/mcu-2l/model-run.json").read_text(encoding="utf8"))

    def test_historical_codex_report_remains_verifiable(self):
        controller.verify_mcu_model({"model": True}, self.report)

    def test_claude_receipt_requires_identity_and_matches_candidates(self):
        report = copy.deepcopy(self.report)
        for entry in report["modelDecisions"]:
            entry["decision"].update({"provider": "claude", "reportedModel": "claude-sonnet-test",
                                       "answerSource": "structured_output", "cli": "claude 1.0.0"})
        controller.verify_mcu_model({"model": True, "harness": "claude"}, report)

    def test_explicit_harness_rejects_codex_receipt(self):
        report = copy.deepcopy(self.report)
        report["modelDecisions"][0]["decision"]["provider"] = "codex"
        with self.assertRaisesRegex(ValueError, "provider"):
            controller.verify_mcu_model({"model": True, "harness": "claude"}, report)

    def test_conflict_free_candidate_cannot_be_followed(self):
        report = copy.deepcopy(self.report)
        report["candidates"][0]["conflicts"] = []
        with self.assertRaisesRegex(ValueError, "conflict-free"):
            controller.verify_mcu_model({"model": True}, report)

    def test_unrequested_decisions_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "unrequested"):
            controller.verify_mcu_model({"model": False}, self.report)


if __name__ == "__main__":
    unittest.main()
