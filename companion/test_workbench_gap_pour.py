import unittest
from unittest.mock import patch

import workbench_mcp


class GapPreview(unittest.TestCase):
    action = "preview_gap_pour_clearance"
    args = {"boardId":"pcb", "net":"SIG", "startId":"anchor1", "endId":"anchor2", "pourNet":"GND"}

    def test_wrong_scope_or_stale_replay_cannot_start_a_process(self):
        invalid = [{"session":"sess","endId":"anchor1"}, {"session":"sess","pourNet":"SIG"},
                   {"session":"sess","additionalPourNets":["GND"]}, {"session":"sess","designSha256":"bad"},
                   {"captureId":"e"*32}, {"captureId":"bad","designSha256":"f"*64},
                   {"session":"sess","captureId":"e"*32}, {"session":"sess","traceId":"wrong"}]
        with patch('workbench_pour.run_harness',side_effect=AssertionError('invalid request dispatched')):
            for fields in invalid:
                with self.subTest(fields=fields), self.assertRaises(ValueError):
                    workbench_mcp.call_action(self.action, {**self.args, **fields})

    def test_unavailable_replay_returns_reason(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp, patch.dict('os.environ', {'CHATELECTRA_POUR_CAPTURES':tmp}):
            result=workbench_mcp.call_action(self.action,{**self.args,"captureId":"f"*32,"designSha256":"d"*64})
            self.assertEqual(result,{"status":"unknown","reason":"capture-not-found-or-incomplete"})

    def test_discovery_exposes_only_bound_anchor_geometry(self):
        tool = next(t for t in workbench_mcp.TOOLS if t["name"] == self.action)
        self.assertEqual(set(tool["inputSchema"]["required"]),set(self.args))
        self.assertFalse(tool["inputSchema"]["additionalProperties"])
        self.assertNotIn("points",tool["inputSchema"]["properties"])
