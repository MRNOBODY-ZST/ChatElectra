"""Negative controls for the manufacturing and protected-record gates of the real Key-Gle repair."""

import json
from pathlib import Path
import unittest

from probe_keygle_paired_workbench import verify


ARCHIVE = Path(__file__).parent / "native-holdout" / "paired-workbench-refill-3"
WORKBENCH = ARCHIVE.parent / "paired-workbench-refill-061"


class RefillReplayTests(unittest.TestCase):
    def setUp(self):
        self.report = json.loads((ARCHIVE / "report.json").read_bytes())

    def test_source_gerbers_cannot_certify_refilled_result(self):
        self.report["measured"]["captureId"] = self.report["preview"]["bottomGapPour"]["captureId"]
        result = verify(ARCHIVE, self.report)
        self.assertEqual(result["status"], "failed-acceptance")
        self.assertFalse(result["checks"]["freshPlot"])
        self.assertIsNone(result["freshPlotNm"])

    def test_refill_can_change_derived_copper_but_not_its_frame(self):
        records = self.report["refilled"]["recordHashes"]
        key = next(k for k in records if json.loads(k)["type"] == "POUR")
        records[key] = "0" * 64
        result = verify(ARCHIVE, self.report)
        self.assertEqual(result["status"], "failed-acceptance")
        self.assertFalse(result["checks"]["protectedAfterRefill"])

    def test_refill_ledger_must_match_the_saved_write(self):
        report = json.loads((WORKBENCH / "report.json").read_bytes())
        report["refillReceipt"]["saved"] = False
        result = verify(WORKBENCH, report)
        self.assertEqual(result["status"], "failed-acceptance")
        self.assertFalse(result["checks"]["normalRefillReceipt"])

    def test_paired_result_design_must_match_the_previous_saved_route(self):
        report = json.loads((WORKBENCH / "report.json").read_bytes())
        report["refillPreview"]["designSha256"] = "b" * 64
        result = verify(WORKBENCH, report)
        self.assertEqual(result["status"], "failed-acceptance")
        self.assertFalse(result["checks"]["normalRefillScope"])
