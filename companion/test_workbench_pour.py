"""Exercise the workbench's live and offline bottom-pour review without a user EDA session."""
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import workbench_mcp


TOOL = "review_pour_clearance"
BOARD = "a" * 32
CAPTURE = "1" * 32
QUERY = {"boardId": BOARD, "traceId": "-segment-9", "traceNet": "-SENSE", "pourNet": "GND"}
LIVE = {**QUERY, "session": "session-fixture"}
OFFLINE = {**QUERY, "captureId": CAPTURE}
ARTIFACTS = ("native.json", "bottom-full.gbl", "bottom-copperfilled.gbl")


def rpc(requests):
    lines = "".join(json.dumps({"jsonrpc": "2.0", "id": i, **request}) + "\n"
                    for i, request in enumerate(requests, 1))
    output = io.StringIO()
    with patch.object(sys, "stdin", io.StringIO(lines)), patch.object(sys, "stdout", output):
        workbench_mcp.serve()
    replies = [json.loads(line) for line in output.getvalue().splitlines()]
    if [r["id"] for r in replies] != list(range(1, len(requests) + 1)):
        raise AssertionError("MCP response IDs differ from request order")
    return [r["result"] for r in replies]


def call(args):
    return {"method": "tools/call", "params": {"name": TOOL, "arguments": args}}


def evidence(directory, board=BOARD):
    directory.mkdir(exist_ok=True)
    manifest = {"boardId": board, "sessionId": LIVE["session"], "trace": {"id": QUERY["traceId"],
                "net": QUERY["traceNet"], "layer": 2}, "pourNet": QUERY["pourNet"]}
    (directory / "native.json").write_text(json.dumps(manifest), encoding="utf8")
    for name in ARTIFACTS[1:]:
        (directory / name).write_bytes(b"G04 synthetic witness*\n")


def bounded():
    return {"status": "bounded", "boardId": BOARD, "sessionId": LIVE["session"],
            "trace": {"id": QUERY["traceId"], "net": QUERY["traceNet"], "layer": 2}, "pourNet": QUERY["pourNet"],
            "lowerNm": 24990, "upperNm": 25010, "designSha256": "d" * 64, "nativeSha256": "b" * 64,
            "gerberSha256": {name: "c" * 64 for name in ARTIFACTS[1:]}}


