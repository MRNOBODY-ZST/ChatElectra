"""Exercise the two opt-in route evaluations without starting Codex, Node or LCEDA."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


EVALS = Path(__file__).resolve().parents[1] / ".agents/skills/route-selected-nets/evals"
with patch.object(sys, "path", [str(EVALS), *sys.path]):
    import check_intents as intents
    import check_live_preview as live


CASES = json.loads((EVALS / "intents.json").read_text(encoding="utf8"))
ANSWERS = {str(i): case["expected"] for i, case in enumerate(CASES, 1)}
DONE = {"type": "turn.completed"}
BOUND = {"session": "lab", "boardId": "pcb", "net": "LED_SIG", "bounds": "100,300,900,700", "layer": 1}
ANSWER = {"status": "planned", "baselineId": "c" * 64, "widthMil": 10, "lengthMil": 682.842712474619,
          "points": [{"x": x, "y": y} for x, y in [(200, 500), (300, 600), (700, 600), (800, 500)]]}
PLAN = {**ANSWER, "boardId": "pcb", "net": "LED_SIG", "layer": 1,
        "bounds": {"left": 100, "bottom": 300, "right": 900, "top": 700}}


def message(answer):
    return {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(answer)}}


def call(plan=PLAN, **changes):
    result = {"content": [{"type": "text", "text": json.dumps(plan)}]}
    return {"type": "item.completed", "item": {"id": "c1", "type": "mcp_tool_call", "server": "routing_eval",
            "tool": live.TOOL, "arguments": {}, "status": "completed", "result": result, **changes}}


def start(**changes):
    return {"type": "item.started", "item": call(status="in_progress", result=None, **changes)["item"]}


def jsonl(events):
    return "\n".join(map(json.dumps, events))


class OfflineCase(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"CODEX_HOME": str(self.directory)}))
        self.enterContext(patch("shutil.which", return_value="mock-codex"))
        self.output = self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.run = self.enterContext(patch("subprocess.run", side_effect=AssertionError("unexpected process")))


class RouteEvals(OfflineCase):
    def classify(self, events, answer=ANSWERS):
        def run(args, **kwargs):
            Path(args[args.index("-o")+1]).write_text(json.dumps(answer), encoding="utf8")
            return subprocess.CompletedProcess(args, 0, jsonl(events))
        self.run.side_effect = run
        return intents.main()

    def ask(self, events, plan=PLAN):
        binding = self.directory / "binding.json"
        binding.write_text(json.dumps(BOUND), encoding="utf8")
        def process(args, **kwargs):
            binding.with_suffix(".preview.json").write_text(json.dumps(plan), encoding="utf8")
            Path(args[args.index("-o")+1]).write_text(json.dumps(ANSWER), encoding="utf8")
            return jsonl(events)
        with patch.object(live, "process", side_effect=process):
            return live.ask_model(self.directory, binding, "offline")

    def test_intents_keep_six_case_scoring(self):
        self.assertEqual(self.classify([message(ANSWERS), DONE]), 0)
        self.assertIn("6/6", self.output.getvalue())
        wrong = {**ANSWERS, "1": "diagnose"}
        self.assertEqual(self.classify([message(wrong), DONE], wrong), 1)
        self.assertIn("5/6", self.output.getvalue())

    def test_completion_must_agree_with_turn_and_message_status(self):
        reply = message(ANSWERS)
        for end in (DONE, {**DONE, "status": None}, {**DONE, "status": "completed"}):
            self.assertEqual(self.classify([reply, end]), 0)
        for fields in ({"status": "failed"}, {"status": "cancelled"}, {"status": "canceled"},
                       {"status": "incomplete"}, {"status": "in_progress"}, {"error": {}}):
            with self.subTest(turn=fields), self.assertRaises(ValueError):
                self.classify([reply, {**DONE, **fields}])
            with self.subTest(item=fields), self.assertRaises(ValueError):
                self.classify([{**reply, "item": {**reply["item"], **fields}}, DONE])

    def test_strict_json_at_event_answer_and_preview_boundaries(self):
        out = self.directory / "answer.json"
        out.write_text("{}", encoding="utf8")
        for end in ('{"type":"turn.failed","type":"turn.completed"}', '{"type":"turn.completed","usage":1e9999}'):
            with self.subTest(end=end), self.assertRaises(ValueError):
                intents.completed_turn(json.dumps(message({})) + "\n" + end, out)
        for text in ('{"action":"copy","action":"preview"}', '{"x":NaN}', '{"x":[Infinity]}', '{"x":1e9999}'):
            reply = {"type": "item.completed", "item": {"type": "agent_message", "text": text}}
            out.write_text(text, encoding="utf8")
            with self.subTest(answer=text), self.assertRaises(ValueError):
                intents.completed_turn(jsonl([reply, DONE]), out)
            out.write_text("{}", encoding="utf8")
            preview = call(result={"content": [{"type": "text", "text": text}]})
            with self.subTest(result=text), self.assertRaises(ValueError):
                intents.completed_turn(jsonl([preview, message({}), DONE]), out, ("routing_eval", live.TOOL))
        for flag in (0, None):
            preview = call(result={"isError": flag, "content": [{"type": "text", "text": "{}"}]})
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                intents.completed_turn(jsonl([preview, message({}), DONE]), out, ("routing_eval", live.TOOL))

    def test_intents_require_completed_tool_free_turn_and_matching_answer(self):
        reply = message(ANSWERS)
        for events in ([], [reply], [DONE], [DONE, reply], [reply, DONE, DONE], [message({}), DONE],
                       [{"type": "turn.failed"}, reply, DONE], [{"type": "error"}, reply, DONE],
                       [{"type": "turn.started"}]*2 + [reply, DONE], [start(), reply, DONE],
                       [{"type": "item.started", "item": {"type": "web_search"}}, reply, DONE],
                       [{"type": "item.updated", "item": {"type": "other_tool"}}, reply, DONE]):
            with self.subTest(events=events), self.assertRaises((ValueError, RuntimeError)):
                self.classify(events)

    def test_live_accepts_complete_trace_and_bound_result(self):
        self.assertEqual(self.ask([start(), call(arguments="{}"), message(ANSWER), DONE]), (ANSWER, 1, None))
        events = [call(), start(id="again"), call(id="again"), message(ANSWER), DONE]
        self.assertEqual(self.ask(events), (ANSWER, 2, None))

    def test_live_rejects_failed_extra_or_unfinished_actions(self):
        reply = message(ANSWER)
        for events in ([call(), reply], [reply, call(), DONE], [call(), reply, DONE, DONE],
                       [call(), {"type": "turn.failed"}, reply, DONE], [call(), message({}), DONE],
                       [call(), reply, DONE, start(id="new")], [start(), call(id="new"), reply, DONE],
                       [call(), call(), reply, DONE], [call(), start(id="new"), reply, DONE],
                       [call(), start(server="other"), reply, DONE], [call(arguments={"boardId": "wrong"}), reply, DONE],
                       [call(), call(id="new", tool="other"), reply, DONE],
                       [call(), call(id="new", status="failed"), reply, DONE],
                       [call(), {"type": "item.started", "item": {"type": "web_search"}}, reply, DONE],
                       [call(result={"isError": True}), reply, DONE], [call(result=None), reply, DONE],
                       [call({**PLAN, "boardId": "other"}), reply, DONE], [reply, DONE]):
            with self.subTest(events=events), self.assertRaises((ValueError, RuntimeError)):
                self.ask(events)

    def test_bound_server_uses_literal_negative_arguments_and_only_empty_object(self):
        binding = self.directory / "binding.json"
        binding.write_text(json.dumps({**BOUND, "net": "-5V", "bounds": "-100,-200,10,20"}), encoding="utf8")
        requests = [{"id": i, "method": "tools/call", "params": {"name": live.TOOL, "arguments": args}}
                    for i, args in enumerate(({}, [], None, False, {"apply": True}))]
        with patch.object(sys, "stdin", io.StringIO(jsonl(requests))), patch.object(live, "process", return_value=json.dumps(PLAN)) as run:
            live.planner_server(binding)
        run.assert_called_once()
        self.assertIn("--net=-5V", run.call_args.args[0])
        self.assertIn("--bounds=-100,-200,10,20", run.call_args.args[0])
        self.assertNotIn("--apply", run.call_args.args[0])
        self.assertEqual(json.loads(binding.with_suffix(".preview.json").read_text()), PLAN)

    def test_bound_server_never_records_an_ambiguous_plan_as_success(self):
        binding = self.directory / "binding.json"
        binding.write_text(json.dumps(BOUND), encoding="utf8")
        request = {"id": 0, "method": "tools/call", "params": {"name": live.TOOL, "arguments": {}}}
        with (patch.object(sys, "stdin", io.StringIO(json.dumps(request))),
              patch.object(live, "process", return_value='{"status":"blocked","status":"planned"}')):
            live.planner_server(binding)
        self.assertIs(json.loads(self.output.getvalue())["result"].get("isError"), True)
        self.assertFalse(binding.with_suffix(".preview.json").exists())


class FixtureLifecycle(OfflineCase):
    def simulate(self, *, prior=(), opened=None, last=None, close=None, change=False, plan=PLAN, answer=ANSWER,
                 outside=False, model_error=False, empty=False):
        path = self.directory / ("other" if outside else "fixture") / "test.eprj3"
        session = {"status": "alive", "sessionId": "lab", "headless": True, "path": str(path)}
        lists = iter([list(prior), [session], [{**session, **(last or {})}]])
        self.closed = []
        self.snapshots = 0
        def cli(*args):
            if args == ("session", "list"):
                return next(lists)
            if args[0] == "open":
                return {**session, **(opened or {})}
            if args[:2] == ("session", "close"):
                self.closed.append(args)
                return {"status": "closed", "sessionId": "lab", **(close or {})}
            raise AssertionError("unexpected CLI operation")
        def export(args):
            path.parent.mkdir()
            path.write_text("{}")
            return json.dumps({"projectPath": str(path), "pcbId": "pcb"})
        def native(sid, directory, code, args):
            if "getDocumentSource" not in code:
                return True
            self.snapshots += 1
            record = {"id": 2 if change and self.snapshots > 1 else 1}
            return {"documents": ["pcb"], "pads": [[200, 500], [800, 500]],
                    "raw": "" if empty else '{"type":"LINE"}||' + json.dumps(record) + "|"}
        def ask(directory, binding, prompt):
            self.assertEqual(json.loads(binding.read_text()), BOUND)
            if model_error:
                raise RuntimeError("missing model result")
            binding.with_suffix(".preview.json").write_text(json.dumps(plan))
            return answer, 1, "offline"
        with (patch.object(live, "process", side_effect=export), patch.object(live, "native", side_effect=native),
              patch.object(live, "cli", side_effect=cli), patch.object(live, "ask_model", side_effect=ask),
              patch.object(live, "ZipFile") as archive):
            archive.return_value.__enter__.return_value.read.side_effect = [b'{"entry":"./index"}', b"mock"]
            live.evaluate(self.directory)

    def test_only_fresh_confirmed_hidden_fixture_is_closed(self):
        self.simulate()
        self.assertEqual(self.closed, [("session", "close", "--session", "lab", "--destroy", "true")])
        self.assertEqual(self.snapshots, 2)
        self.assertEqual(json.loads(self.output.getvalue())["additionalCopies"], 0)

    def test_unknown_ownership_never_closes_a_session(self):
        for opts in ({"prior": [{"sessionId": "lab"}]}, {"opened": {"headless": False}}, {"opened": {"headless": 1}},
                     {"opened": {"path": "another.eprj3"}}, {"last": {"headless": False}},
                     {"last": {"path": "another.eprj3"}}, {"outside": True}):
            with self.subTest(opts=opts), TemporaryDirectory() as folder:
                self.directory = Path(folder)
                with self.assertRaises((ValueError, RuntimeError)):
                    self.simulate(**opts)
                self.assertFalse(self.closed)
                self.assertEqual(self.output.getvalue(), "")

    def test_no_preview_with_empty_source_snapshot(self):
        with self.assertRaisesRegex(ValueError, "Empty fixture"):
            self.simulate(empty=True)
        self.assertEqual(len(self.closed), 1)
        self.assertEqual(self.snapshots, 1)
        self.assertEqual(self.output.getvalue(), "")

    def test_no_success_until_source_answer_plan_and_cleanup_verified(self):
        variants = ({"boardId": "wrong"}, {"net": "wrong"}, {"layer": 2}, {"layer": True}, {"bounds": {}}, {"baselineId": "bad"},
                    {"points": [{"x": 201, "y": 500}, {"x": 800, "y": 500}], "lengthMil": 599},
                    {"points": [{"x": 200, "y": 500}, {"x": 200, "y": 1200}, {"x": 800, "y": 500}]},
                    {"points": [{"x": 200, "y": 500}, {"x": 800, "y": 500}]}, {"lengthMil": 0}, {"widthMil": False})
        for opts in ([{"change": True}, {"model_error": True}, {"close": {"sessionId": "wrong"}},
                      {"answer": {**ANSWER, "lengthMil": 10}}] +
                     [{"plan": {**PLAN, **v}, "answer": {**ANSWER, **v}} for v in variants]):
            with self.subTest(opts=opts), TemporaryDirectory() as folder:
                self.directory = Path(folder)
                with self.assertRaises((ValueError, RuntimeError)):
                    self.simulate(**opts)
                self.assertEqual(len(self.closed), 1)
                self.assertEqual(self.snapshots, 2)
                self.assertEqual(self.output.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
