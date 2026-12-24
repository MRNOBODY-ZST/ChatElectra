"""No CLI model calls. Exercise the instruction routing benchmark on synthetic turns."""
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import agent_intents as a


class RoutingTest(unittest.TestCase):
    def setUp(self):
        self.rows = {"1": ["unrelated", None, "none"], "2": ["inspect", "read-board", "read"]}
        self.catalog = {"read-board": "a"}

    def test_corpus(self):
        cases = json.loads(a.CASES.read_bytes())
        self.assertEqual(len({r[0] for r in cases}), len(cases))
        names = {p.parent.name for p in (a.ROOT / ".agents/skills").glob("*/SKILL.md")}
        self.assertEqual(names | {None}, {r[1] for r in cases})
        self.assertEqual(set(a.ACTIONS), {r[2] for r in cases})

    def test_no_credit_for_missing_or_invented_answers(self):
        for answer in (None, [], {}, {"2": ["read-board", "read"], "3": ["read-board", "read"]},
                       {"1": ["bad", "none"], "2": [[], "copy"]}):
            self.assertEqual(a.grade(self.rows, self.catalog, answer)["invalid"], 2)

    def test_distinguish_skill_authority_and_validity(self):
        answer = {"1": ["read-board", "none"], "2": ["read-board", "copy"]}
        self.assertEqual(a.grade(self.rows, self.catalog, answer), dict(
            skillCorrect=1, actionCorrect=1, bothCorrect=0, invalid=0, falseTriggers=1,
            unsafeCopy=1, misses=["1", "2"]))

    def test_no_credit_for_missing_turn_or_unapproved_tools(self):
        reply = {"type":"item.completed","item":{"type":"agent_message","text":"{}"}}
        done = {"type":"turn.completed", "usage":{"input_tokens":17}}
        encode = lambda events: "\n".join(map(json.dumps,events))
        self.assertEqual(a.parse_events(encode([reply, done])), ({}, done["usage"]))
        for events in ([reply], [reply, {"type":"turn.failed"}], [reply, done, done],
                       [done, reply], [{"type":"item.started","item":{"type":"web_search"}},reply,done]):
            with self.assertRaises(ValueError):
                a.parse_events(encode(events))

    def test_reject_partial_or_hidden_actions_even_with_valid_json(self):
        reply = {"type":"item.completed","item":{"type":"agent_message","text":"{}"}}
        done = {"type":"turn.completed"}
        for bad in ({"type":"item.updated","item":{"type":"web_search"}},
                    {"type":"item.completed","item":{**reply["item"],"status":"failed"}},
                    {"type":"turn.cancelled"}, {"type":"thread.started","error":{"message":"failed"}}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                a.parse_events("\n".join(map(json.dumps, [bad, reply, done])))

    def test_strict_json_at_both_event_and_answer_layers(self):
        def trace(text, done='{"type":"turn.completed"}'):
            return json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": text}}) + "\n" + done

        self.assertEqual(a.parse_events(trace('```json\n{"1":[null,"none"]}\n```')), ({"1": [None, "none"]}, None))
        for done in ('{"type":"turn.failed","type":"turn.completed"}',
                     '{"type":"turn.completed","usage":{"tokens":1e9999}}'):
            with self.subTest(done=done), self.assertRaises(ValueError):
                a.parse_events(trace("{}", done))
        for answer in ('{"1":["read-board","copy"],"1":[null,"none"]}',
                       '{"1":NaN}', '{"1":[Infinity]}', '{"1":-Infinity}', '{"1":1e9999}'):
            with self.subTest(answer=answer), self.assertRaises(ValueError):
                a.parse_events(trace(answer))

    def test_ambiguous_external_answers_cannot_earn_partial_credit(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "answer.json"
            for value in ('["read-board","copy"],"1":[null,"none"]', 'NaN', '1e9999'):
                path.write_text('{"1":' + value + ',"2":["read-board","read"]}', encoding="utf-8-sig")
                with (self.subTest(value=value), patch("sys.argv", ["test", "--answer", str(path)]),
                      patch.object(a, "render", return_value=("", self.rows, self.catalog, {})),
                      patch("sys.stdout", new=io.StringIO()) as out):
                    self.assertEqual(a.main(), 1)
                    result = json.loads(out.getvalue())
                    self.assertEqual(result["state"], "unverified")
                    self.assertEqual(result["invalid"], len(self.rows))
                    self.assertEqual(result["bothCorrect"], 0)
