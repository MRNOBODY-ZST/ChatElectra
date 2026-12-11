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
