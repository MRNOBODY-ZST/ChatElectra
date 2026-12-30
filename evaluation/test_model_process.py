import json
from pathlib import Path
import subprocess
import sys
import tempfile
from time import monotonic
import unittest

from model_process import codex_turn, run_harness


class CodexEvidence(unittest.TestCase):
    def setUp(self):
        self.allow = {("workbench", "inspect")}
        self.call = {"type": "mcp_tool_call", "server": "workbench", "tool": "inspect",
                     "arguments": {"a": 1}, "id": "request", "status": "in_progress"}
        self.start = {"type": "item.started", "item": self.call}
        self.update = {**self.start, "type": "item.updated"}
        self.done = {"type": "item.completed", "item": {**self.call, "arguments": json.dumps({"a": 1}),
                                                         "status": "completed", "result": {"isError": False}}}
        self.answer = {"type": "item.completed", "item": {"type": "agent_message", "text": "OK"}}
        self.end = {"type": "turn.completed", "usage": {"input_tokens": 1}}

    def test_startup_warning_does_not_hide_actions_or_failed_items(self):
        note = {"type": "item.completed", "item": {"id": "0", "type": "error", "severity": "warning",
                "message": "clamping Interrupt hook timeout to 3s in <host>"}}
        before, start = {"type": "thread.started"}, {"type": "turn.started"}
        self.assertEqual(codex_turn([before, note, start, self.answer, self.end])[1], "OK")
        for changes in ({"message": "permission denied"}, {"severity": "error"}, {"status": "failed"},
                        {"type": "mcp_tool_call"}, {"command": "write"}):
            with self.assertRaises(ValueError):
                codex_turn([before, {**note, "item": {**note["item"], **changes}}, start, self.answer, self.end])
        with self.assertRaises(ValueError):
            codex_turn([before, start, note, self.answer, self.end])

    def test_completed_items_with_or_without_optional_starts(self):
        for prefix in ([], [{"type": "thread.started"}, {"type": "turn.started"}, self.start, self.update]):
            events = [*prefix, self.done, self.answer, self.end]
            self.assertEqual(codex_turn(events, self.allow), ([self.done["item"]], "OK", self.end))

    def test_reject_unmatched_repeated_failed_or_changed_call(self):
        for change in ({"server": "other"}, {"tool": "outside"}, {"id": "changed"}, {"id": ""},
                       {"arguments": {"a": True}}, {"arguments": []}, {"status": "failed"},
                       {"error": {}}, {"result": None}, {"result": {"isError": True}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                done = {**self.done, "item": {**self.done["item"], **change}}
                codex_turn([self.start, done, self.answer, self.end], self.allow)
        for seq in ([self.start, self.start, self.done], [self.update, self.done], [self.done, self.done],
                    [self.done, self.start], [self.start], [self.start, self.update]):
            with self.subTest(seq=seq), self.assertRaises(ValueError):
                codex_turn([*seq, self.answer, self.end], self.allow)

    def test_reject_ambiguous_end_and_out_of_order_messages(self):
        for events in ([self.start, self.answer, self.done, self.end], [self.answer, self.done, self.end],
                       [self.answer, {**self.end, "status": "failed"}], [self.answer, self.end, {}],
                       [self.answer, {"type": "turn.started"}, self.end],
                       [self.start, {"type": "thread.started"}, self.done, self.answer, self.end],
                       [[1], self.answer, self.end], [self.answer, {**self.end, "error": {}}]):
            with self.subTest(events=events), self.assertRaises(ValueError):
                codex_turn(events, self.allow)


class HarnessTree(unittest.TestCase):
    def test_exit_status_and_utf8_pipes(self):
        with tempfile.TemporaryDirectory() as root:
            py = [sys.executable, "-X", "utf8", "-c"]
            out = run_harness([*py, "import sys;print(sys.stdin.read());print('done',file=sys.stderr)"],
                              "原生评测", root, 10)
            self.assertEqual(out.stdout.strip(), "原生评测")
            self.assertEqual(out.stderr.strip(), "done")
            with self.assertRaises(subprocess.CalledProcessError) as exc:
                run_harness([*py, "raise SystemExit(17)"], "test", root, 10)
            self.assertEqual(exc.exception.returncode, 17)

    def test_timeout_terminates_grandchild_but_preserves_unrelated_worker(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            child = root / "child.py"
            child.write_text("import time, sys\nfrom pathlib import Path\n"
                             "Path(sys.argv[1]+'.started').touch()\ntime.sleep(2)\nPath(sys.argv[1]).touch()\n")
            worker = root / "worker.py"
            worker.write_text("import subprocess, sys, time\n"
                              "subprocess.Popen([sys.executable,'child.py','owned'])\ntime.sleep(10)\n")
            with subprocess.Popen([sys.executable, str(child), "independent"], cwd=root) as unrelated:
                start = monotonic()
                with self.assertRaises(subprocess.TimeoutExpired):
                    run_harness([sys.executable, str(worker)], "test", root, timeout=1)
                self.assertLess(monotonic()-start, 6)
                self.assertTrue((root/"owned.started").is_file())
                self.assertEqual(unrelated.wait(timeout=5), 0)
            self.assertTrue((root/"independent").is_file())
            self.assertFalse((root/"owned").is_file())
