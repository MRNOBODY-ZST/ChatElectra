import copy
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import model_barrier_claude as barrier


def sample():
    record = json.loads((Path(__file__).resolve().parents[1] / "docs/evidence/blocked-channel-model.json").read_bytes())
    proof = record["certificate"]
    board = record["copyBoardId"]
    obs = {"session": "isolated-session", "boardId": board, "net": "KEY_IN", "guard": "GUARD",
           "layers": record["layers"], "observations": {**proof, "layerChanges": proof["transitionModel"]},
           "searched": record["search"]}
    fixture = json.loads((Path(__file__).resolve().parents[1] / "tests/cases/blocked-channel/board.json").read_bytes())
    obs["observations"]["padsMil"] = [{"center":[p["x"],p["y"]],"radius":p["diameter"]/2,"layer":fixture["padLayer"]}
                                     for p in fixture["pads"]]
    corners = fixture["corners"]
    obs["observations"]["guardsMil"] = [{"layer":layer,"a":a,"b":corners[(i+1)%4],"width":fixture["guardWidth"],"locked":True}
                                        for layer in fixture["allowedCopperLayers"] for i,a in enumerate(corners)]
    pads = [p["id"] for p in proof["terminals"]]
    guard_lines = [{"type": "Line", "locked": True, "net": "GUARD", "layerId": w["layer"], "primitiveId": i}
                   for w in proof["witnesses"] for i in w["blockerIds"]]
    events, journal = [], []
    for net in ("KEY_IN", "GUARD"):
        target = net == "KEY_IN"
        args = {"session": obs["session"], "boardId": board, "net": net}
        geometry = [{"type": "Pad", "net": net, "primitiveId": i} for i in pads] if target else guard_lines
        rats = [{"startId": pads[0], "endId": pads[1], "net": net}] if target else []
        payload = {"boardId": board, "net": net, "unit": "mil", "ratlineCalculation": "active",
                   "geometry": {"hasMore": False, "items": geometry}, "ratlines": {"hasMore": False, "items": rats},
                   "traces": {"lines": 0 if target else 8, "vias": 0, "arcs": 0, "polylines": 0}}
        events.extend([{"type": "assistant", "message": {"model": "test-model", "content": [
            {"type": "tool_use", "name": barrier.CLAUDE_TOOL, "input": args, "id": net}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": net,
                "content": [{"type": "text", "text": json.dumps(payload)}]}]}}])
        journal.extend([{"tool": barrier.TOOL, "event": "started", "args": args},
                        {"tool": barrier.TOOL, "event": "returned", "args": args}])
    events.append({"type": "result", "subtype": "success", "is_error": False,
                   "structured_output": record["model"]["answer"], "usage": {}})
    return obs, events, journal


