import json
import subprocess
import sys
import unittest
from unittest.mock import patch

import chatelectra


class Doctor(unittest.TestCase):
    def setUp(self):
        self.current = json.loads((chatelectra.ROOT / "extension/extension.json").read_bytes())["version"]

    def inspect(self, smoke):
        code = 0 if smoke.get("ok") else 1
        child = subprocess.CompletedProcess([], code, json.dumps(smoke), "")
        with patch.object(sys, "argv", ["chatelectra.py", "doctor", "--session", "chosen"]), \
                patch.object(chatelectra.subprocess, "run", return_value=child) as run:
            result = chatelectra.main()
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0][-2:], ["--session", "chosen"])
        return result["checks"]["eda"]

    def test_version_and_board_findings_are_independent(self):
        smoke = {"ok": False, "server": {"version": "4.1.test"}, "transportReady": True,
                 "bridge": {"version": "older", "hostVersion": "4.1"},
                 "board": {"status": "NO_ACTIVE_PCB"}, "error": "inspectBoard — [NO_ACTIVE_PCB]"}
        result = self.inspect(smoke)
        self.assertFalse(result["ok"])
        self.assertEqual(result["transport"]["status"], "ready")
        self.assertEqual(result["plugin"], {"status": "version-mismatch", "actualVersion": "older",
                                          "expectedVersion": self.current, "hostVersion": "4.1"})
        self.assertEqual(result["pcb"]["status"], "NO_ACTIVE_PCB")
        self.assertEqual(len(result["actions"]), 2)
        active = {**smoke, "ok": True, "board": {"boardId": "pcb", "counts": {"components": 4}}}
        active.pop("error")
        self.assertEqual(self.inspect(active)["pcb"]["boardId"], "pcb")
        self.assertFalse(self.inspect(active)["ok"])
        active["bridge"]["version"] = self.current
        self.assertTrue(self.inspect(active)["ok"])

    def test_a_connection_or_session_error_cannot_claim_no_active_pcb(self):
        failed = {"error": "unknown selected session"}
        self.assertEqual(self.inspect(failed)["transport"]["status"], "unconfirmed")
        result = self.inspect({**failed, "transportReady": True})
        self.assertEqual(result["plugin"]["status"], "unconfirmed")
        self.assertEqual(result["pcb"]["status"], "not-checked")
        self.assertEqual(result["error"], failed["error"])

    def test_default_doctor_retains_discovery_and_local_checks(self):
        replies = [subprocess.CompletedProcess([], 0, s, "") for s in ("v24", "{}", '{"mode":"discovery"}')]
        with patch.object(sys, "argv", ["chatelectra.py", "doctor"]), \
                patch.object(chatelectra.subprocess, "run", side_effect=replies) as run:
            report = chatelectra.main()
        self.assertEqual(set(report), {"ok", "python", "checks"})
        self.assertTrue(report["ok"])
        self.assertEqual(set(report["checks"]), {"node", "knowledge", "eda"})
        self.assertEqual(report["checks"]["eda"], {"ok": True, "report": {"mode": "discovery"}})
        self.assertNotIn("--session", run.call_args.args[0])
