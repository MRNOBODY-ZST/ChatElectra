"""Test Qwiic evidence binding and field comparisons without starting LCEDA."""
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

from fidelity_qwiic import compare_fields, qwiic_checks, read_receipts
from holdout import MANIFEST, ROOT, get_board, inspect_eagle


MINI_BOARD = """<board><classes><class number="0" width="0"/></classes><designrules>
<param name="msWidth" value="6mil"/><param name="mdWireWire" value="6mil"/>
<param name="slThermalIsolate" value="10mil"/><param name="slThermalsForVias" value="0"/>
</designrules><signals><signal name="GND"><polygon layer="1" rank="2" isolate="0.254"/>
<polygon layer="16" rank="2" isolate="0.254"/><contactref element="J2" pad="1"/></signal>
<signal name="ENCODER_A"><wire x1="19.304" y1="19.431" x2="19.05" y2="19.177" layer="1" width="0.1524"/>
<wire x1="21.717" y1="19.05" x2="21.336" y2="19.431" layer="1" width="0.1524"/></signal></signals></board>"""


class QwiicFidelity(unittest.TestCase):
    def setUp(self):
        self.board = ElementTree.fromstring(MINI_BOARD)
        self.spacing, self.rebuilt, self.r1 = read_receipts()

    def check_rows(self):
        return {e["id"]: e for e in compare_fields(self.board, self.spacing, self.rebuilt, self.r1)}

    def test_recomputes_configuration_and_path_encoding_instead_of_reusing_summary(self):
        self.rebuilt["reopenedSameTopGroundGeometry"] = True
        self.rebuilt["topGroundGeometrySha256"] = {"copyAfter": "same", "copyReopened": "same"}
        results = self.check_rows()
        iso = results["qwiic-ground-isolation-config"]
        self.assertEqual(iso["status"], "known-difference")
        self.assertEqual(iso["evidence"]["eagleLocalMil"], {"1": 10, "16": 10})
        self.assertEqual(iso["evidence"]["nativeGeneral"]["clearanceMil"], "6")
        self.assertEqual(results["qwiic-top-fill-path-encoding"]["status"], "known-difference")
        self.assertEqual(results["qwiic-ground-refill-records"]["evidence"]["fillCountsByNativeLayer"][-1], {1: 38, 2: 10})
        self.assertEqual(results["qwiic-physical-zone-to-target-gap"]["status"], "unverified")
        self.assertEqual(results["qwiic-per-pad-thermal-connection"]["status"], "unverified")

    def test_checks_geometrical_and_adapter_fields(self):
        self.board.find("./signals/signal[@name='ENCODER_A']/wire").set("x1", "19.305")
        self.r1["adapter"]["ruleTranslation"]["changes"][-1]["value"] = 0.16
        self.rebuilt["sourceDirectoryChecks"][-1]["sha256"] = "changed"
        results = self.check_rows()
        for name in ("target-anchors", "target-width-translation", "ground-refill-records"):
            self.assertEqual(results["qwiic-" + name]["status"], "mismatch")

    def test_wrong_mask_and_missing_evidence_block_comparisons(self):
        native = json.loads((ROOT / "holdout-native-import.json").read_text(encoding="utf8"))
        result = qwiic_checks(b"<board/>", native)
        self.assertEqual([(r["id"], r["status"]) for r in result], [("qwiic-provenance", "mismatch")])
        with patch("fidelity_qwiic.read_receipts", side_effect=FileNotFoundError("missing")):
            result = qwiic_checks(b"<board/>", native)
        self.assertEqual([(r["id"], r["status"]) for r in result], [("qwiic-provenance", "unverified")])

    def test_frozen_local_input_when_available(self):
        cache = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache") / "ChatElectra" / "holdout-v1"
        if not (cache / "qwiic-twist.brd").exists():
            self.skipTest("The source cache is optional in offline checkouts")
        board = next(b for b in MANIFEST["boards"] if b["id"] == "qwiic-twist")
        mask = inspect_eagle(get_board(board, cache, False), board["targetNet"])[2].encode()
        native = next(b for b in json.loads((ROOT / "holdout-native-import.json").read_text(encoding="utf8"))["boards"]
                      if b["id"] == board["id"])
        rows = {r["id"]: r for r in qwiic_checks(mask, native)}
        self.assertEqual(len(rows), 10)
        for name in ("provenance", "target-anchors", "target-width-translation", "ground-frame-fields", "ground-refill-records"):
            self.assertEqual(rows["qwiic-" + name]["status"], "verified")
        thermal = rows["qwiic-per-pad-thermal-connection"]["evidence"]
        self.assertEqual(thermal["nativeGroundRatlines"], [24, 0, 0])
        self.assertTrue(thermal["sourceAndNativeGroundPadsMatch"])
        layer_result = rows["qwiic-ground-pad-layers"]
        self.assertEqual(layer_result["status"], "verified")
        counts = {"bottom": 1, "multilayer": 3, "top": 9}
        self.assertEqual(layer_result["evidence"]["sourceLayerCounts"], counts)
        stages = layer_result["evidence"]["stages"]
        self.assertEqual(set(stages), {"copyBefore", "copyAfter", "copyReopened"})
        for stage in stages.values():
            self.assertEqual(len(stage["pins"]), 13)
            self.assertEqual((stage["missing"], stage["extra"]), ([], []))
        native["masked"]["boardId"] = "wrong-board"
        self.assertEqual(qwiic_checks(mask, native)[0]["status"], "mismatch")


if __name__ == "__main__":
    unittest.main()