class BarrierCodex(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        observation, events, _ = sample()
        for key in ("session", "guard"):
            del observation[key]
        self.path = Path(tmp.name) / "observation.json"
        self.path.write_text(json.dumps(observation), encoding="utf8")
        self.stale = self.path.with_suffix(".answer.json")
        self.answer = json.dumps(events[-1]["structured_output"])
        self.message = {"type": "item.completed", "item": {"type": "agent_message", "text": self.answer}}
        self.final = {"type": "turn.completed", "usage": {"input_tokens": 15}}

    def invoke(self, events, *, write=True, exitcode=0):
        def fake_cli(args, **kwargs):
            self.command = args
            self.cwd = Path(kwargs["cwd"])
            if write:
                Path(args[args.index("-o") + 1]).write_text(self.answer, encoding="utf8")
            return subprocess.CompletedProcess(args, exitcode, stdout="\n".join(map(json.dumps, events)))

        script = str(Path(__file__).with_name("model_barrier.py"))
        # Restoring os.environ in place drops empty Git variables on Windows.
        with patch.object(os, "environ", {**os.environ, "CODEX_HOME": str(self.path.parent)}), \
                patch.object(sys, "path", sys.path.copy()), \
                patch.object(sys, "argv", [script, str(self.path)]), patch.object(sys, "stdout", io.StringIO()) as out, \
                patch("shutil.which", return_value="offline"), patch("subprocess.run", side_effect=fake_cli):
            runpy.run_path(script, run_name="__main__")
            return json.loads(out.getvalue())

    def test_isolated_no_tool_decision_and_existing_files_are_preserved(self):
        self.stale.write_text("preserve", encoding="utf8")
        receipt = self.invoke([self.message, self.final])
        self.assertEqual(receipt["answer"], json.loads(self.answer))
        self.assertEqual(receipt["usage"], self.final["usage"])
        self.assertEqual(self.stale.read_text(encoding="utf8"), "preserve")
        self.assertNotEqual(self.cwd, self.path.parent)
        self.assertFalse(self.cwd.exists())
        self.assertIn('web_search="disabled"', self.command)

    def test_unfinished_or_untrusted_turns_do_not_export_a_decision(self):
        for name, events in {
            "no-terminal": [self.message],
            "no-message": [self.final],
            "failed": [self.message, {"type": "turn.failed"}],
            "double": [self.message, self.final, self.final],
            "late": [self.final, self.message],
            "tool": [{"type": "item.started", "item": {"type": "command_execution"}}, self.message, self.final],
            "search": [{"type": "item.completed", "item": {"type": "web_search"}}, self.message, self.final],
            "wrong-answer-file": [{"type": "item.completed", "item": {"type": "agent_message", "text": "{}"}}, self.final],
        }.items():
            with self.subTest(scenario=name), self.assertRaises((SystemExit, ValueError)):
                self.invoke(events)
        with self.subTest(scenario="CLI-failed"), self.assertRaises((SystemExit, ValueError)):
            self.invoke([self.message, self.final], exitcode=1)
        self.stale.write_text(self.answer, encoding="utf8")
        with self.subTest(scenario="stale-answer"), self.assertRaises((SystemExit, ValueError)):
            self.invoke([self.message, self.final], write=False)


class BarrierClaude(unittest.TestCase):
    def test_complete_live_evidence_and_archived_validator(self):
        obs, events, journal = sample()
        result = barrier.parse_decision(events, journal, obs)
        self.assertEqual(result["reportedModel"], "test-model")
        reads = result["reads"]
        self.assertEqual([len(reads[0]["pads"]), len(reads[1]["lockedTracks"])], [2, 8])
        self.assertNotIn("isolated-session", json.dumps(result))
        reads[1]["lockedTracks"][0]["layer"] = 99
        proof = obs["observations"]
        with self.assertRaisesRegex(ValueError, "identities"):
            barrier.validate_read_evidence(reads, board_id=obs["boardId"], target=obs["net"],
                                           guard=obs["guard"], terminals=proof["terminals"], witnesses=proof["witnesses"])

    def test_missing_failed_or_unbound_tool_and_answer_are_rejected(self):
        def change_read(events, key, value):
            part = events[1]["message"]["content"][0]["content"][0]
            payload = json.loads(part["text"])
            payload[key] = value
            part["text"] = json.dumps(payload)

        scenarios = {
            "no calls": lambda e, j: e.__delitem__(slice(0, 4)),
            "no MCP journal": lambda e, j: j.clear(),
            "incomplete call": lambda e, j: e.pop(1),
            "unrelated tool": lambda e, j: e[0]["message"]["content"][0].update(name="Bash"),
            "missing approval": lambda e, j: e[1]["message"]["content"][0].update(is_error=True),
            "wrong session": lambda e, j: e[0]["message"]["content"][0]["input"].update(session="other"),
            "wrong PCB": lambda e, j: change_read(e, "boardId", "other"),
            "partial geometry": lambda e, j: change_read(e, "geometry", {"items": [], "hasMore": True}),
            "wrong target copper": lambda e, j: change_read(e, "traces", {"lines": 1, "vias": 0, "arcs": 0, "polylines": 0}),
            "unstructured final": lambda e, j: e[-1].pop("structured_output"),
            "malformed blocker": lambda e, j: e[-1]["structured_output"]["blockerIds"].append({"id": "invented"}),
            "missing basis": lambda e, j: e[-1]["structured_output"].update(basis=""),
            "CLI error": lambda e, j: e[-1].update(subtype="error", is_error=True),
        }
        for name, modify in scenarios.items():
            with self.subTest(name=name):
                obs, events, journal = sample()
                journal = copy.deepcopy(journal)
                modify(events, journal)
                with self.assertRaises(ValueError):
                    barrier.parse_decision(events, journal, obs)

    def test_bound_net_returns_must_match_each_synchronous_call(self):
        for name, change in {
            "other session": lambda j: j[1]["args"].update(session="other"),
            "other board": lambda j: j[3]["args"].update(boardId="outside"),
            "wrong net": lambda j: j[1]["args"].update(net="GUARD"),
            "unrequested cursor": lambda j: j[0]["args"].update(cursor="other-page"),
            "failed response": lambda j: j[3].update(status="error"),
            "cancelled response": lambda j: j[3].update(status="cancelled"),
            "failure flag": lambda j: j[3].update(isError=True),
            "out-of-order": lambda j: j.reverse(),
        }.items():
            obs, events, trace = sample()
            journal = [copy.deepcopy(row) for row in trace]
            change(journal)
            with self.subTest(scenario=name), self.assertRaisesRegex(ValueError, "journal"):
                barrier.parse_decision(events, journal, obs)

    def test_final_cannot_precede_reads_or_accept_bad_evidence(self):
        for name, change in {
            "late tools": lambda e: e.insert(0, e.pop()),
            "nested": lambda e: e[0].update(parent_tool_use_id="sub"),
            "interrupted": lambda e: e[-1].update(stop_reason="max_tokens"),
            "missing terminal flag": lambda e: e[-1].pop("is_error"),
            "anonymous call": lambda e: e[0]["message"]["content"][0].update(id=""),
            "unmatched format": lambda e: e.insert(-1, {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": "StructuredOutput", "id": "fmt", "input": {}}]}}),
        }.items():
            obs, events, journal = sample()
            change(events)
            with self.subTest(scenario=name), self.assertRaises(ValueError):
                barrier.parse_decision(events, journal, obs)
        for group in ("geometry", "ratlines"):
            obs, events, journal = sample()
            part = events[1]["message"]["content"][0]["content"][0]
            data = json.loads(part["text"])
            data[group]["total"] = len(data[group]["items"]) + 1
            part["text"] = json.dumps(data)
            with self.subTest(partial=group), self.assertRaises(ValueError):
                barrier.parse_decision(events, journal, obs)

    def test_successful_receipt_does_not_export_session_or_unrelated_usage_fields(self):
        obs, events, journal = sample()
        answer = events[-1]["structured_output"]
        answer["basis"] += " " + obs["session"] + " access_token=private-value"
        events[-1]["usage"] = {"input_tokens": 42, "session": obs["session"]}
        result = barrier.parse_decision(events, journal, obs)
        self.assertNotIn("rejected", result)
        self.assertEqual(result["usage"], {"input_tokens": 42})
        self.assertNotIn(obs["session"], json.dumps(result))
        self.assertNotIn("private-value", json.dumps(result))

    def test_prompt_omits_native_ids_and_timeout_is_finite(self):
        obs, _, _ = sample()

        def timeout(args, **kwargs):
            self.assertIn("--strict-mcp-config", args)
            self.assertIn("--json-schema", args)
            self.assertIn(barrier.CLAUDE_TOOL, args)
            self.assertLessEqual(kwargs["timeout"], 145)
            self.assertNotIn(obs["observations"]["witnesses"][0]["blockerIds"][0], kwargs["input"])
            self.assertIn("guardTracksMil", kwargs["input"])
            self.assertIn("padsMil", kwargs["input"])
            cfg = json.loads(Path(args[args.index("--mcp-config") + 1]).read_bytes())
            self.assertEqual(set(cfg["mcpServers"]), {barrier.SERVER})
            raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])

        with patch.object(barrier.shutil, "which", return_value="mock-claude"), \
             patch.object(barrier.subprocess, "check_output", return_value="mock-claude 1"), \
             patch.object(barrier.subprocess, "run", side_effect=timeout):
            receipt = barrier.decide(obs)
        self.assertTrue(receipt["rejected"])
        self.assertEqual(receipt["reason"], "model-timeout")
        self.assertNotIn("reportedModel", receipt)
        self.assertEqual((receipt["reads"], receipt["workbenchCalls"], receipt["returnedCalls"]), ([], [], 0))
        self.assertNotIn("answer", receipt)

    def test_timeout_preserves_complete_events_before_torn_utf8_and_two_server_returns(self):
        obs, events, journal = sample()
        paths = []
        run_process = subprocess.run

        def timeout(args, **kwargs):
            paths.append(kwargs["cwd"])
            # Guard has returned server-side, but its result has not reached a complete CLI event.
            guard_not_delivered = events[:3]
            (kwargs["cwd"] / "trace.jsonl").write_bytes(("\n".join(map(json.dumps, journal)) + "\n").encode() + b'{"event":')
            output = ("\n".join(map(json.dumps, guard_not_delivered)) + "\n").encode() + b'{"cut":"\xe6\x96'
            # Exercise the actual subprocess timeout and inherited file handle, using a local stand-in.
            return run_process([sys.executable, "-c", "import sys,time;sys.stdout.buffer.write(sys.stdin.buffer.read());"
                                "sys.stdout.buffer.flush();time.sleep(20)"], stdout=kwargs["stdout"], input=output, timeout=1)

        with patch.object(barrier.shutil, "which", return_value="mock-claude"), \
             patch.object(barrier.subprocess, "check_output", return_value="mock-claude 1"), \
             patch.object(barrier.subprocess, "run", side_effect=timeout):
            receipt = barrier.decide(obs)
        self.assertFalse(paths[0].exists())
        self.assertEqual(receipt["reason"], "model-timeout")
        self.assertEqual(receipt["returnedCalls"], 2)
        self.assertEqual(receipt["reportedModel"], "test-model")
        self.assertEqual([(r["net"], r["started"], r["returned"]) for r in receipt["workbenchCalls"]],
                         [("KEY_IN", 1, 1), ("GUARD", 1, 1)])
        self.assertEqual([r["pads"] for r in receipt["reads"]], [sorted(p["id"] for p in obs["observations"]["terminals"])])
        for field in ("answer", "usage", "answerSource"):
            self.assertNotIn(field, receipt)
        self.assertNotIn(obs["session"], json.dumps(receipt))

    def test_timeout_does_not_infer_missing_wrong_or_undelivered_reads(self):
        obs, events, journal = sample()
        one = barrier.timeout_evidence(events, journal[:3], obs)
        self.assertEqual(one["returnedCalls"], 1)
        self.assertEqual(one["workbenchCalls"][1]["returned"], 0)
        self.assertEqual([r["net"] for r in one["reads"]], ["KEY_IN"])
        both = barrier.timeout_evidence(events, journal, obs)
        self.assertEqual([r["net"] for r in both["reads"]], ["KEY_IN", "GUARD"])
        self.assertTrue(both["rejected"])  # Even a complete-looking final event cannot turn the timed-out process into a pass.
        with patch.dict(journal[1], status="error"):
            failed = barrier.timeout_evidence(events, journal, obs)
            self.assertEqual(failed["returnedCalls"], 2)
            self.assertEqual([r["net"] for r in failed["reads"]], ["GUARD"])
        with patch.dict(events[0], parent_tool_use_id="sub"):
            self.assertEqual([r["net"] for r in barrier.timeout_evidence(events, journal, obs)["reads"]], ["GUARD"])
        server_only = barrier.timeout_evidence([], journal, obs)
        self.assertEqual((server_only["returnedCalls"], server_only["reads"]), (2, []))
        self.assertNotIn("reportedModel", server_only)
        guard_line = json.loads(events[3]["message"]["content"][0]["content"][0]["text"])
        guard_line["geometry"]["items"][0]["primitiveId"] = "not-the-certified-ID"
        events[3]["message"]["content"][0]["content"][0]["text"] = json.dumps(guard_line)
        journal[1] = {**journal[1], "args": {**journal[1]["args"], "session": "another-session"}}
        mismatched = barrier.timeout_evidence(events, journal, obs)
        self.assertEqual((mismatched["returnedCalls"], mismatched["reads"]), (1, []))

    def test_workbench_return_journal_retains_the_actual_bound_net(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace_path = Path(tmp) / "trace.jsonl"
            args = {"session": "s", "boardId": "b", "net": "GUARD"}
            request = {"id": 1, "method": "tools/call", "params": {"name": barrier.TOOL, "arguments": args}}
            with patch.object(barrier.workbench_mcp, "BINDING", {"traceFile": str(trace_path)}), \
                 patch.object(barrier.workbench_mcp, "call_action", return_value={"boardId": "b"}), \
                 patch.object(sys, "stdin", io.StringIO(json.dumps(request) + "\n")), patch.object(sys, "stdout", io.StringIO()):
                barrier.workbench_mcp.serve()
            trace = barrier.json_lines(trace_path)
            self.assertEqual([(r["event"], r["tool"], r["args"]) for r in trace],
                             [("started", barrier.TOOL, args), ("returned", barrier.TOOL, args)])

    def test_plain_json_result_obeys_same_evidence_gate(self):
        obs, events, journal = sample()
        answer = events[-1].pop("structured_output")
        events[-1]["result"] = "```json\n" + json.dumps(answer) + "\n```"
        self.assertEqual(barrier.parse_decision(events, journal, obs)["answerSource"], "result")
        events[-1]["result"] = json.dumps({**answer, "blockerIds": []})
        rejected = barrier.parse_decision(events, journal, obs)
        self.assertTrue(rejected["rejected"])
        self.assertIn("eight measured", rejected["reason"])
        self.assertEqual(rejected["answerSource"], "result")
        self.assertEqual(rejected["answer"]["blockerIds"], [])

    def test_record_semantic_mismatches_only_after_both_reads_are_proven(self):
        for change, reason in [({"action": "need-evidence"}, "Chosen action"), ({"boardId": "some-other-pcb"}, "board or layers"),
                               ({"layers": [1]}, "board or layers"), ({"blockerIds": ["invented"]}, "blocker identities")]:
            with self.subTest(change=change):
                obs, events, journal = sample()
                answer = events[-1]["structured_output"]
                answer.update(change)
                result = barrier.parse_decision(events, journal, obs)
                self.assertTrue(result["rejected"])
                self.assertIn(reason, result["reason"])
                self.assertEqual(result["answer"], answer)
                self.assertEqual(result["reportedModel"], "test-model")
                self.assertEqual(result["answerSource"], "structured_output")
                self.assertEqual({r["net"] for r in result["reads"]}, {"KEY_IN", "GUARD"})
                with self.assertRaisesRegex(barrier.BarrierError, "journal"):
                    barrier.parse_decision(events, [], obs)

    def test_rejected_cli_receipt_keeps_counts_and_redacts_private_text(self):
        obs, events, journal = sample()
        answer = events[-1]["structured_output"]
        answer.update(action="retry-within-scope", boardId=obs["session"],
                      basis="retry in " + obs["session"].upper() + r" C:\Users\local\file, access_token=private-value")
        events[-1]["usage"] = {"input_tokens": 30, "output_tokens": 8, "session": obs["session"]}

        def mock_turn(args, **kwargs):
            (kwargs["cwd"] / "trace.jsonl").write_text("\n".join(map(json.dumps, journal)), encoding="utf8")
            kwargs["stdout"].write("\n".join(map(json.dumps, events)).encode())
            return subprocess.CompletedProcess(args, 0)

        with patch.object(barrier.shutil, "which", return_value="mock-claude"), \
             patch.object(barrier.subprocess, "check_output", return_value="mock-claude 1"), \
             patch.object(barrier.subprocess, "run", side_effect=mock_turn):
            result = barrier.decide(obs)
        self.assertTrue(result["rejected"] and result["answerRedacted"])
        self.assertEqual(result["usage"], {"input_tokens": 30, "output_tokens": 8})
        self.assertEqual(result["cli"], "mock-claude 1")
        self.assertEqual(result["answer"]["action"], "retry-within-scope")
        public = json.dumps(result).lower()
        for private in (obs["session"], "private-value", "users"):
            self.assertNotIn(private, public)

    def test_server_only_lists_bound_read_and_rejects_wrong_requests_before_eda(self):
        with tempfile.TemporaryDirectory() as tmp:
            binding = Path(tmp) / "bind.json"
            binding.write_text(json.dumps({"session": "s", "boardId": "b", "nets": ["KEY_IN", "GUARD"]}), encoding="utf8")
            args = {"session": "s", "boardId": "b", "net": "GUARD"}
            requests = [{"id": 0, "method": "tools/list"}] + [
                {"id": i + 1, "method": "tools/call", "params": {"name": name, "arguments": fields}}
                for i, (name, fields) in enumerate([("apply_route_copy", args), (barrier.TOOL, {**args, "net": "OTHER"}),
                    (barrier.TOOL, {**args, "boardId": "wrong"}), (barrier.TOOL, {**args, "session": "wrong"})])]
            result = subprocess.run([sys.executable, barrier.__file__, "--serve", str(binding)],
                                    input="\n".join(map(json.dumps, requests)) + "\n", capture_output=True, check=True,
                                    encoding="utf8", timeout=10)
            replies = [json.loads(line)["result"] for line in result.stdout.splitlines()]
            self.assertEqual([v["name"] for v in replies[0]["tools"]], [barrier.TOOL])
            self.assertTrue(all(r["isError"] for r in replies[1:]))


if __name__ == "__main__":
    unittest.main()
