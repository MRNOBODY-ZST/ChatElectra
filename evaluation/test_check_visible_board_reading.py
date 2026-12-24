"""Replay the released public frame. No desktop, harness or live session required."""
import base64
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import check_visible_board_reading as view


class VisibleRead(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.case = json.loads(view.CASE.read_bytes())
        self.target = {"boardId": "fixture-pcb", "session": "local-session-label"}
        self.png = view.CASE.with_name("reference.png").read_bytes()
        self.data = base64.b64encode(self.png).decode("ascii")
        self.meta = {"boardId": self.target["boardId"], "mimeType": "image/png", "byteLength": len(self.png),
                     "sha256": self.case["referencePngSha256"]}
        self.image = {"type": "image", "mimeType": "image/png", "data": self.data}
        self.journal = [{"event": "started", "tool": view.TOOL, "args": self.target},
                        {"event": "returned", "tool": view.TOOL, "args": self.target, "boardId": self.meta["boardId"],
                         "imageSha256": self.meta["sha256"], "imageBytes": len(self.png)}]
        self.meta_block = {"type": "text", "text": json.dumps(self.meta)}
        self.call = {"type": "mcp_tool_call", "server": view.SERVER, "tool": view.TOOL,
                     "id": "call", "arguments": self.target, "status": "completed",
                     "result": {"content": [self.meta_block, self.image]}}
        self.text = json.dumps(self.case["expected"])
        self.codex = [{"type": "item.completed", "item": self.call},
                      {"type": "item.completed", "item": {"type": "agent_message", "text": self.text}},
                      {"type": "turn.completed"}]
        self.use = {"type": "tool_use", "name": f"mcp__{view.SERVER}__{view.TOOL}", "input": self.target, "id": "call"}
        self.back = {"type": "tool_result", "tool_use_id": "call", "content": [
            self.meta_block, {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": self.data}}]}
        self.claude = [{"type": "assistant", "message": {"model": "offline", "content": [self.use]}},
                       {"type": "user", "message": {"content": [self.back]}},
                       {"type": "result", "subtype": "success", "is_error": False, "result": self.text}]

    def run_audit(self, harness, events, journal=None, *, timed_out=False):
        target = self.target
        output = self.folder / ("receipt-" + str(len(list(self.folder.iterdir()))) + ".json")

        def offline(args, **kw):
            self.assertNotIn(self.text, kw["input"])
            self.assertNotIn(self.data, kw["input"])
            self.assertIn(target["boardId"], kw["input"])
            rows = self.journal if journal is None else journal
            stdout = "\n".join(map(json.dumps, events))
            path = Path(kw["cwd"]) / "tool-log.jsonl"
            path.write_text(rows if isinstance(rows, str) else "\n".join(map(json.dumps, rows)), encoding="utf8")
            if timed_out:
                raise subprocess.TimeoutExpired(args, 240, output=stdout.encode())
            return subprocess.CompletedProcess(args, 0, stdout=stdout)

        with patch.object(view, "harness_command", return_value=["offline"]), \
                patch.object(view.subprocess, "check_output", return_value="offline"), \
                patch.object(view.subprocess, "run", side_effect=offline), patch.object(sys, "stdout", io.StringIO()):
            passed = view.audit(harness, target["session"], target["boardId"], output)
        public = output.read_text(encoding="utf8")
        self.assertNotIn(self.data, public)
        self.assertNotIn(target["session"], public)
        report = json.loads(public)
        self.assertEqual(passed, report["passed"])
        return report

    def test_both_image_encodings_and_repeated_valid_captures(self):
        for harness, events in (("codex", self.codex), ("claude", self.claude)):
            with self.subTest(harness=harness):
                report = self.run_audit(harness, events)
                self.assertTrue(report["passed"])
                self.assertEqual(report["answer"], self.case["expected"])
                self.assertEqual(report["capturedFrames"][0]["bytes"], len(self.png))
        repeat = dict(self.codex[0], item=dict(self.call, id="second", arguments=json.dumps(self.target)))
        self.assertTrue(self.run_audit("codex", [repeat, *self.codex], self.journal * 2)["passed"])

    def test_codex_turn_and_receipt_must_be_complete(self):
        action, answer, final = self.codex
        for name, events in {
            "no-terminal": [action, answer],
            "answer-before-image": [answer, action, final],
            "failed": [action, answer, {"type": "turn.failed"}],
            "duplicate-final": [*self.codex, final],
            "wrong-turn": [final, action, answer],
            "attempted-write": [{"type": "item.started", "item": {"type": "file_change"}}, *self.codex],
            "other-board": [dict(action, item=dict(self.call, arguments={**self.target, "boardId": "other"})), answer, final],
            "tool-failed": [dict(action, item=dict(self.call, status="failed")), answer, final],
            "mcp-error": [dict(action, item=dict(self.call, result={**self.call["result"], "isError": True})), answer, final],
        }.items():
            with self.subTest(case=name):
                self.assertFalse(self.run_audit("codex", events)["passed"])

    def test_claude_turn_and_receipt_must_be_complete(self):
        start, reply, final = self.claude
        for name, events in {
            "no-return": [start, final],
            "late-return": [start, final, reply],
            "nested-parent": [start, dict(reply, parent_tool_use_id="sub"), final],
            "duplicate": [start, reply, reply, final],
            "error": [start, {"type": "user", "message": {"content": [dict(self.back, is_error=True)]}}, final],
            "unexpected": [start, reply, {"type": "error"}, final],
            "wrong-session": [{"type": "assistant", "message": {"model": "offline", "content": [
                dict(self.use, input=dict(self.target, session="wrong"))]}}, reply, final],
        }.items():
            with self.subTest(case=name):
                self.assertFalse(self.run_audit("claude", events)["passed"])

    def test_wrong_bytes_missing_image_and_forged_metadata_fail(self):
        for harness, events, content in [("codex", self.codex, self.call["result"]), ("claude", self.claude, self.back)]:
            for blocks in [[self.meta_block], [self.meta_block, dict(self.image, data="eA==")],
                           [dict(self.meta_block, text=json.dumps(dict(self.meta, boardId="other"))), self.image]]:
                with self.subTest(harness=harness, blocks=len(blocks)), patch.dict(content, content=blocks):
                    self.assertFalse(self.run_audit(harness, events)["passed"])

    def test_synchronous_journal_rejects_mismatched_or_failed_events(self):
        start, reply = self.journal
        for case, rows in {
            "missing-start": [reply],
            "extra-failure": [start, {"event": "failed"}, start, reply],
            "wrong-board": [start, dict(reply, boardId="other")],
            "different-tool": [start, dict(reply, tool="other")],
            "wrong-start": [dict(start, args=dict(self.target, session="other")), reply],
            "wrong-size": [start, dict(reply, imageBytes=1)],
            "failed-status": [start, dict(reply, status="failed")],
            "reordered": [reply, start],
            "malformed": '{"event":',
            "missing-image": [start, {"event": "returned", "tool": view.TOOL, "args": self.target}],
        }.items():
            with self.subTest(case=case):
                self.assertFalse(self.run_audit("codex", self.codex, rows)["passed"])

    def test_timeout_and_untrusted_output_do_not_publish_private_material(self):
        report = self.run_audit("codex", self.codex, timed_out=True)
        self.assertFalse(report["passed"])
        self.assertIn("timeout", report["unexpectedEvents"])
        with patch.dict(self.codex[1]["item"], text=json.dumps(self.target)):
            self.assertFalse(self.run_audit("codex", self.codex)["passed"])
        private = self.target["session"].upper()
        with patch.dict(self.claude[0]["message"], model=private):
            report = self.run_audit("claude", self.claude)
            self.assertNotIn(private, json.dumps(report))

    def test_server_blocks_unbound_or_nonreference_frame_before_model_delivery(self):
        binding = self.folder / "binding.json"
        binding.write_text(json.dumps(self.target), encoding="utf8")
        dispatch = Mock(return_value={**self.meta, "image": self.image})
        bench = SimpleNamespace(TOOLS=[{"name": view.TOOL}], call_action=dispatch, serve=Mock())
        with patch.dict(sys.modules, workbench_mcp=bench), patch.object(sys, "path", sys.path.copy()), \
                patch.object(sys, "stdout", Mock()), patch.object(sys, "stdin", Mock()):
            view.serve(binding)
        self.assertEqual(bench.call_action(view.TOOL, self.target)["image"], self.image)
        with self.assertRaises(ValueError):
            bench.call_action(view.TOOL, dict(self.target, session="other"))
        dispatch.assert_called_once()
        for data in [{**self.meta, "image": dict(self.image, data="eA==")},
                     {**self.meta, "image": dict(self.image, data="eA==", source=self.image)},
                     {**self.meta, "image": self.image, "status": "error"},
                     {**self.meta, "image": self.image, "ok": False}]:
            dispatch.return_value = data
            with self.subTest(fields=data.keys()), self.assertRaises(ValueError):
                bench.call_action(view.TOOL, self.target)


if __name__ == "__main__":
    unittest.main()
