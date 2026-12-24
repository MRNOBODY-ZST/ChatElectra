"""Ordering of the single harness candidate before independent native verification."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from model_holdout import classify, run


class ModelHoldout(unittest.TestCase):
    def test_preview_must_precede_the_only_write(self):
        preview = {"tool": "preview_routes", "isError": False, "state": "completed", "status": "planned"}
        write = {"tool": "apply_route_copy", "isError": False, "state": "completed", "status": "completed",
                 "sourceBoardId": "src", "copyId": "copy", "saved": True}
        read = {"tool": "inspect_route_net", "isError": False, "state": "completed"}
        answer = {"copyId": "copy"}
        self.assertEqual(classify([preview, read, write], answer, "src"),
                         {"status": "saved-copy", "copyBoardId": "copy"})
        for calls in ([write, preview], [write, read, preview], [preview, write, write],
                      [{**preview, "state": "failed"}, write], [preview, {**write, "state": "failed"}]):
            with self.subTest(calls=calls):
                self.assertEqual(classify(calls, answer, "src"), {"status": "failed"})

    def test_unsupported_still_requires_matching_reason_and_no_write(self):
        preview = {"tool": "preview_routes", "isError": False, "status": "unsupported", "reason": "layer-unavailable"}
        answer = {"status": "unsupported", "reason": "layer-unavailable", "copyId": None}
        self.assertEqual(classify([preview], answer, "src"), {"status": "unsupported"})
        self.assertEqual(classify([preview], {**answer, "reason": "other"}, "src"), {"status": "failed"})
        self.assertEqual(classify([{"tool": "apply_route_copy", "isError": True}, preview], answer, "src"),
                         {"status": "failed"})

    def test_live_entrypoint_checks_terminal_evidence_before_grading(self):
        answer = {"status": "unsupported", "reason": "layer-unavailable", "copyId": None}
        binding = {"session": "local", "boardId": "src", "layer": 1, "nets": ["LED_SIG"],
                   "bounds": {"left": -1, "bottom": 0, "right": 300, "top": 300}}
        tool = {"type": "mcp_tool_call", "server": "chatelectra_workbench", "id": "a",
                "tool": "preview_routes", "arguments": binding, "status": "completed",
                "result": {"content": [{"type": "text", "text": json.dumps(answer)}]}}
        preview = {"type": "item.completed", "item": tool}
        reply = {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(answer)}}
        done = {"type": "turn.completed"}
        # Clearing native environ can lose empty Git settings on Windows.
        with (TemporaryDirectory() as folder, patch.object(os, "environ", {**os.environ, "CODEX_HOME": folder}),
              patch("shutil.which", return_value="mock-codex"), patch("model_holdout.run_harness") as harness,
              patch("subprocess.check_output", return_value="mock-cli")):
            path = Path(folder) / "binding.json"
            path.write_text(json.dumps(binding), encoding="utf8")
            path.with_suffix(".answer").write_text(json.dumps(answer), encoding="utf8")
            harness.return_value.stdout = "\n".join(map(json.dumps, [preview, reply, done]))
            self.assertEqual(run(path)["status"], "unsupported")
            for tail in ([done], [reply], [reply, {"type": "turn.failed"}], [reply, done, done],
                         [{"type": "item.started", "item": {**tool, "id": "b"}}, reply, done],
                         [{"type": "item.completed", "item": {**tool, "tool": "create_local_project"}}, reply, done],
                         [{**reply, "item": {**reply["item"], "text": "{}"}}, done]):
                harness.return_value.stdout = "\n".join(map(json.dumps, [preview, *tail]))
                with self.subTest(tail=tail), self.assertRaises(ValueError):
                    run(path)


if __name__ == "__main__":
    unittest.main()
