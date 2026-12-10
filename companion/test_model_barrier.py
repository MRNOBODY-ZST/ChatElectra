import copy
import json
from pathlib import Path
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
                        {"tool": barrier.TOOL, "event": "returned"}])
    events.append({"type": "result", "subtype": "success", "structured_output": record["model"]["answer"], "usage": {}})
    return obs, events, journal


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
            "invented blocker": lambda e, j: e[-1]["structured_output"]["blockerIds"].append("invented"),
            "CLI error": lambda e, j: e[-1].update(subtype="error", is_error=True),
        }
        for name, modify in scenarios.items():
            with self.subTest(name=name):
                obs, events, journal = sample()
                journal = copy.deepcopy(journal)
                modify(events, journal)
                with self.assertRaises(ValueError):
                    barrier.parse_decision(events, journal, obs)

    def test_prompt_omits_native_ids_and_timeout_is_finite(self):
        obs, _, _ = sample()

        def timeout(args, **kwargs):
            self.assertIn("--strict-mcp-config", args)
            self.assertIn("--json-schema", args)
            self.assertIn(barrier.CLAUDE_TOOL, args)
            self.assertLessEqual(kwargs["timeout"], 145)
            self.assertNotIn(obs["observations"]["witnesses"][0]["blockerIds"][0], kwargs["input"])
            cfg = json.loads(Path(args[args.index("--mcp-config") + 1]).read_bytes())
            self.assertEqual(set(cfg["mcpServers"]), {barrier.SERVER})
            raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])

        with patch.object(barrier.shutil, "which", return_value="mock-claude"), \
             patch.object(barrier.subprocess, "check_output", return_value="mock-claude 1"), \
             patch.object(barrier.subprocess, "run", side_effect=timeout), self.assertRaises(subprocess.TimeoutExpired):
            barrier.decide(obs)

    def test_plain_json_result_obeys_same_evidence_gate(self):
        obs, events, journal = sample()
        answer = events[-1].pop("structured_output")
        events[-1]["result"] = "```json\n" + json.dumps(answer) + "\n```"
        self.assertEqual(barrier.parse_decision(events, journal, obs)["answerSource"], "result")
        events[-1]["result"] = json.dumps({**answer, "blockerIds": []})
        with self.assertRaisesRegex(ValueError, "eight measured"):
            barrier.parse_decision(events, journal, obs)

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
