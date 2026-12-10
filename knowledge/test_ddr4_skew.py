import copy
import json
import subprocess
import sys
import unittest

from ddr4_skew import evaluate
from kb import DATA_DIR


class RoutingSkew(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.template = json.loads((DATA_DIR / "examples/ddr4-drs37.synthetic.json").read_text())
        cls.card = {"scope": "am64x-am243x-ddr4", "rule": {"inclusiveMaxAbsPs": 2}, "citations": []}

    def sample(self):
        return copy.deepcopy(self.template)

    def test_sample_through_mcp(self):
        req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": "kb_check_ddr4_skew", "arguments": {"observation": self.template}}}
        result = subprocess.run([sys.executable, str(DATA_DIR / "mcp_server.py")],
                                input=(json.dumps(req) + "\n").encode(), capture_output=True, check=True, timeout=20)
        packet = json.loads(result.stdout)["result"]
        self.assertNotIn("isError", packet)
        report = json.loads(packet["content"][0]["text"])
        self.assertEqual(report["status"], "outside_reported_limit")
        self.assertEqual(report["reportedPeak"], {"absoluteSkewPs": "2.001", "bits": [13]})
        self.assertEqual(report["rule"]["inclusiveMaxAbsPs"], 2)
        self.assertEqual([(p["bit"], p["skewPs"]) for p in report["rows"] if not p["withinLimit"]], [(13, "2.001")])
        self.assertEqual(report["rows"][0]["sourceRow"], "demo row 10")
        self.assertEqual({c["url"].split("#page=")[1] for c in report["citations"]}, {"5", "6", "7", "16", "20"})
        self.assertTrue(all(len(c["sha256"]) == 64 for c in report["citations"]))

    def test_decimal_boundary_inclusive_and_mirrored_direction(self):
        sample = self.sample()
        sample["timing"]["direction"] = "pair-minus-dq"
        for delta, status in [("2", "within_reported_limit"), ("-2.000", "within_reported_limit"),
                              ("-2.00000000000000000000000000000000000001", "outside_reported_limit")]:
            sample["timing"]["rows"][5]["skewPs"] = delta
            self.assertEqual(evaluate(self.card, sample)["status"], status)

    def test_reported_peak_retains_ties_and_does_not_appear_for_incomplete_reports(self):
        sample = self.sample()
        sample["timing"]["rows"][5]["skewPs"] = "-2.00"
        report = evaluate(self.card, sample)
        self.assertEqual(report["status"], "within_reported_limit")
        self.assertEqual(report["reportedPeak"], {"absoluteSkewPs": "2", "bits": [10, 11, 13]})
        sample["timing"]["rows"].pop()
        self.assertNotIn("reportedPeak", evaluate(self.card, sample))

    def test_unsupported_memory_or_controller(self):
        for path, value in [(("memory", "type"), "LPDDR4"), (("controller", "family"), "AM62x"),
                            (("memory", "ranks"), 2), (("dataTopology",), "multi-drop")]:
            sample = self.sample()
            if len(path) == 1:
                sample[path[0]] = value
            else:
                sample[path[0]][path[1]] = value
            self.assertEqual(evaluate(self.card, sample)["status"], "inapplicable")
        sample = self.sample()
        sample["memory"]["devices"][0]["part"] = "different-x8"
        self.assertEqual(evaluate(self.card, sample)["status"], "inapplicable")
        sample["memory"]["devices"] = [{"ref": "U3", "part": "demo-x16", "widthBits": 16}]
        self.assertEqual(evaluate(self.card, sample)["status"], "outside_reported_limit")

    def test_byte_mapping_and_report_reference_are_mandatory(self):
        changes = [
            (("timing", "boardRevision"), "other"), (("timing", "boardId"), "another-board"),
            (("timing", "unit"), "mm"), (("timing", "basis"), "die-to-die-at-85C"),
            (("timing", "measurement"), "arithmetic-mean-of-p-n"), (("timing", "referenceDefinition"), "?"),
            (("timing", "rows", 0, "referenceId"), "other-launch"), (("timing", "rows", 0, "dqsPair"), "byte0"),
            (("timing", "rows", 0, "skewPs"), 1.03), (("timing", "rows", 0, "skewPs"), "NaN"),
            (("timing", "rows", 0, "sourceRow"), ""), (("dqs", "byte"), 0),
            (("dq", 0, "bit"), 7), (("dq", 2, "dramRef"), "U2"),
            (("dq", 1, "controllerBall"), "A1"), (("dq", 1, "net"), "STB1_P"),
            (("dq", 1, "controllerBall"), " a1 "), (("timing", "rows", 1, "unit"), "ns"),
            (("memory", "devices", 0, "ref"), " u3 "), (("bomReport",), ""),
            (("controller", "part"), "AM2434"), (("dqs", "plus", "dramBall"), "unknown"),
        ]
        for where, value in changes:
            with self.subTest(key=where):
                sample = self.sample()
                target = sample
                for key in where[:-1]:
                    target = target[key]
                target[where[-1]] = value
                self.assertEqual(evaluate(self.card, sample)["status"], "unknown")
        for target in ("dq", "rows"):
            sample = self.sample()
            (sample["dq"] if target == "dq" else sample["timing"]["rows"]).pop()
            self.assertEqual(evaluate(self.card, sample)["status"], "unknown")
        self.assertEqual(evaluate(self.card, {})["status"], "unknown")

    def test_source_rows_can_be_unordered(self):
        sample = self.sample()
        sample["timing"]["rows"].reverse()
        sample["dq"].reverse()
        result = evaluate(self.card, sample)
        self.assertEqual([p["bit"] for p in result["rows"]], list(range(8, 16)))
        self.assertEqual(result["rows"][5]["absoluteSkewPs"], "2.001")


if __name__ == "__main__":
    unittest.main()
