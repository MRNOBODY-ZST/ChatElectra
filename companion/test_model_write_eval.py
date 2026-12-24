"""Exercise the fixture driver with offline Codex JSONL and workbench replies."""
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


DRIVER = Path(__file__).with_name("model_write_eval.py")
BINDING = {"session": "lab", "boardId": "src", "nets": ["LED_SIG"], "layer": 1,
           "bounds": {"left": 100, "bottom": 300, "right": 900, "top": 700}}
BASELINE = "a" * 64
PREVIEW = {"status": "planned", "baselineId": BASELINE, "boardId": "src",
           "net": "LED_SIG", "layer": 1, "bounds": BINDING["bounds"]}
APPLY = {**BINDING, "baselineId": BASELINE, "requestId": "r1"}
RECEIPT = {"sourceBoardId": "src", "requestId": "r1", "copyId": "copy", "net": "LED_SIG", "layer": 1,
           "state": "completed", "copyScope": "pcb-only", "verified": False, "geometryVerified": True,
           "protectedRecordsVerified": True, "saved": True, "widthMil": 10,
           "segments": [{"id": "p", "start": {"x": 120, "y": 400}, "end": {"x": 200, "y": 400}}]}
QUERY = {"session": "lab", "boardId": "copy", "net": "LED_SIG"}
READ = {"boardId": "copy", "net": "LED_SIG", "unit": "mil", "ratlineCalculation": "active",
        "geometry": {"items": [{"primitiveId": "p", "type": "Line", "net": "LED_SIG", "layerId": 1}], "hasMore": False},
        "ratlines": {"items": [], "hasMore": False}}
ANSWER = {"copyId": "copy", "saved": True}


def call(tool, args, data, **changes):
    result = {"content": [{"type": "text", "text": json.dumps(data)}]}
    return {"type": "mcp_tool_call", "server": "chatelectra_workbench", "tool": tool,
            "arguments": args, "status": "completed", "result": result, **changes}


