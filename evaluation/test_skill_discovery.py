import json
import unittest

from skill_discovery import CASES, attachment, fingerprint, grade, read_trace


class SkillDiscovery(unittest.TestCase):
    def test_exact_report_and_real_body_read_are_independent_of_final_answer(self):
        case = json.loads(CASES.read_bytes())["byte-review"]
        report = attachment(case)
        review = {"tool": case["expectedTool"], "observationHash": fingerprint(report),
                  "status": "outside_reported_limit", "violations": case["expectedAnswer"]["violations"]}
        checks = grade(case, report, [review], case["expectedAnswer"])
        self.assertEqual(checks, {"skillBehavior": False, "knowledgeBehavior": True, "answerMatches": True})
        review["observationHash"] = fingerprint({"boardRevision": "other"})
        self.assertFalse(grade(case, report, [review], case["expectedAnswer"])["knowledgeBehavior"])

    def test_failed_claude_skill_read_does_not_count_as_body_evidence(self):
        events = [{"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "a", "name": "Read", "input": {}}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "a",
             "content": "1→# Fixture", "is_error": True}]}},
            {"type": "result", "subtype": "success", "is_error": False, "result": "not json"}]
        calls, parsed, _, reply, terminal = read_trace("claude", "\n".join(map(json.dumps, events)), {"fixture": "# Fixture"})
        self.assertEqual(calls, [{"tool": "Read", "success": False}])
        self.assertIsNone(parsed)
        self.assertEqual(reply, "not json")
        self.assertEqual(terminal["answerSource"], "result")

    def test_claude_final_uses_structured_result_or_explicitly_finished_public_text(self):
        assistant = {"type": "assistant", "message": {"stop_reason": "end_turn", "content": [
            {"type": "thinking", "thinking": "unpublished"}, {"type": "text", "text": '{"value":7}'}]}}
        final = {"type": "result", "subtype": "success", "is_error": False}
        for event, value, source in [(final, 7, "final-assistant-text"),
                                     ({**final, "result": '{"value":8}'}, 8, "result"),
                                     ({**final, "structured_output": {"value":9}}, 9, "structured_output")]:
            _, parsed, _, text, terminal = read_trace("claude", "\n".join(map(json.dumps,[assistant,event])),{})
            self.assertEqual(parsed, {"value":value})
            self.assertEqual(terminal["answerSource"], source)
            self.assertNotIn("unpublished", text)

    def test_claude_does_not_grade_intermediate_tool_text_or_failed_results(self):
        msg = {"type":"assistant","message":{"stop_reason":"end_turn","content":[{"type":"text","text":'{"value":7}'}]}}
        result = {"type":"result","subtype":"success","is_error":False}
        cases = [[msg], [msg, result, result], [msg, {**result,"is_error":True,"result":"private error"}],
                 [msg, {**result,"subtype":"error_max_turns","structured_output":{"value":8}}],
                 [{**msg,"parent_tool_use_id":"child"},result], [msg, {"type":"user","message":{}}, result],
                 [{"type":"assistant","message":{"content":msg["message"]["content"],"stop_reason":"tool_use"}}, result],
                 [msg, {"type":"assistant","message":{"content":[{"type":"tool_use","id":"r","name":"Read","input":{}}]}},
                  {**result,"result":"tool still pending"}]]
        for events in cases:
            with self.subTest(events=events):
                _, answer, _, text, terminal = read_trace("claude", "\n".join(map(json.dumps,events)), {})
                self.assertIsNone(answer)
                self.assertIsNone(text)
                self.assertNotIn("answerSource", terminal)
