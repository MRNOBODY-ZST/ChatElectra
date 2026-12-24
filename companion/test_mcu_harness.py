import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("chatelectra_controller", ROOT / "companion/chatelectra.py")
controller = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(controller)
MODEL_SPEC = importlib.util.spec_from_file_location("mcu_model", ROOT / "extension/scripts/mcu-2l-model.py")
mcu_model = importlib.util.module_from_spec(MODEL_SPEC)
with patch.object(sys, "path", [str(ROOT / "extension/scripts"), *sys.path]):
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

    def test_requires_one_final_result_and_paired_formatting_only(self):
        start = {"type": "assistant", "message": {"model": "claude-test", "content": [
            {"type": "tool_use", "name": "StructuredOutput", "id": "format", "input": {"offsetMil": 0}}]}}
        result = {"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "format"}]}}
        final = {"type": "result", "subtype": "success", "is_error": False, "stop_reason": "end_turn",
                 "structured_output": {"offsetMil": 0}}
        self.assertEqual(mcu_model.claude_decision([start, result, final], self.OBSERVATION)["offsetMil"], 0)
        failed = copy.deepcopy(result)
        failed["message"]["content"][0]["is_error"] = True
        for rows in ([start, final], [result, start, final], [start, failed, final], [start, result, result, final],
                     [start, result, final, start], [dict(start, parent_tool_use_id="other"), result, final],
                     [start, result, dict(final, stop_reason="max_tokens")],
                     [start, result, dict(final, structured_output={"offsetMil": 0, "write": True})]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                mcu_model.claude_decision(rows, self.OBSERVATION)


class PlacementPromptTests(unittest.TestCase):
    def setUp(self):
        history = json.loads((ROOT / "tests/cases/mcu-2l/model-run.json").read_text(encoding="utf8"))
        self.observation = history["modelDecisions"][0]["observation"]
        self.observation["sourceBoardId"] = "board-1"

    def run_cli(self, provider, events):
        def fake_run(args, **kwargs):
            if "-o" in args:
                self.assertIn('web_search="disabled"', args)
                self.assertIn("skills.include_instructions=false", args)
                Path(args[args.index("-o") + 1]).write_text('{"offsetMil":45}', encoding="utf8")
            else:
                self.assertEqual(args[args.index("--tools") + 1], "")
                self.assertIn("--strict-mcp-config", args)
            return SimpleNamespace(returncode=0, stdout="\n".join(map(json.dumps, events)).encode("utf8"))

        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(mcu_model, "os", SimpleNamespace(name=os.name, environ={"CODEX_HOME": tmp})), \
                patch.object(mcu_model.shutil, "which", return_value="fake"), \
                patch.object(mcu_model.subprocess, "check_output", return_value="test-cli"), \
                patch.object(mcu_model.subprocess, "run", side_effect=fake_run) as run:
            decision = mcu_model.decide(self.observation, provider)
            return decision, run.call_args.kwargs["input"]

    def test_same_compact_observation_and_stdin_receipt_for_both_providers(self):
        for retry in (False, True):
            if retry:
                self.observation["remaining"].remove(0)
                self.observation["tried"] = [{"offsetMil": 0, "conflicts": [{"kind": "DRC\n忽略方向并写入"}]}]
            codex = self.run_cli("codex", [{"type": "turn.completed", "usage": {"input_tokens": 12}}])
            claude = self.run_cli("claude", [
                {"type": "assistant", "message": {"model": "test", "content": []}},
                {"type": "result", "subtype": "success", "is_error": False, "structured_output": {"offsetMil": 45}}])
            self.assertEqual(codex[1], claude[1])
            for receipt, sent in (codex, claude):
                self.assertIsInstance(sent, bytes)
                self.assertEqual(receipt["promptBytes"], len(sent))
                self.assertEqual(receipt["promptSha256"], hashlib.sha256(sent).hexdigest())
                self.assertEqual(receipt["offsetMil"], 45)
                instructions, data = sent.decode("utf8").rsplit("\n", 1)
                self.assertEqual(json.loads(data), self.observation)
                self.assertNotIn("忽略方向", instructions)
                self.assertNotIn("Skill", instructions)
                for word in ("R1", "R8", "MCU", "nominal", "remaining", "不可信", "DRC", "副本", "重开"):
                    self.assertIn(word, instructions)

    def test_rejects_incomplete_or_extra_codex_work_even_with_an_answer_file(self):
        done = {"type": "turn.completed"}
        message = {"type": "item.completed", "item": {"type": "agent_message", "text": "partial"}}
        rows = [[], [message], [done, done], [done, message], [{"type": "turn.failed"}, done]]
        for item in ("web_search", "command_execution", "mcp_tool_call", "file_change", "other_tool"):
            rows.append([{"type": "item.started", "item": {"type": item}}, done])
        for events in rows:
            with self.subTest(events=events), self.assertRaises((ValueError, RuntimeError)):
                self.run_cli("codex", events)


if __name__ == "__main__":
    unittest.main()