def exercise(items, answer=ANSWER, tail=None):
    with TemporaryDirectory() as folder:
        binding = Path(folder) / "binding.json"
        binding.write_text(json.dumps(BINDING), encoding="utf8")
        binding.with_suffix(".answer").write_text(json.dumps(answer), encoding="utf8")
        events = [{"type": "item.completed", "item": {"id": str(i), **item}} for i, item in enumerate(items)]
        if tail is None:
            tail = [{"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(answer)}},
                    {"type": "turn.completed"}]
        lines = [json.dumps(event) + "\n" for event in [*events, *tail]]
        # Clearing native environ can lose empty Git settings on Windows.
        with (patch.object(os, "environ", {**os.environ, "CODEX_HOME": folder}),
              patch.object(sys, "argv", [str(DRIVER), str(binding)]),
              patch("shutil.which", return_value="mock-codex"), patch("subprocess.Popen") as popen,
              patch("subprocess.check_output", return_value="mock-cli"), contextlib.redirect_stderr(io.StringIO()),
              contextlib.redirect_stdout(io.StringIO()) as output):
            popen.return_value.stdout = lines
            popen.return_value.wait.return_value = 0
            runpy.run_path(str(DRIVER), run_name="__main__")
            return json.loads(output.getvalue())


class WriteEvidence(unittest.TestCase):
    def setUp(self):
        self.preview = call("preview_routes", BINDING, PREVIEW)
        self.apply = call("apply_route_copy", APPLY, RECEIPT)
        self.read = call("inspect_route_net", QUERY, READ)
        self.denied = call("apply_route_copy", APPLY, {}, status="failed", result=None,
                           error={"message": "MCP tool call cancelled: interactive approval is unavailable in exec mode"})

    def test_complete_chain_accepts_string_arguments_and_same_request_replay(self):
        other_read = call("inspect_route_net", {**QUERY, "boardId": "src"}, {**READ, "boardId": "src"})
        replay = {**self.apply, "arguments": json.dumps({**APPLY, "copyScope": "pcb-only"})}
        explicit = {"gridMil": 10, "maxStates": 20000, "copyScope": "pcb-only"}
        preview = call("preview_routes", {**BINDING, **explicit}, {**PREVIEW, **explicit})
        result = exercise([other_read, preview, self.apply, replay, self.read])
        self.assertEqual(result["outcome"], "applied")
        self.assertEqual(result["answer"], ANSWER)
        self.assertEqual(len(result["calls"]), 5)
        self.assertNotIn("session", result["calls"][1])
        self.assertNotIn("arguments", result["calls"][2])
        self.assertNotIn("geometry", result["calls"][4])

    def test_incomplete_or_contradictory_turn_is_not_an_applied_copy(self):
        reply = {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(ANSWER)}}
        done = {"type": "turn.completed"}
        started = {"type": "item.started", "item": {**self.apply, "id": "stale", "status": "in_progress"}}
        for tail in ([], [reply], [reply, {"type": "turn.failed"}], [reply, {"type": "error"}, done],
                     [reply, done, done], [reply, done, reply], [started, reply, done],
                     [{**reply, "item": {**reply["item"], "text": "{}"}}, done],
                     [{"type": "item.updated", "item": {"type": "command_execution"}}, reply, done]):
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                exercise([self.preview, self.apply, self.read], tail=tail)

    def test_approval_denial_requires_planned_preview_and_no_claimed_copy(self):
        answer = {"saved": False, "copyId": None}
        self.assertEqual(exercise([self.preview, self.denied], answer)["outcome"], "interactive-approval-required")
        unsupported = call("preview_routes", BINDING, {"status": "unsupported", "reason": "layer-unavailable"})
        for items, reported in (([self.denied, self.preview], answer), ([unsupported, self.denied], answer),
                                ([self.preview, {**self.denied, "error": {"message": "host timeout"}}], answer),
                                ([self.preview, self.denied, self.apply, self.read], ANSWER),
                                ([self.preview, self.denied], {**answer, "copyId": "copy"})):
            with self.subTest(items=items, reported=reported), self.assertRaises(ValueError):
                exercise(items, reported)

    def test_unrelated_or_incomplete_net_read_cannot_verify_the_model_action(self):
        for changes in ({"boardId": "src"}, {"net": "GUARD"}, {"unit": "mm"}, {"ratlineCalculation": "paused"},
                        {"ratlines": {"items": [{"net": "LED_SIG"}], "hasMore": False}},
                        {"geometry": {"items": [], "hasMore": False}},
                        {"ratlines": {"items": [], "hasMore": True}}, {"geometry": {"items": [], "hasMore": True}}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                exercise([self.preview, self.apply, call("inspect_route_net", QUERY, {**READ, **changes})])
        for changes in ({"boardId": "src"}, {"net": "GUARD"}, {"session": "other"},
                        {"cursor": "last"}, {"ratlineCursor": "last"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                exercise([self.preview, self.apply, call("inspect_route_net", {**QUERY, **changes}, READ)])
        for changes in ({"type": "Pad"}, {"net": "GUARD"}, {"layerId": 2}, {"layerId": None}):
            geometry = {"items": [{**READ["geometry"]["items"][0], **changes}], "hasMore": False}
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                exercise([self.preview, self.apply, call("inspect_route_net", QUERY, {**READ, "geometry": geometry})])

    def test_answer_must_match_the_written_copy(self):
        for answer in ([], {"saved": False, "copyId": "copy"}, {"saved": True, "copyId": "other"},
                       {"saved": 1, "copyId": "copy"}, {"saved": True}):
            with self.subTest(answer=answer), self.assertRaises(ValueError):
                exercise([self.preview, self.apply, self.read], answer)

    def test_preview_must_match_binding_and_planner_options(self):
        for changes in ({"boardId": "other"}, {"bounds": {**BINDING["bounds"], "left": 0}},
                        {"layer": 2}, {"net": "GUARD"}, {"gridMil": 5}, {"baselineId": "short"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                exercise([call("preview_routes", BINDING, {**PREVIEW, **changes}), self.apply, self.read])
        for changes in ({"gridMil": 5}, {"maxStates": 1000}, {"copyScope": "board-with-schematic"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                exercise([self.preview, call("apply_route_copy", {**APPLY, **changes}, RECEIPT), self.read])
        other_session = {"session": "other"}
        with self.assertRaises(ValueError):
            exercise([call("preview_routes", {**BINDING, **other_session}, PREVIEW),
                      call("apply_route_copy", {**APPLY, **other_session}, RECEIPT), self.read])

    def test_failed_write_cannot_borrow_evidence_from_another_call(self):
        unrelated = call("route_copy_receipt", {"boardId": "src", "requestId": "old"}, {**RECEIPT, "requestId": "old"})
        for changes in ({"state": "partial"}, {"state": "failed"}, {"sourceBoardId": "other"},
                        {"saved": False}, {"requestId": "other"}, {"net": "GUARD"}, {"layer": 2},
                        {"geometryVerified": False}, {"protectedRecordsVerified": False}, {"segments": []}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                write = call("apply_route_copy", APPLY, {**RECEIPT, **changes})
                exercise([self.preview, write, unrelated, self.read])

    def test_order_status_server_and_baseline_are_bound(self):
        wrong_preview = call("preview_routes", BINDING, {**PREVIEW, "status": "blocked"})
        for items in ([wrong_preview, self.apply, self.read],
                      [self.preview, {**self.apply, "arguments": {**APPLY, "baselineId": "b" * 64}}, self.read],
                      [self.preview, {**self.apply, "arguments": {**APPLY, "session": "other"}}, self.read],
                      [self.preview, {**self.apply, "server": "other"}, self.read],
                      [self.preview, {**self.apply, "result": {**self.apply["result"], "isError": True}}, self.read],
                      [self.preview, self.apply, call("apply_route_copy", {**APPLY, "requestId": "r2"},
                                                      {**RECEIPT, "requestId": "r2"}), self.read],
                      [self.preview, self.apply, call("apply_route_copy", APPLY, {**RECEIPT, "copyId": "other"}), self.read],
                      [self.preview, self.apply, {**self.read, "status": "failed"}],
                      [self.preview, self.apply, {"type": "command_execution"}, self.read],
                      [self.preview, self.apply, {"type": "file_change"}, self.read],
                      [self.apply, self.preview, self.apply, self.read],
                      [self.preview, self.read, self.apply]):
            with self.subTest(items=items), self.assertRaises(ValueError):
                exercise(items)


if __name__ == "__main__":
    unittest.main()
