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
             "content": "1→# Fixture", "is_error": True}]}}, {"type": "result", "result": "not json"}]
        calls, parsed, _, reply = read_trace("claude", "\n".join(map(json.dumps, events)), {"fixture": "# Fixture"})
        self.assertEqual(calls, [{"tool": "Read", "success": False}])
        self.assertIsNone(parsed)
        self.assertEqual(reply, "not json")
