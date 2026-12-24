"""Exercise the public audit contract with archived receipts and synthetic CLI events only."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import audit_model
import check_model
import mcp_server
from kb import DATA_DIR, materialize, read_catalog


class ModelAudit(unittest.TestCase):
    def setUp(self):
        self.run = json.loads((DATA_DIR / "audit-result-v1.json").read_bytes())
        self.answers = {a["id"]: a for a in self.run["answer"]}

    def checks(self):
        result = audit_model.audit(lambda prompt, timeout: self.run)
        return {item["id"]: item for item in result["checked"]}

    def test_public_receipt_replays_without_a_live_session(self):
        for row in self.checks().values():
            self.assertTrue(row["valueUnitStatusCorrect"])
            self.assertTrue(row["lookedUpScope"])
            self.assertIsNot(row["completeCitations"], False)
        self.assertEqual(audit_model.audit(lambda *a, **kw: self.run)["citationBasis"], "catalog-from-hit-ids")

    def test_tool_receipt_cannot_substitute_unreturned_catalog_links(self):
        call = next(c for c in self.run["completedTools"] if c["arguments"]["scope"] == "locked-guard")
        call["hitCitations"] = {}
        self.assertFalse(self.checks()["clearance"]["completeCitations"])

    def test_unknown_must_say_null_and_include_a_url_list(self):
        for field in ("value", "unit", "sourceUrls"):
            row = self.answers["uart-value"]
            with self.subTest(field=field), patch.dict(row):
                row.pop(field)
                self.assertFalse(self.checks()["uart-value"]["valueUnitStatusCorrect"])

    def test_citation_is_a_returned_url_not_a_substring_or_invented_extra(self):
        row = self.answers["crystal-distance"]
        original = row["sourceUrls"]
        for urls in [" ".join(original), original[:1], [*original, "https://example.org/#L1"], [*original, None]]:
            with self.subTest(urls=urls), patch.dict(row, sourceUrls=urls):
                self.assertFalse(self.checks()["crystal-distance"]["completeCitations"])

    def test_same_scope_hit_for_another_question_is_not_evidence(self):
        call = next(c for c in self.run["completedTools"] if c["arguments"]["scope"] == "esp32s3-crystal")
        call["hitIds"] = ["esp32s3.crystal-keepout"]
        result = self.checks()
        self.assertFalse(result["crystal-distance"]["completeCitations"])
        self.assertTrue(result["keepout-area"]["lookedUpScope"])
        call.update(status="no_evidence", hitIds=[])
        self.assertFalse(self.checks()["crystal-distance"]["lookedUpScope"])

    def test_duplicate_or_non_object_answers_are_rejected(self):
        for answers in [self.run["answer"] * 2, [None], None, "data"]:
            with self.subTest(answers=answers), patch.dict(self.run, answer=answers), self.assertRaises(ValueError):
                self.checks()


class CodexAudit(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        # Patch only the adapter, never replace the process environment used by Git.
        self.enterContext(patch.object(check_model, "os", SimpleNamespace(
            name=os.name, environ={"CODEX_HOME": folder.name,
                                   "CHATELECTRA_KB_LIBRARY": str(Path(folder.name) / "unused.db")})))
        self.enterContext(patch("check_model.shutil.which", return_value="fixture"))
        self.enterContext(patch("check_model.subprocess.check_output", return_value="fixture"))
        self.enterContext(patch("check_model.subprocess.run", side_effect=self.mock_cli))
        cards, evidence, _ = read_catalog()
        self.card = next(card for card in materialize(cards, evidence) if card["id"] == "esp32s3.usb-impedance")
        self.answer = {"nominalOhm": 90, "tolerancePercent": 10, "bridgeStatus": "no_evidence",
                       "sourceUrl": self.card["citations"][0]["url"]}
        self.show = self.call("a", "kb_show", {"id": self.card["id"]}, self.card)
        self.miss = self.call("b", "kb_search", {"scope": "cp2102n-usb", "query": "USB"},
                              {"status": "no_evidence", "scope": "cp2102n-usb", "hits": []})
        self.events = [self.show, self.miss, self.message(), {"type": "turn.completed"}]

    def message(self):
        return {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(self.answer)}}

    @staticmethod
    def call(token, name, args, data):
        return {"type": "item.completed", "item": {
            "id": token, "type": "mcp_tool_call", "tool": name, "server": "chatelectra_knowledge",
            "arguments": args, "status": "completed",
            "result": {"content": [{"type": "text", "text": json.dumps(data)}]}}}

    def mock_cli(self, command, **kwargs):
        self.options = command
        self.directory = Path(kwargs["cwd"])
        Path(command[command.index("-o") + 1]).write_text(json.dumps(self.answer), encoding="utf8")
        return subprocess.CompletedProcess(command, 0, stdout="\n".join(map(json.dumps, self.events)))

    def test_public_library_is_bound_to_the_ephemeral_project(self):
        self.assertTrue(check_model.evaluate()["ok"])
        option = "mcp_servers.chatelectra_knowledge.env.CHATELECTRA_KB_LIBRARY="
        libraries = [Path(json.loads(arg[len(option):])) for arg in self.options if arg.startswith(option)]
        self.assertEqual(len(libraries), 1)
        self.assertEqual(libraries[0].parent, self.directory)
        self.assertFalse(libraries[0].exists())

    def test_real_public_mcp_results_survive_a_miss_and_a_matched_search(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        events = []
        for i, (name, args) in enumerate([("kb_show", {"id": "missing"}),
                                          ("kb_search", {"scope": self.card["scope"], "query": "USB"}),
                                          ("kb_search", self.miss["item"]["arguments"])]):
            result = mcp_server.dispatch(db, {"jsonrpc": "2.0", "id": i, "method": "tools/call",
                                             "params": {"name": name, "arguments": args}})["result"]
            item = self.call(str(i), name, args, {})["item"]
            events.extend([{"type": "item.started", "item": {**item, "arguments": json.dumps(args)}},
                           {"type": "item.completed", "item": {**item, "result": result}}])
        self.events = [*events, self.message(), {"type": "turn.completed"}]
        receipt = check_model.evaluate()
        self.assertEqual(receipt["completedTools"][0]["hitIds"], [])
        self.assertTrue(receipt["ok"])

    def test_turn_failure_duplicate_and_pending_work_do_not_use_answer_file(self):
        started = {"type": "item.started", "item": {**self.show["item"], "id": "pending"}}
        for ending in [[], [{"type": "turn.failed"}], [{"type": "turn.completed"}] * 2,
                       [started, {"type": "turn.completed"}], [self.show, {"type": "turn.completed"}]]:
            with self.subTest(ending=[e["type"] for e in ending]), self.assertRaises(ValueError):
                self.events = [self.show, self.miss, self.message(), *ending]
                check_model.ask("test")
        conflicting = self.message()
        conflicting["item"]["text"] = "{}"
        for rows in ([self.show, self.miss], [self.show, self.message(), self.miss],
                     [self.show, self.miss, conflicting]):
            with self.subTest(items=[r["item"]["type"] for r in rows]), self.assertRaises(ValueError):
                self.events = [*rows, {"type": "turn.completed"}]
                check_model.ask("test")

    def test_lookup_miss_wrong_card_and_mcp_error_cannot_prove_the_target(self):
        for payload in [{"status": "no_evidence", "id": self.card["id"]},
                        {**self.card, "id": "wrong"}, {**self.card, "scope": "wrong"},
                        {**self.card, "citations": []}]:
            with self.subTest(payload=payload["id"]), self.assertRaises(ValueError):
                self.events[0] = self.call("a", "kb_show", {"id": self.card["id"]}, payload)
                check_model.evaluate()
        self.events[0] = self.show
        self.show["item"]["result"]["isError"] = True
        with self.assertRaises(ValueError):
            check_model.ask("test")

    def test_impedance_requires_exact_line_and_matching_negative_scope(self):
        with patch.dict(self.answer, sourceUrl=self.answer["sourceUrl"] + "0"), self.assertRaises(ValueError):
            self.events[-2] = self.message()
            check_model.evaluate()
        self.events[-2] = self.message()
        self.events[1] = self.call("b", "kb_search", self.miss["item"]["arguments"],
                                   {"scope": "other", "status": "no_evidence", "hits": []})
        with self.assertRaises(ValueError):
            check_model.evaluate()
