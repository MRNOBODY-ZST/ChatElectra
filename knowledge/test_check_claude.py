"""Replay both adapters against public knowledge MCP results with no model process."""
import copy
import json
from pathlib import Path
import sqlite3
import subprocess
import unittest
from unittest.mock import patch

import audit_model
import check_claude
import check_model
import mcp_server


class KnowledgeReceipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = sqlite3.connect(":memory:")
        cls.addClassCleanup(db.close)
        cls.calls = []
        for name, args in [("kb_show", {"id": "esp32s3.usb-impedance"}),
                           ("kb_search", {"scope": "esp32s3-crystal", "query": "crystal"}),
                           ("kb_search", {"scope": "cp2102n-usb", "query": "USB"})]:
            result = mcp_server.dispatch(db, {"id": 1, "jsonrpc": "2.0", "method": "tools/call",
                                              "params": {"name": name, "arguments": args}})["result"]
            cls.calls.append((name, args, result["content"]))

    def setUp(self):
        self.events = []
        self.codex = []
        for name, args, content in copy.deepcopy(self.calls):
            token = "call-" + str(len(self.events))
            self.events.extend([
                {"type": "assistant", "message": {"model": "offline", "content": [
                    {"type": "tool_use", "name": f"mcp__chatelectra_knowledge__{name}", "id": token, "input": args}]}},
                {"type": "user", "message": {"content": [
                    {"type": "tool_result", "tool_use_id": token, "content": content}]}}])
            self.codex.append({"type": "item.completed", "item": {
                "type": "mcp_tool_call", "server": "chatelectra_knowledge", "tool": name, "id": token,
                "arguments": args, "status": "completed", "result": {"content": content}}})
        self.events.append({"type": "result", "subtype": "success", "is_error": False,
                            "structured_output": {"answers": []}})
        self.codex.append({"type": "turn.completed"})

    @staticmethod
    def stream(events):
        return "\n".join(map(json.dumps, events))

    def ask(self, events):
        def offline(command, **kwargs):
            config = json.loads(Path(command[command.index("--mcp-config") + 1]).read_bytes())
            server = config["mcpServers"]["chatelectra_knowledge"]
            self.assertEqual(Path(server["env"]["CHATELECTRA_KB_LIBRARY"]).parent, kwargs["cwd"])
            self.assertIn("--strict-mcp-config", command)
            self.assertEqual(command[command.index("--tools") + 1], "")
            return subprocess.CompletedProcess(command, 0, stdout=self.stream(events))

        with patch("check_claude.shutil.which", return_value="offline"), \
                patch("check_claude.subprocess.check_output", return_value="fixture"), \
                patch("check_claude.subprocess.run", side_effect=offline):
            return check_claude.ask("offline")

    def test_returned_cards_scopes_and_urls_match_codex(self):
        receipt = self.ask(self.events)
        calls = receipt["completedTools"]
        self.assertEqual(calls, check_model.completed_calls(self.stream(self.codex)))
        note = {"type":"item.completed","item":{"type":"error","severity":"warning",
                "message":"clamping Interrupt hook timeout to 3s in <fixture>"}}
        prefix = [{"type":"thread.started"},note,{"type":"turn.started"}]
        self.assertEqual(calls,check_model.completed_calls(self.stream(prefix+self.codex)))
        with self.assertRaises(ValueError):
            check_model.completed_calls(self.stream(prefix+[note]+self.codex))
        self.assertTrue(calls[0]["hitCitations"]["esp32s3.usb-impedance"])
        self.assertTrue(calls[1]["hitScopes"])
        self.assertEqual(calls[2]["hitIds"], [])
        self.assertEqual(receipt["reportedModel"], "offline")

    def test_archived_claude_receipt_remains_catalog_only(self):
        archived = json.loads((audit_model.DATA_DIR / "audit-result-claude-v1.json").read_bytes())
        replay = audit_model.audit(lambda prompt, timeout: archived)
        self.assertEqual(replay["checked"], archived["checked"])
        self.assertEqual(replay["citationBasis"], "catalog-from-hit-ids")
        # Same answers but only the three actual MCP returns from this fixture.
        current = {**self.ask(self.events), "answer": archived["answer"]}
        result = audit_model.audit(lambda prompt, timeout: current)
        self.assertEqual(result["citationBasis"], "tool-and-catalog")
        clearance = next(r for r in result["checked"] if r["id"] == "clearance")
        self.assertFalse(clearance["lookedUpScope"] or clearance["completeCitations"])

    def test_missing_citations_are_not_reconstructed_from_hit_ids(self):
        block = self.events[3]["message"]["content"][0]["content"][0]
        payload = json.loads(block["text"])
        first = payload["hits"][0]
        first.pop("citations")
        block["text"] = json.dumps(payload)
        record = self.ask(self.events)["completedTools"][1]
        self.assertEqual(record["hitCitations"][first["id"]], [])

    def test_plain_json_and_paired_formatting(self):
        final = self.events.pop()
        self.assertEqual(self.ask([*self.events, dict(final, structured_output=None, result="[]")])["answer"], [])
        use = {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "format", "name": "StructuredOutput", "input": final["structured_output"]}]}}
        returned = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "format"}]}}
        self.assertEqual(self.ask([*self.events, use, returned, final])["answer"], [])
        for extra in [[use], [use, returned, returned], [use, {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "format", "is_error": True}]}}]]:
            with self.subTest(extra=len(extra)), self.assertRaises((ValueError, RuntimeError)):
                self.ask([*self.events, *extra, final])

    def test_unmatched_duplicate_nested_or_unsuccessful_events_fail(self):
        final = self.events[-1]
        for scenario, events in {
            "duplicate-final": [*self.events, final],
            "late-tools": [final, *self.events[:-1]],
            "foreign-turn": [dict(self.events[0], parent_tool_use_id="sub"), *self.events[1:]],
            "bad-role": [dict(self.events[0], type="user"), *self.events[1:]],
            "duplicate-call": [self.events[0], *self.events],
            "duplicate-return": [*self.events[:2], *self.events[1:]],
            "max-tokens": [*self.events[:-1], dict(final, stop_reason="max_tokens")],
            "budget": [*self.events[:-1], dict(final, subtype="error_max_budget_usd")],
            "failure": [*self.events[:-1], dict(final, is_error=True)],
            "missing-error-status": [*self.events[:-1], dict(final, is_error=None)],
            "missing-response": [*self.events[:-2], final],
            "unmatched-result": self.events[1:],
        }.items():
            with self.subTest(scenario=scenario), self.assertRaises((ValueError, RuntimeError)):
                self.ask(events)

    def test_mismatched_mcp_results_fail_in_both_harnesses(self):
        for i, patch_data in [(0, {"id": "other"}), (0, {"status": "failed"}),
                              (1, {"scope": "other"}), (1, {"status": "no_evidence"}), (2, {"status": "found"})]:
            block = self.events[i*2+1]["message"]["content"][0]["content"][0]
            text = json.dumps({**json.loads(block["text"]), **patch_data})
            with patch.dict(block, text=text):
                with self.subTest(harness="claude", change=patch_data), self.assertRaises(ValueError):
                    self.ask(self.events)
                with self.subTest(harness="codex", change=patch_data), self.assertRaises(ValueError):
                    check_model.completed_calls(self.stream(self.codex))

    def test_unknown_codex_event_or_tool_cannot_supply_a_public_receipt(self):
        for status in ("failed", "cancelled", "incomplete"):
            with self.subTest(status=status), patch.dict(self.codex[-1], status=status), self.assertRaises(ValueError):
                check_model.completed_calls(self.stream(self.codex))
        for error in [{"type": "error"}, {"type": "item.updated", "item": {"type": "file_change"}},
                      {"type": "turn.started", "error": "failed"}]:
            with self.subTest(event=error), self.assertRaises(ValueError):
                check_model.completed_calls(self.stream([error, *self.codex]))
        with patch.dict(self.codex[0]["item"], tool="kb_pdf_page"), self.assertRaises(ValueError):
            check_model.completed_calls(self.stream(self.codex))


if __name__ == "__main__":
    unittest.main()
