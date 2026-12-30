import io
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import skill_discovery as discovery
from skill_discovery import (CASES, ROOT, SERVER, attachment, fingerprint, grade, read_trace,
                             skill_headings, tool_observation)


class SkillDiscovery(unittest.TestCase):
    def test_project_and_knowledge_materials_exclude_grading_data(self):
        skill = ".agents/skills/probe/SKILL.md"
        wrapper = ".claude/skills/probe/SKILL.md"
        files = {skill: "[example](../../../tests/answer.md)",
                 wrapper: "[forward](../../../.agents/skills/probe/SKILL.md)",
                 "AGENTS.md": "[ref](.agents/skills/probe/SKILL.md)", "CLAUDE.md": "@AGENTS.md",
                 ".agents/skills/probe/references/basics.md": "OK",
                 ".agents/skills/probe/scripts/show.py": "OK",
                 ".agents/skills/probe/agents/openai.yaml": "OK"}
        exclusions = [".agents/skills/probe/evals/intents.json", ".agents/skills/probe/scripts/helper.test.mjs",
                      ".agents/skills/probe/scripts/test_answer.py", ".agents/skills/probe/scripts/__pycache__/x.pyc",
                      ".agents/skills/probe/secrets.txt", "tests/answer.md", "knowledge/queries.json",
                      "evaluation/skill-discovery/cases-v1.json", "training/runs/batch.md"]
        files["training/tools/pad_exit_check.py"] = "runtime"
        exclusions.extend(["training/tools/oshwhub_lessons.py", "training/oshwhub-study/lessons/private.md"])
        allowed = set(files) | discovery.SERVICE
        files.update({rel: "runtime" for rel in discovery.SERVICE})
        files.update({rel: "excluded" for rel in exclusions})

        def fake_git(command, **_):
            if command[1] == "ls-tree":
                return "\0".join(files).encode() + b"\0"
            self.assertEqual(command[1], "archive")
            selected = set(command[command.index("--") + 1:])
            self.assertLessEqual(selected, allowed)
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w") as archive:
                for rel in sorted(selected):
                    data = files[rel].encode()
                    info = tarfile.TarInfo(rel)
                    info.size = len(data)
                    archive.addfile(info, io.BytesIO(data))
            return buf.getvalue()

        reports = []
        for surface in ("skills-only", "repository-entry"):
            with tempfile.TemporaryDirectory() as tmp, patch.object(discovery.subprocess, "check_output", fake_git):
                project = Path(tmp).resolve() / "task"
                report = discovery.stage_project(project, "a" * 40, surface)
                self.assertEqual(report["omittedTargets"], ["tests/answer.md"])
                self.assertTrue((project / wrapper).is_file())
                self.assertTrue((project / "training/tools/pad_exit_check.py").is_file())
                self.assertEqual((project / "AGENTS.md").exists(), surface == "repository-entry")
                self.assertEqual((project / "CLAUDE.md").exists(), surface == "repository-entry")
                self.assertFalse(any((project / path).exists() for path in exclusions + list(discovery.SERVICE)))
                self.assertTrue(all((project.parent / path).is_file() for path in discovery.SERVICE))
                reports.append(report)
        self.assertNotEqual(reports[0]["projectSha256"], reports[1]["projectSha256"])
        self.assertEqual(reports[0]["knowledgeSha256"], reports[1]["knowledgeSha256"])

    def test_reference_evidence_requires_complete_successful_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            name = "review/references/check.md"
            page = root / ".agents/skills" / name
            page.parent.mkdir(parents=True)
            page.write_text("# A method\n\nOne\nTwo", encoding="utf8")
            spec = {"requiredReferences":[name], "expectedAnswer":{"ok":True}}
            for success, output, expected in [(True,"# A method\nOne\nTwo",True),
                                               (False,"# A method\nOne\nTwo",False),
                                               (True,"# A method\nOne",False), (True,name,False)]:
                call = tool_observation("Read", {}, output, success, {}, root=root)
                checks = grade(spec,None,[call],{"ok":True})
                self.assertEqual(checks["methodRead"], expected)
                self.assertFalse(grade(spec,None,[call],{"ok":1})["answerMatches"])

    def test_excerpt_does_not_count_as_a_page_or_a_correct_answer(self):
        cases = json.loads((ROOT/"evaluation/skill-discovery/production.json").read_bytes())
        for case in cases.values():
            (ref,digest), = case["decisionParagraphSha256"].items()
            line, = [l for l in (ROOT/".agents/skills"/ref).read_text(encoding="utf8").splitlines()
                     if discovery.hashlib.sha256(l.strip().encode()).hexdigest() == digest]
            for read, expected in [(line, True), (ref+":13:"+line, True), (line[:30], False)]:
                call = tool_observation("command_execution", {}, read, True, {})
                self.assertEqual(grade(case, None, [call], None),
                                 {"methodRead":False,"decisionParagraphObserved":expected,"answerMatches":False})

    def test_reads_match_the_delivered_skill_instead_of_the_live_checkout(self):
        skill = "review-ddr4-byte-skew"
        text = "---\nname: " + skill + "\n---\n# Distinct frozen body\nCheck the pins\n"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            path = root / ".agents/skills" / skill / "SKILL.md"
            path.parent.mkdir(parents=True)
            path.write_text(text, encoding="utf8")
            headings = skill_headings(root)
            command = {"type": "command_execution", "command": "cat " + str(path), "exit_code": 0}
            events = [{"type": "item.completed", "item": {**command, "aggregated_output": text}},
                      {"type": "turn.completed"}]
            output = "\n".join(map(json.dumps, events))
            self.assertEqual(read_trace("codex", output, headings, root=root)[0][0]["skillBodies"], [skill])
            self.assertFalse(read_trace("codex", output, skill_headings())[0][0]["skillBodies"])

    def test_split_body_requires_complete_matching_lines_from_the_same_file(self):
        skill = "review-ddr4-byte-skew"
        rel = ".agents/skills/" + skill + "/SKILL.md"
        text = (ROOT / rel).read_text(encoding="utf8")
        lines, headings = text.splitlines(), skill_headings()
        pivot = next(i for i, line in enumerate(lines) if i >= len(lines) // 2 and line.strip())
        first = "\n".join(lines[:pivot])
        rest = "\n".join(lines[pivot:])
        numbered = "\n".join(f"{n}→{line}" for n, line in enumerate(lines[pivot:], pivot + 1))

        def part(piece, path=rel, **changes):
            return {"type": "item.completed", "item": {"type": "command_execution", "command": "cat " + path,
                    "aggregated_output": piece, "exit_code": 0, **changes}}

        def trace(*calls):
            events = [*calls, {"type": "turn.completed"}]
            return read_trace("codex", "\n".join(map(json.dumps, events)), headings)[0]

        expected = trace(part(text))[0]["bodySha256"]
        self.assertIn(skill, expected)
        for pair in [(part(first), part(rest)), (part(numbered), part(first, str(ROOT / rel))),
                     (part(first + "\n" + lines[pivot]), part(numbered))]:
            calls = trace(*pair)
            self.assertFalse(calls[0]["bodySha256"])
            self.assertEqual(calls[-1]["bodySha256"], expected)
            self.assertEqual(calls[-1]["combinedSkillBodies"], [skill])
        for chunk in [part(first), part(rest, exit_code=1), part(rest, rel.replace(".agents", ".claude")),
                      part(rest, "../other/" + rel), part(rest, rel + ".bak"), part(rest.replace(lines[pivot], "wrong")),
                      part("\n".join(lines[pivot + 1:]))]:
            with self.subTest(chunk=chunk["item"]["command"]):
                self.assertFalse(any(c.get("skillBodies") for c in trace(part(first), chunk)))
        self.assertFalse(trace(part(rest))[0]["skillBodies"])

    def test_all_project_skills_whole_split_missing_and_repeated_pages(self):
        headings = skill_headings()
        self.assertTrue(headings)
        for name in headings:
            path = ROOT / ".agents/skills" / name / "SKILL.md"
            lines = path.read_text(encoding="utf8").splitlines()
            mid = next(i for i, line in enumerate(lines) if i >= len(lines) // 2 and line.strip())
            for pages, expected in [([lines], True), ([lines[:mid], lines[mid:]], True),
                                    ([lines[:mid], lines[mid + 1:]], False), ([lines[:mid], lines[:mid]], False)]:
                with self.subTest(name=name, pages=list(map(len, pages))):
                    items = [{"type": "item.completed", "item": {"type": "command_execution", "id": str(i),
                              "command": "cat " + str(path), "aggregated_output": "\n".join(chunk), "exit_code": 0}}
                             for i, chunk in enumerate(pages)]
                    trace = "\n".join(map(json.dumps, [*items, {"type": "turn.completed"}]))
                    calls = read_trace("codex", trace, headings)[0]
                    self.assertEqual(any(name in c.get("skillBodies", []) for c in calls), expected)

    def test_archived_observations_keep_their_original_grades(self):
        cases = {fingerprint(case): case for path in CASES.parent.glob("cases-*.json")
                 for case in json.loads(path.read_bytes()).values()}
        for path in CASES.parent.glob("*.json"):
            record = json.loads(path.read_bytes())
            if not record.get("caseHash") or record.get("graderVersion", 1) >= 3:
                continue
            with self.subTest(archive=path.name):
                case = cases[record["caseHash"]]
                checks = grade(case, attachment(case), record["calls"], record["answer"])
                self.assertEqual(checks, record["checks"])
                self.assertEqual(record["state"] == "completed" and all(checks.values()), record["passed"])

    def test_bad_trace_keeps_observations_without_recording_the_bad_line(self):
        first = {"type": "item.completed", "item": {"type": "command_execution", "exit_code": 0, "command": "ls"}}
        reply = {"type": "item.completed", "item": {"type": "agent_message", "text": '{"ok":1}'}}
        end = {"type": "turn.completed"}
        for bad in ['{"type": "private', "null", '{"type":"item.completed"}',
                    '{"type":"turn.started","type":"turn.started"}', '{"type":"error","message":"private"}']:
            with self.subTest(bad=bad):
                trace = "\n".join([json.dumps(first), bad, json.dumps(reply), json.dumps(end)])
                calls, parsed, _, raw, terminal = read_trace("codex", trace, {})
                self.assertEqual(calls[0]["tool"], "command_execution")
                self.assertTrue(terminal["incompleteOrInvalidTrace"])
                self.assertIsNone(parsed)
                self.assertIsNone(raw)
                self.assertNotIn("private", json.dumps([terminal, calls]))
        for text in ['{"ok":1,"ok":2}', '{"ok":NaN}', '{"ok":1e9999}', '```json{"ok":1}']:
            bad = {**reply, "item": {**reply["item"], "text": text}}
            self.assertIsNone(read_trace("codex", "\n".join(map(json.dumps, [bad, end])), {})[1])

    def test_failed_or_contradictory_execution_is_never_body_evidence(self):
        headings = skill_headings()
        skill = next(iter(headings))
        path = ROOT / ".agents/skills" / skill / "SKILL.md"
        item = {"type": "command_execution", "command": "cat " + str(path), "exit_code": 0,
                "aggregated_output": path.read_text(encoding="utf8")}
        for bad in ({"exit_code": False}, {"error": "failed"}, {"status": "failed"}, {"status": "cancelled"}):
            events = [{"type": "item.completed", "item": {**item, **bad}}, {"type": "turn.completed"}]
            calls, *_ = read_trace("codex", "\n".join(map(json.dumps, events)), headings)
            self.assertFalse(calls[0]["success"])
            self.assertNotIn("skillBodies", calls[0])

    def test_broken_tool_json_can_be_retried_without_fabricating_success(self):
        call = {"type": "mcp_tool_call", "server": SERVER, "tool": "kb_show",
                "status": "completed", "arguments": {"id": "missing"}}

        def result(text, **changes):
            return {"type": "item.completed", "item": {**call, "result": {
                "content": [{"type": "text", "text": text}], **changes}}}

        miss = json.dumps({"status": "no_evidence", "id": "missing"})
        reply = {"type": "item.completed", "item": {"type": "agent_message", "text": '{"value":7}'}}
        for bad in [result("private"), result("[]"), result("{}"), result(miss, isError=0)]:
            events = [bad, result(miss), reply, {"type": "turn.completed"}]
            calls, answer, *_ = read_trace("codex", "\n".join(map(json.dumps, events)), {})
            self.assertEqual([c["success"] for c in calls], [False, True])
            self.assertEqual(answer, {"value": 7})
            self.assertNotIn("private", json.dumps(calls))

    def test_ddr4_result_must_cover_the_bound_byte_and_not_only_the_violations(self):
        case = json.loads(CASES.read_bytes())["byte-review"]
        report = attachment(case)
        timing = {row["net"]: row for row in report["timing"]["rows"]}
        rows = [{**pin, **timing[pin["net"]], "withinLimit": abs(float(timing[pin["net"]]["skewPs"])) <= 2}
                for pin in report["dq"]]
        result = {k: report[k] for k in ("boardId", "boardRevision", "byte")}
        result.update(status="outside_reported_limit", rows=rows)

        def check(**changes):
            item = {"type": "mcp_tool_call", "server": SERVER, "tool": case["expectedTool"],
                    "status": "completed", "arguments": {"observation": report},
                    "result": {"content": [{"type": "text", "text": json.dumps({**result, **changes})}]}}
            events = [{"type": "item.completed", "item": item}, {"type": "turn.completed"}]
            calls = read_trace("codex", "\n".join(map(json.dumps, events)), {})[0]
            return grade(case, report, calls, None)["knowledgeBehavior"]

        self.assertTrue(check(rows=rows[::-1]))
        for bad in [{"boardRevision": "other"}, {"rows": [r for r in rows if not r["withinLimit"]]},
                    {"rows": [*rows[:-1], rows[1]]}, {"rows": [*rows[:-1], {**rows[-1], "withinLimit": 1}]},
                    {"rows": [*rows[:-1], {**rows[-1], "skewPs": "1.301"}]}]:
            with self.subTest(bad=bad):
                self.assertFalse(check(**bad))

    def test_runner_retains_failure_receipts_without_cli_or_private_output(self):
        for fake, state in [(SimpleNamespace(stdout="private"), "invalid-trace"),
                            (SimpleNamespace(stdout='{"type":"turn.failed"}'), "turn-failed"),
                            (subprocess.TimeoutExpired("synthetic", 1, output=b"private"), "timed-out"),
                            (subprocess.CalledProcessError(2, "synthetic", output="private"), "exited-2"),
                            (OSError("private"), "launch-error")]:
            with (self.subTest(state=state), tempfile.TemporaryDirectory() as tmp,
                  patch.object(discovery.subprocess, "check_output", return_value="b" * 40),
                  patch.object(discovery, "stage_project", return_value={}),
                  patch.object(discovery, "cli_command", return_value=(["synthetic"], "local", None)),
                  patch.object(discovery, "run_harness", side_effect=[fake]), patch("sys.stdout", new=io.StringIO())):
                path = Path(tmp) / "receipt.json"
                discovery.run("codex", "length-conversion", path)
                receipt = json.loads(path.read_bytes())
                self.assertEqual(receipt["state"], state)
                self.assertFalse(receipt["passed"])
                self.assertNotIn("private", json.dumps(receipt))
                with self.assertRaises(FileExistsError):
                    discovery.run("codex", "length-conversion", path)

    def test_checker_and_answer_require_integer_bits_but_ignore_order(self):
        case = json.loads(CASES.read_bytes())["byte-review"]
        report, expected = attachment(case), case["expectedAnswer"]
        rows = expected["violations"][::-1]
        call = {"tool": case["expectedTool"], "observationHash": fingerprint(report),
                "status": "outside_reported_limit", "success": True, "violations": rows}
        self.assertTrue(grade(case, report, [call], expected)["knowledgeBehavior"])
        for bit in [float(rows[0]["bit"]), None, True]:
            wrong = [{**rows[0], "bit": bit}, rows[1]][::-1]
            checks = grade(case, report, [{**call, "violations": wrong}], {**expected, "violations": wrong})
            self.assertFalse(checks["answerMatches"])
            self.assertFalse(checks["knowledgeBehavior"])

    def test_codex_call_arguments_are_bound_and_a_second_turn_is_rejected(self):
        request = {"type": "mcp_tool_call", "id": "a", "tool": "kb_show",
                   "server": SERVER, "arguments": {"id": "another"}}
        start = {"type": "item.started", "item": request}
        payload = {"status": "no_evidence", "id": "missing"}
        done = {"type": "item.completed", "item": {**request, "arguments": {"id": "missing"},
                "result": {"content": [{"type": "text", "text": json.dumps(payload)}]}, "status": "completed"}}
        reply = {"type": "item.completed", "item": {"type": "agent_message", "text": '{"v":1}'}}
        end = {"type": "turn.completed"}
        for events in [[start, done, reply, end], [reply, end, {"type": "turn.started"}]]:
            self.assertIsNone(read_trace("codex", "\n".join(map(json.dumps, events)), {})[1])

    def test_title_attempt_and_numbered_body_are_distinct(self):
        case = json.loads(CASES.read_bytes())["byte-review"]
        name, headings = case["expectedSkill"], skill_headings()
        path = ROOT / ".agents/skills" / name / "SKILL.md"
        title = tool_observation("command_execution", {}, headings[name], True, headings)
        self.assertFalse(grade(case, None, [title], None)["skillBehavior"])
        lines = path.read_text(encoding="utf8").splitlines()
        numbered = "\n".join(f"  {i}→{line}" for i, line in enumerate(lines, 1))
        body = tool_observation("Read", {"file_path": str(path)}, numbered, True, headings)
        self.assertTrue(grade(case, None, [body], None)["skillBehavior"])
        numbered_shell = "output\n" + numbered.replace("→", "\t") + "\nend"
        self.assertEqual(tool_observation("command_execution", {}, numbered_shell, True, headings)["bodySha256"],
                         body["bodySha256"])
        control = json.loads(CASES.read_bytes())["length-conversion"]
        for tool, args in [("Skill", {"skill": name}), ("Read", {"file_path": str(path)})]:
            failed = tool_observation(tool, args, "", False, headings)
            self.assertFalse(grade(control, None, [failed], None)["skillBehavior"])
            self.assertFalse(grade(case, None, [failed], None)["skillBehavior"])

    def test_missing_card_keeps_the_remaining_trace(self):
        miss = {"status": "no_evidence", "id": "missing"}
        call = {"type": "mcp_tool_call", "server": SERVER, "tool": "kb_show",
                "status": "completed", "arguments": {"id": "missing"},
                "result": {"content": [{"type": "text", "text": json.dumps(miss)}]}}
        events = [{"type": "item.completed", "item": call},
                  {"type": "item.completed", "item": {"type": "agent_message", "text": '{"value":7}'}},
                  {"type": "turn.completed"}]
        calls, answer, *_ = read_trace("codex", "\n".join(map(json.dumps, events)), {})
        self.assertEqual(answer, {"value": 7})
        self.assertEqual(calls[0]["hits"], [])
        self.assertEqual(calls[0]["status"], "no_evidence")

    def test_only_one_finished_codex_turn_with_matched_calls_is_gradeable(self):
        reply = {"type": "item.completed", "item": {"type": "agent_message", "text": '{"v":1}'}}
        end = {"type": "turn.completed"}
        command = {"type": "command_execution", "id": "a", "command": "echo test"}
        start = {"type": "item.started", "item": command}
        done = {"type": "item.completed", "item": {**command, "exit_code": 0}}
        wrong = {"type": "item.completed", "item": {**done["item"], "id": "b"}}
        for events in [[reply], [reply, {"type": "turn.failed"}], [reply, end, end], [end, reply],
                       [reply, done, end], [start, reply, end], [start, wrong, reply, end],
                       [start, done, done, reply, end], [reply, {"type": "turn.failed"}, end]]:
            with self.subTest(events=events):
                _, parsed, _, raw, _ = read_trace("codex", "\n".join(map(json.dumps, events)), {})
                self.assertIsNone(parsed)
                self.assertIsNone(raw)
        valid = [start, done, reply, end]
        self.assertEqual(read_trace("codex", "\n".join(map(json.dumps, valid)), {})[1], {"v": 1})

    def test_codex_completion_must_agree_with_status(self):
        reply = {"type": "item.completed", "item": {"type": "agent_message", "text": "{}"}}
        case = {"expectedSkill": None, "expectedAnswer": {}}
        for status in (None, "completed", "failed", "cancelled", "canceled", "incomplete", "in_progress", False):
            with self.subTest(status=status):
                end = {"type": "turn.completed", "status": status}
                calls, parsed, _, raw, terminal = read_trace("codex", "\n".join(map(json.dumps, [reply, end])), {})
                ok = status in (None, "completed")
                self.assertEqual(all(grade(case, None, calls, parsed).values()), ok)
                self.assertEqual(raw, "{}" if ok else None)
                self.assertEqual(terminal.get("incompleteOrInvalidTrace", False), not ok)

    def test_claude_rejects_orphans_duplicates_and_nonfinal_stops(self):
        result = {"type": "result", "subtype": "success", "is_error": False, "result": '{"v":1}'}
        start = {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "a", "name": "Read", "input": {}}]}}
        done = {"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "a", "content": ""}]}}
        traces = [[done, result], [start, start, done, result], [start, done, done, result],
                  [result, start, done], [start, {**done, "type": "assistant"}, result]]
        traces.extend([{**result, "stop_reason": reason}] for reason in ("refusal", "max_tokens", "tool_use", "pause_turn"))
        for events in traces:
            with self.subTest(events=events):
                self.assertIsNone(read_trace("claude", "\n".join(map(json.dumps, events)), {})[1])

    def test_scope_id_and_citation_must_come_from_the_same_successful_result(self):
        case = json.loads((CASES.parent / "cases-tinyfpga-v1.json").read_bytes())["tinyfpga-result"]
        lookup = case["lookup"]
        card = {"id": lookup["card"], "scope": lookup["scope"], "citations": [lookup["citation"]]}
        show = {"tool": "kb_show", "success": True, "arguments": {"id": card["id"]}, "hits": [card]}
        search = {"tool": "kb_search", "success": True, "hits": [card],
                  "arguments": {"query": "LED", "scope": card["scope"]}}
        answer = {**case["expectedAnswer"], "reason": "有补线，未通过整板导入检查。", "sourceUrls": card["citations"]}
        for good in [show, search]:
            self.assertTrue(all(grade(case, None, [good], answer).values()))
        for bad in [{**show, "success": False}, {**show, "arguments": {"id": "other"}},
                    {**search, "status": "failed"}, {**search, "arguments": {"scope": card["scope"]}},
                    {**show, "hits": [{**card, "citations": lookup["citation"]}]},
                    {**search, "hits": [{**card, "scope": "another"}]},
                    {**search, "arguments": {"query": "LED", "scope": "wrong"}}]:
            self.assertFalse(all(grade(case, None, [bad, {**search, "hits": []}], answer).values()))
        for changes in [{"reason": ""}, {"reason": 1}, {"reason": "English only"}, {"sourceUrls": [lookup["citation"], 0]},
                        {"ratlinesBefore": True}]:
            self.assertFalse(all(grade(case, None, [search], {**answer, **changes}).values()))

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
