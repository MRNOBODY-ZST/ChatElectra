import copy
import importlib.util
import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("chatelectra_controller", ROOT / "companion/chatelectra.py")
controller = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(controller)
MODEL_SPEC = importlib.util.spec_from_file_location("mcu_model", ROOT / "extension/scripts/mcu-2l-model.py")
mcu_model = importlib.util.module_from_spec(MODEL_SPEC)
MODEL_SPEC.loader.exec_module(mcu_model)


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


class ClaudeDecisionProtocolTests(unittest.TestCase):
    OBSERVATION = {"remaining": [0, 45], "sourceBoardId": "source", "tried": []}

    def test_structured_output_is_preferred_and_identity_is_reported(self):
        events = [{"type": "assistant", "message": {"model": "claude-test", "content": []}},
                  {"type": "result", "subtype": "success", "is_error": False,
                   "structured_output": {"offsetMil": 45}, "result": "ignored"}]
        answer = mcu_model.claude_decision(events, self.OBSERVATION)
        self.assertEqual(answer["offsetMil"], 45)
        self.assertEqual(answer["answerSource"], "structured_output")
        self.assertEqual(answer["reportedModel"], "claude-test")

    def test_result_text_is_supported_as_fallback(self):
        events = [{"type": "assistant", "message": {"model": "claude-test", "content": []}},
                  {"type": "result", "subtype": "success", "is_error": False,
                   "result": "```json\n{\"offsetMil\": 0}\n```"}]
        self.assertEqual(mcu_model.claude_decision(events, self.OBSERVATION)["answerSource"], "result")

    def test_tool_use_outside_structured_output_is_rejected(self):
        events = [{"type": "assistant", "message": {"model": "claude-test", "content": [
            {"type": "tool_use", "name": "Bash"}]}},
                  {"type": "result", "subtype": "success", "is_error": False,
                   "structured_output": {"offsetMil": 0}}]
        with self.assertRaisesRegex(ValueError, "outside"):
            mcu_model.claude_decision(events, self.OBSERVATION)

    def test_failed_or_duplicate_result_is_rejected(self):
        events = [{"type": "assistant", "message": {"model": "claude-test", "content": []}},
                  {"type": "result", "subtype": "success", "is_error": False,
                   "structured_output": {"offsetMil": 0}},
                  {"type": "result", "subtype": "success", "is_error": False,
                   "structured_output": {"offsetMil": 45}}]
        with self.assertRaisesRegex(ValueError, "complete"):
            mcu_model.claude_decision(events, self.OBSERVATION)

    def test_boolean_offset_is_not_an_integer_action(self):
        events = [{"type": "assistant", "message": {"model": "claude-test", "content": []}},
                  {"type": "result", "subtype": "success", "is_error": False,
                   "structured_output": {"offsetMil": True}}]
        with self.assertRaisesRegex(ValueError, "unavailable"):
            mcu_model.claude_decision(events, self.OBSERVATION)


if __name__ == "__main__":
    unittest.main()
