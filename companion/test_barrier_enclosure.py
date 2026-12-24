"""Offline Claude events, workbench journal and normal replay for the engineering proof mode."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import barrier_enclosure as enclosure
import model_barrier_claude as barrier
from chatelectra import ROOT, verify
from test_model_barrier import sample


def example():
    obs, old_events, _ = sample()
    obs["evidenceMode"] = enclosure.MODE
    proof = obs["observations"]
    left, bottom, right, top = proof["rectangle"]
    data = {"boardId": obs["boardId"], "targetNet": obs["net"], "guardNet": obs["guard"], "unit": "mil",
            "status": "unreachable", "reason": "closed-projected-cycle", "layers": obs["layers"],
            "geometrySha256": "4e"*32, "ratline": {"id": "actual-ratline-id", "startId": proof["terminals"][0]["id"],
            "endId": proof["terminals"][1]["id"]}, "polygon": [[left, top], [right, top], [right, bottom], [left, bottom]],
            "rectangle": proof["rectangle"], "witnesses": proof["witnesses"], "terminals": proof["terminals"],
            "transitionModel": "vertical vias preserve XY"}
    args = enclosure.arguments(obs)
    events = [{"type": "assistant", "message": {"model": "mock-claude", "content": [
               {"type": "tool_use", "id": "live", "name": barrier.claude_tool(obs), "input": args}]}},
              {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "live",
               "content": [{"type": "text", "text": json.dumps(data)}]}]}}, old_events[-1]]
    journal = [{"event": event, "tool": enclosure.TOOL, "args": args} for event in ("started", "measured", "returned")]
    journal[1]["responseSha256"] = enclosure.summarize(data)["responseSha256"]
    return obs, data, events, journal


def with_response(data, events, journal):
    events[1]["message"]["content"][0]["content"][0]["text"] = json.dumps(data)
    journal[1]["responseSha256"] = enclosure.summarize(data)["responseSha256"]


class EnclosureMode(unittest.TestCase):
    def test_bound_stdio_server_lists_only_the_engineering_tool_and_blocks_other_boards_or_nets(self):
        obs, _, _, _ = example()
        args = enclosure.arguments(obs)
        with tempfile.TemporaryDirectory() as tmp:
            binding = Path(tmp)/"binding.json"
            binding.write_text(json.dumps({"evidenceMode": enclosure.MODE, "session": obs["session"],
                                           "boardId": obs["boardId"], "nets": [obs["net"], obs["guard"]]}))
            requests = [{"id": 0, "method": "tools/list"}]
            for tool, fields in [(barrier.TOOL, args), (enclosure.TOOL, {**args, "session": "wrong"}),
                                 (enclosure.TOOL, {**args, "guardNet": "OTHER"}), (enclosure.TOOL, {**args, "layers": [1]})]:
                requests.append({"id": len(requests), "method": "tools/call", "params": {"name": tool, "arguments": fields}})
            replies = subprocess.run([sys.executable, barrier.__file__, "--serve", str(binding)],
                                     input="\n".join(map(json.dumps, requests)) + "\n", capture_output=True,
                                     check=True, timeout=5, encoding="utf8")
            rows = [json.loads(line)["result"] for line in replies.stdout.splitlines()]
            self.assertEqual([t["name"] for t in rows[0]["tools"]], [enclosure.TOOL])
            self.assertTrue(all(r.get("isError") for r in rows[1:]))

    def test_true_normal_entry_uses_only_the_bound_tool_and_omits_fixture_oracle(self):
        obs, _, events, journal = example()
        def model(args, **kwargs):
            self.assertEqual(args[args.index("--allowedTools") + 1], "mcp__chatelectra_barrier__inspect_locked_enclosure")
            self.assertEqual(args[args.index("--tools")+1], "")
            text = kwargs["input"]
            self.assertIn(obs["boardId"], text)
            for witness in obs["observations"]["witnesses"]:
                for obj in witness["blockerIds"]:
                    self.assertNotIn(obj, text)
            for leak in ("rectangle", "polygon", "inside", "outside", "unreachable", "矩形", "guardTracksMil", "padsMil"):
                self.assertNotIn(leak, text)
            self.assertNotIn("layers", enclosure.arguments(obs))
            binding = json.loads((kwargs["cwd"] / "binding.json").read_bytes())
            self.assertEqual(binding["evidenceMode"], enclosure.MODE)
            (kwargs["cwd"] / "trace.jsonl").write_text("\n".join(map(json.dumps, journal)), encoding="utf8")
            kwargs["stdout"].write("\n".join(map(json.dumps, events)).encode())
            return subprocess.CompletedProcess(args, 0)
        with patch.object(barrier.shutil, "which", return_value="mock-claude"), \
             patch.object(barrier.subprocess, "check_output", return_value="offline-cli"), \
             patch.object(barrier.subprocess, "run", side_effect=model):
            result = barrier.decide(obs)
        self.assertEqual(result["evidenceMode"], enclosure.MODE)
        self.assertNotIn("rejected", result)
        self.assertNotIn(obs["session"], json.dumps(result))
        self.assertEqual(result["workbenchResponseSha256"], [result["reads"][0]["responseSha256"]])

    def test_model_event_and_workbench_result_must_match(self):
        for field in ("no-client-read", "no-server-return", "other-read", "wrong-scope", "reordered-journal", "duplicate"):
            with self.subTest(field=field):
                obs, data, events, journal = example()
                if field == "no-client-read": del events[:2]
                elif field == "no-server-return": journal.pop()
                elif field == "other-read": journal[1]["responseSha256"] = "ab"*32
                elif field == "wrong-scope": events[0]["message"]["content"][0]["input"] = {**enclosure.arguments(obs), "layers": [1]}
                elif field == "reordered-journal": journal.reverse()
                else: events[2:2] = events[:2]
                with self.assertRaises(ValueError):
                    barrier.parse_decision(events, journal, obs)

    def test_unknown_or_wrong_geometry_never_passes_even_with_expected_decision(self):
        for field in ("unknown", "boardId", "guardNet", "layers", "terminals", "witness", "ratline", "polygon", "digest"):
            with self.subTest(field=field):
                obs, data, events, journal = example()
                data = copy.deepcopy(data)
                if field == "unknown": data = {"status": "unknown", "reason": "read-incomplete", "boardId": obs["boardId"]}
                elif field in ("boardId", "guardNet"): data[field] = "other-board-or-net"
                elif field == "layers": data[field] = [1]
                elif field == "terminals": data[field][0]["side"] = data[field][1]["side"]
                elif field == "witness": data["witnesses"][0]["blockerIds"][0] = "wrong-line"
                elif field == "ratline": data["ratline"]["endId"] = "wrong-pad"
                elif field == "polygon": data[field][1], data[field][2] = data[field][2], data[field][1]
                else: data["geometrySha256"] = "absent"
                with_response(data, events, journal)
                result = barrier.parse_decision(events, journal, obs)
                self.assertTrue(result["rejected"])
                self.assertEqual(result["reads"][0]["result"], data)

    def test_timeout_retains_separate_server_and_model_evidence(self):
        obs, _, events, journal = example()
        for rows, stream, started, confirmed, delivered in (
                ([], [], 0, 0, 0), (journal[:2], events, 1, 0, 0), (journal, events[:1], 1, 1, 0), (journal, events, 1, 1, 1)):
            with self.subTest(confirmed=confirmed, delivered=delivered):
                result = barrier.timeout_evidence(stream, rows, obs)
                self.assertEqual(result["returnedCalls"], confirmed)
                self.assertEqual(sum(r["started"] for r in result["workbenchCalls"]), started)
                self.assertEqual(len(result["reads"]), delivered)
                self.assertTrue(result["rejected"])
                self.assertNotIn("answer", result)
        journal[-1]["status"] = "failed"
        failed = barrier.timeout_evidence(events, journal, obs)
        self.assertEqual(failed["returnedCalls"], 1)
        self.assertEqual((failed["reads"], failed["workbenchResponseSha256"]), ([], []))

    def test_normal_archive_verify_rejects_mixed_modes_and_tampered_server_digest(self):
        obs, _, events, journal = example()
        model = barrier.parse_decision(events, journal, obs)
        fixture = ROOT / "tests/cases/blocked-channel/board.json"
        template = ROOT / "docs/evidence/blocked-channel-model.json"
        report = json.loads(template.read_bytes())
        report.update(evidenceMode=enclosure.MODE, model={**model, "milliseconds": 11, "cli": "offline-cli"})
        manifest = {"fixture": "blocked-channel", "fixtureSha256": report["fixtureSha256"], "model": True,
                    "harness": "claude", "evidenceMode": enclosure.MODE}
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            (run / "fixture.json").write_bytes(fixture.read_bytes())
            (run / "manifest.json").write_text(json.dumps(manifest))
            (run / "report.json").write_text(json.dumps(report))
            self.assertEqual(verify(run)["status"], "passed")
            report["model"]["workbenchResponseSha256"] = []
            (run / "report.json").write_text(json.dumps(report))
            with self.assertRaisesRegex(ValueError, "Unconfirmed"):
                verify(run)
            manifest["evidenceMode"] = "net-reads"
            (run / "manifest.json").write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "mode"):
                verify(run)


if __name__ == "__main__":
    unittest.main()