class WorkbenchPour(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Path(temp.name).resolve()
        setting = patch.object(os, "environ", {**os.environ, "CHATELECTRA_POUR_CAPTURES": str(self.store)})
        setting.start()
        self.addCleanup(setting.stop)

    def test_discovery_describes_local_capture_writes_and_rejects_extra_fields(self):
        # Launch the project entry exactly as a harness using stdio would.
        request = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        proc = subprocess.run([sys.executable, "-B", str(Path(workbench_mcp.__file__))],
                              input=json.dumps(request) + "\n", text=True, encoding="utf8",
                              capture_output=True, timeout=10, check=True)
        reply = json.loads(proc.stdout)
        self.assertEqual((reply["jsonrpc"], reply["id"]), ("2.0", 1))
        listing = reply["result"]
        matches = [t for t in listing["tools"] if t["name"] == TOOL]
        self.assertEqual(len(matches), 1)
        schema = matches[0]["inputSchema"]
        self.assertFalse(matches[0]["annotations"]["readOnlyHint"])
        self.assertFalse(matches[0]["annotations"]["destructiveHint"])
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(set(schema["properties"]), set(QUERY) | {"session", "captureId", "additionalPourNets"})
        self.assertEqual(set(schema["required"]), set(QUERY))
        for selector in ("captureId", "session"):
            self.assertIn(selector, matches[0]["description"])

    def test_rpc_rejects_conflicting_modes_paths_and_incomplete_queries_before_running_tools(self):
        failures = [
            QUERY, {**LIVE, "captureId": CAPTURE}, {**LIVE, "unexpected": "ignored?"},
            {**LIVE, "pourNet": LIVE["traceNet"]}, {**OFFLINE, "captureId": "../outside"},
            {**OFFLINE, "captureId": str(self.store)}, {**OFFLINE, "captureId": "1" * 31},
            {**OFFLINE, "captureId": "G" * 32}, {**LIVE, "traceId": "  "}, {**LIVE, "pourNet": None},
            *[{**LIVE, "additionalPourNets": value} for value in ("VUSB", None, [32], [""], [" padded"],
                                                                 ["GND"], [QUERY["traceNet"]], ["VUSB", "VUSB"])],
            *[{k: v for k, v in LIVE.items() if k != field} for field in QUERY],
        ]
        with patch("workbench_pour.run_harness", side_effect=AssertionError("invalid request launched a child")):
            responses = rpc([call(args) for args in failures])
        for args, response in zip(failures, responses):
            with self.subTest(args=args):
                self.assertTrue(response.get("isError"))
                self.assertTrue(response["content"][0]["text"].strip())

    def check_command(self, command, *, live):
        self.assertEqual(Path(command[0]).resolve(), Path(sys.executable).resolve())
        script = "capture_pour_clearance.py" if live else "review_pour_distance.py"
        script_index = next(i for i, part in enumerate(command) if Path(part).name == script)
        directory = Path(command[script_index + 1])
        self.assertEqual(directory.parent.resolve(), self.store.resolve())
        self.assertRegex(directory.name, r"^[0-9a-f]{32}$")
        flags = {f"--trace-id={QUERY['traceId']}", f"--trace-net={QUERY['traceNet']}",
                 f"--pour-net={QUERY['pourNet']}"}
        if live:
            flags.update({f"--board-id={BOARD}", f"--session={LIVE['session']}"})
        self.assertCountEqual(command[script_index + 2:], flags)
        return directory

    def test_live_capture_bound_intervals_and_offline_readback_use_distinct_commands(self):
        raw = bounded()

        def collect(command, prompt, cwd, timeout):
            target = self.check_command(command, live=True)
            self.assertEqual(Path(cwd).resolve(), (workbench_mcp.ROOT / "evaluation").resolve())
            self.assertEqual(prompt, "\n")
            self.assertEqual(timeout, 210)
            self.assertFalse(target.exists())
            evidence(target)
            return subprocess.CompletedProcess(command, 0, json.dumps({**raw, "captureDir": str(target)}), "")

        with patch("workbench_pour.run_harness", side_effect=collect) as child:
            first = workbench_mcp.call_action(TOOL, LIVE)
        child.assert_called_once()
        self.assertEqual((first["status"], first["lowerNm"], first["upperNm"]), ("bounded", 24990, 25010))
        self.assertEqual(first["gerberSha256"], raw["gerberSha256"])
        directory = self.store / first["captureId"]
        self.assertEqual(Path(first["captureDir"]).resolve(), directory.resolve())

        def replay(command, *_):
            self.assertEqual(self.check_command(command, live=False), directory)
            return subprocess.CompletedProcess(command, 0, json.dumps(raw), "")

        with patch("workbench_pour.run_harness", side_effect=replay) as child:
            response, = rpc([call({**QUERY, "captureId": directory.name})])
        child.assert_called_once()
        self.assertFalse(response.get("isError"))
        second = json.loads(response["content"][0]["text"])
        for field in ("status", "lowerNm", "upperNm", "nativeSha256", "gerberSha256", "captureId", "captureDir"):
            self.assertEqual(first[field], second[field])

    def test_failed_live_capture_does_not_announce_unpublished_evidence(self):
        def failed(command, *_):
            target = self.check_command(command, live=True)
            target.mkdir()
            (target / "native.json").write_text("{}", encoding="utf8")
            raise subprocess.CalledProcessError(1, command, output=json.dumps({
                "status": "unknown", "reason": "incomplete-pair", "captureDir": str(target),
                "captureId": CAPTURE}), stderr="")

        with patch("workbench_pour.run_harness", side_effect=failed):
            data = workbench_mcp.call_action(TOOL, LIVE)
        self.assertEqual(data["status"], "unknown")
        for field in ("captureId", "captureDir", "lowerNm", "upperNm"):
            self.assertNotIn(field, data)

    def test_live_union_rejects_a_partial_worker_scope(self):
        def capture(command, *_):
            self.assertEqual(command.count("--additional-pour-net=-VUSB"), 1)
            evidence(Path(command[2]))
            return subprocess.CompletedProcess(command, 0, json.dumps(bounded()), "")

        with patch("workbench_pour.run_harness", side_effect=capture):
            response = workbench_mcp.call_action(TOOL, {**LIVE, "additionalPourNets": ["-VUSB"]})
        self.assertEqual(response, {"status": "unknown", "reason": "measurement-identity-mismatch"})

    def test_bounded_requires_a_successful_worker_exit_even_if_files_were_published(self):
        def mismatched(command, *_):
            evidence(self.check_command(command, live=True))
            raise subprocess.CalledProcessError(1, command, output=json.dumps(bounded()), stderr="")

        with patch("workbench_pour.run_harness", side_effect=mismatched):
            data = workbench_mcp.call_action(TOOL, LIVE)
        self.assertEqual(data["status"], "unknown")
        self.assertNotIn("lowerNm", data)
        self.assertNotIn("upperNm", data)

    def test_live_bounded_response_without_published_files_has_no_distance_or_capture(self):
        completed = subprocess.CompletedProcess([], 0, json.dumps(bounded()), "")
        with patch("workbench_pour.run_harness", return_value=completed):
            data = workbench_mcp.call_action(TOOL, LIVE)
        self.assertEqual(data["status"], "unknown")
        for field in ("captureId", "captureDir", "lowerNm", "upperNm"):
            self.assertNotIn(field, data)

    def test_large_frame_inventories_keep_measurement_and_point_to_local_evidence(self):
        evidence(self.store / CAPTURE)
        raw = {**bounded(), "pourFrames": [
            {"parent": f"frame-{i}", "pouredId": f"poured-{i}", "fillCount": 3} for i in range(2000)]}
        child = subprocess.CompletedProcess([], 0, json.dumps(raw), "")
        with patch("workbench_pour.run_harness", return_value=child):
            reply, = rpc([call(OFFLINE)])
        body = reply["content"][0]["text"]
        self.assertLessEqual(len(body.encode("utf8")), 8192)
        data = json.loads(body)
        self.assertTrue(data["responseCompacted"])
        self.assertEqual(data["pourFrameCount"], 2000)
        self.assertNotIn("pourFrames", data)
        self.assertEqual(data["frameEvidence"], "native.json#/frames")
        self.assertEqual(data["gerberSha256"], raw["gerberSha256"])
        self.assertEqual((data["captureId"], data["lowerNm"], data["upperNm"]), (CAPTURE, 24990, 25010))

    def test_timeout_after_publication_keeps_the_evidence_for_replay(self):
        def timed_out(command, prompt, cwd, timeout):
            target = self.check_command(command, live=True)
            evidence(target)
            raise subprocess.TimeoutExpired(command, timeout)

        with patch("workbench_pour.run_harness", side_effect=timed_out):
            result = workbench_mcp.call_action(TOOL, LIVE)
        self.assertEqual((result["status"], result["timeoutSeconds"]), ("unknown", 210))
        self.assertIn("timeout", result["reason"])
        self.assertNotIn("lowerNm", result)
        self.assertNotIn("upperNm", result)
        self.assertEqual(Path(result["captureDir"]).resolve(), (self.store / result["captureId"]).resolve())

    def test_real_offline_review_of_an_incomplete_manifest_returns_unknown_and_no_distance(self):
        # Run the real offline Python helper. This manifest cannot substantiate a distance.
        directory = self.store / CAPTURE
        evidence(directory)
        response, = rpc([call(OFFLINE)])
        self.assertFalse(response.get("isError"), response)
        result = json.loads(response["content"][0]["text"])
        self.assertEqual(result["status"], "unknown")
        self.assertIn("missing-capture-field", result["reason"])
        self.assertNotIn("lowerNm", result)
        self.assertNotIn("upperNm", result)

    def test_real_stdio_replays_the_published_bmp280_capture_from_an_external_project(self):
        case = workbench_mcp.ROOT / "evaluation/rule-regression/bmp280-user-pour-entry"
        receipt = json.loads((case / "live-entry-1.json").read_bytes())
        shutil.copytree(case / "capture", self.store / CAPTURE)
        query = {"captureId": CAPTURE, "boardId": receipt["boardId"], "traceId": receipt["traceId"],
                 "traceNet": "CS", "pourNet": "GND"}
        message = {"jsonrpc": "2.0", "id": 1, **call(query)}
        proc = subprocess.run([sys.executable, str(Path(workbench_mcp.__file__).resolve())], cwd=self.store, env=os.environ,
                              input=json.dumps(message) + "\n", capture_output=True, encoding="utf8", timeout=30, check=True)
        reply = json.loads(proc.stdout)["result"]
        self.assertFalse(reply.get("isError"), reply)
        result = json.loads(reply["content"][0]["text"])
        self.assertEqual(result.pop("captureId"), CAPTURE)
        self.assertEqual(Path(result.pop("captureDir")), self.store / CAPTURE)
        self.assertEqual(result, {k: v for k, v in receipt["live"].items() if k != "captureDir"})

    def test_keygle_union_from_real_capture_and_incomplete_requested_set(self):
        case = workbench_mcp.ROOT / "evaluation/native-holdout"
        capture = case / "direct-gap-capture-2"
        manifest = json.loads((capture / "native.json").read_bytes())
        shutil.copytree(capture, self.store / CAPTURE)
        query = {"boardId": manifest["captureStart"]["boardId"], "captureId": CAPTURE,
                 "traceId": manifest["trace"]["id"], "traceNet": "KEY1", "pourNet": "GND"}
        union_reply, single_reply = rpc([call({**query, "additionalPourNets": ["VUSB"]}), call(query)])
        union = json.loads(union_reply["content"][0]["text"])
        self.assertEqual((union["status"], union["pourNets"]), ("bounded", ["GND", "VUSB"]))
        self.assertEqual((union["lowerNm"], union["upperNm"]), (202519, 202539))
        self.assertNotIn("pourNet", union)
        single = json.loads(single_reply["content"][0]["text"])
        self.assertEqual(single["status"], "unknown")
        self.assertNotIn("lowerNm", single)

    def test_bounded_reply_requires_the_requested_board_trace_and_pour(self):
        evidence(self.store / CAPTURE)
        for path, value in ((("boardId",), "other-board"), (("trace", "id"), "other-line"),
                            (("trace", "net"), "other-signal"), (("trace", "layer"), 1), (("pourNet",), "VDD")):
            with self.subTest(path=path):
                raw = bounded()
                (raw if len(path) == 1 else raw[path[0]])[path[-1]] = value
                completed = subprocess.CompletedProcess([], 0, json.dumps(raw), "")
                with patch("workbench_pour.run_harness", return_value=completed):
                    response, = rpc([call(OFFLINE)])
                if response.get("isError"):
                    self.assertTrue(response["content"][0]["text"].strip())
                else:
                    data = json.loads(response["content"][0]["text"])
                    self.assertEqual(data["status"], "unknown")
                    self.assertNotIn("lowerNm", data)
                    self.assertNotIn("upperNm", data)
