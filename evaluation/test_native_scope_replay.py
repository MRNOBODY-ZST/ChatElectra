import json
from pathlib import Path
import unittest

from probe_native_route_scope import verify


class NativeScopeProof(unittest.TestCase):
    def setUp(self):
        path=Path(__file__).parent/"rule-regression/native-workbench-scope/report.json"
        self.report=json.loads(path.read_bytes())

    def test_rejects_a_foreign_line_claimed_as_authorized(self):
        item=next(i for i in self.report["qwiic"]["reviewItems"] if i["newNet"]=="GND")
        item["scope"]="allowed"
        with self.assertRaisesRegex(ValueError,"misclassified"):
            verify(self.report)

    def test_rejects_missing_independent_copper_or_host_save(self):
        items=self.report["qwiic"]["nativeDelta"]["sdkAddedLines"]
        line=items.pop()
        with self.assertRaisesRegex(ValueError,"inventories differ"):
            verify(self.report)
        items.append(line)
        self.report["qwiic"]["hostAfter"]["saved"]=True
        with self.assertRaisesRegex(ValueError,"not blocked"):
            verify(self.report)

    def test_rejects_changed_native_id_even_if_sdk_net_counts_are_unchanged(self):
        self.report["qwiic"]["nativeDelta"]["added"][0]["id"]="not-the-observed-object"
        with self.assertRaisesRegex(ValueError,"inventories differ"):
            verify(self.report)

    def test_rejects_candidate_substitution_and_altered_anchor_measurements(self):
        path=Path(__file__).parent/"rule-regression/native-workbench-scope/target-line.json"
        for field in ("candidate","anchor","width","order"):
            with self.subTest(field=field):
                report=json.loads(path.read_bytes())
                target=report["qwiic"]["review"]["targetLine"]
                if field=="candidate": target["line"]["id"]="different"
                if field=="anchor": target["sourceAnchors"][0]["detail"]["start"]["x"]+=.01
                if field=="width": target["widthDeltaMil"]=0
                if field=="order": target["endpointOffsetsMil"].reverse()
                with self.assertRaisesRegex(ValueError,"geometry or source anchor"):
                    verify(report)
