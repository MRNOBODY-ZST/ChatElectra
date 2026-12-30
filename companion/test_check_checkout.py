"""Exercise fresh-checkout reporting without git checkout, npm install or network access."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import check_checkout


PYTHON = "....s\r\nRan 5 tests in 0.123s\r\n\r\nOK (skipped=1)\r\n"
NODE = "\n".join("# "+line for line in (
    "tests 6","suites 1","pass 4","fail 0","cancelled 0","skipped 1","todo 1","duration_ms 90.5"))
VITEST = " Test Files  2 passed (2)\n      Tests  \033[32m4 passed\033[39m | 1 skipped | 1 todo (6)\n"
GEOMETRY = json.dumps({"cases":2,"passed":2,"results":[{"passed":True},{"passed":True}]})


class TestCounts(unittest.TestCase):
    def test_python_skips_and_expected_failures_are_not_passes(self):
        for name in ("evaluation","knowledge","companion","tests","harness-scripts"):
            with self.subTest(suite=name):
                result = check_checkout.test_counts(name,PYTHON.replace("skipped=1","skipped=1, expected failures=2"))
                self.assertEqual(result,{"total":5,"passed":2,"skipped":1,"failed":0,"expectedFailures":2})
        self.assertEqual(check_checkout.test_counts("knowledge","Ran 1 test in 0.00s\n\nOK")["passed"],1)

    def test_python_subtest_failures_can_exceed_test_count(self):
        summary = "Ran 2 tests in 1.003s\n\nFAILED (failures=3, errors=1, unexpected successes=1)"
        counts = check_checkout.test_counts("companion",summary)
        self.assertEqual(counts["total"],2)
        self.assertIsNone(counts["passed"])
        self.assertEqual((counts["failed"],counts["errors"],counts["unexpectedSuccesses"]),(3,1,1))

    def test_node_tap_and_spec_distinguish_skipped_todo_and_cancelled(self):
        for prefix in ("#", "ℹ"):
            log = NODE.replace("#",prefix).replace("pass 4","pass 2").replace("fail 0","fail 1").replace("cancelled 0","cancelled 1")
            for name in ("evaluation-node","skill-scripts"):
                with self.subTest(prefix=prefix,name=name):
                    self.assertEqual(check_checkout.test_counts(name,log),
                                     {"total":6,"passed":2,"skipped":1,"failed":1,"cancelled":1,"todo":1})

    def test_vitest_uses_test_count_not_files_or_terminal_color(self):
        log = VITEST.replace("4 passed","1 failed | 3 passed")
        self.assertEqual(check_checkout.test_counts("extension-tests",log),
                         {"total":6,"passed":3,"failed":1,"skipped":1,"todo":1})

    def test_geometry_counts_match_case_results(self):
        fixture = json.loads(GEOMETRY)
        fixture["passed"] = 1
        fixture["results"][0]["passed"] = False
        self.assertEqual(check_checkout.test_counts("geometry-microtasks",json.dumps(fixture)),
                         {"total":2,"passed":1,"skipped":0,"failed":1})

    def test_no_suite_can_pass_with_only_skips_or_bad_counts(self):
        for name,log in (("extension-tests","Tests 5 skipped (5)"),
                         ("evaluation-node",NODE.replace("pass 4","pass 0").replace("skipped 1","skipped 5")),
                         ("skill-scripts",NODE.replace("pass 4","pass 3").replace("cancelled 0","cancelled 1")),
                         ("geometry-microtasks",'{"cases":0,"passed":0,"results":[]}')):
            with self.subTest(name=name):
                counts = check_checkout.test_counts(name,log)
                self.assertIsNotNone(counts["total"])
                self.assertTrue(check_checkout.test_issue(counts))

    def test_unrecognized_or_contradictory_counts_are_never_zero(self):
        for name,log in (("extension-tests","Test Files 2 passed (2)"),
                         ("extension-tests","Tests 2 passed | 1 failed (2)"),
                         ("extension-tests","Tests 1 passed | 1 passed (2)"),
                         ("extension-tests","Tests 1_0 passed (10)"),
                         ("evaluation-node",NODE.replace("# fail 0","")),
                         ("evaluation-node",NODE.replace("tests 6","tests 5")),
                         ("skill-scripts",NODE+"\n"+NODE),
                         ("evaluation","Ran 2 tests in 1.0s\n"),
                         ("evaluation","Ran 3 tests in ..s\n\nOK"),
                         ("evaluation",PYTHON.replace("skipped=1","skipped=6")),
                         ("knowledge","Ran 2 tests in 1.0s\n\nOK (errors=1)"),
                         ("geometry-microtasks",GEOMETRY.replace('"cases": 2','"cases": true')),
                         ("geometry-microtasks",GEOMETRY.replace('"passed": 2','"passed": 1')),
                         ("geometry-microtasks","not json")):
            with self.subTest(name=name,log=log):
                counts = check_checkout.test_counts(name,log)
                for field in ("total","passed","skipped","failed"):
                    self.assertIsNone(counts[field])
                self.assertTrue(counts["reason"])


class CheckoutEvidence(unittest.TestCase):
    def verify(self, python_log=PYTHON, exit_code=0):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        destination = Path(temp.name)/"evidence"
        def run(command, **options):
            if command[0]=="git":
                if command[1]=="clone":
                    repo = Path(command[-1])
                    (repo/"evaluation").mkdir(parents=True)
                    (repo/"evaluation/a.test.mjs").touch()
                    (repo/"extension/build").mkdir(parents=True)
                    (repo/"extension/build/example.eext").write_bytes(b"fixture")
                return subprocess.CompletedProcess(command,0)
            logs = {"evaluation-node":NODE,"extension-tests":VITEST,"geometry-microtasks":GEOMETRY,
                    "evaluation":python_log,"knowledge":PYTHON,"companion":PYTHON}
            name = Path(options["stdout"].name).stem
            options["stdout"].write(logs.get(name,"no test output").encode())
            return subprocess.CompletedProcess(command,exit_code if name=="evaluation" else 0)
        # macOS platform.platform() may spawn uname through the mocked subprocess.run.
        with patch.object(check_checkout.platform,"platform",return_value="fixture"), \
                patch.object(check_checkout,"output",return_value="fixture"), \
                patch.object(check_checkout.shutil,"which",return_value="npm"), \
                patch.object(check_checkout.subprocess,"run",side_effect=run), patch("sys.stderr",io.StringIO()):
            report = check_checkout.verify(destination,"HEAD",None)
        self.assertEqual(json.loads((destination/"report.json").read_bytes()),report)
        checks = {c["name"]:c for c in report["checks"]}
        for check in checks.values():
            digest = hashlib.sha256((destination/check["log"]).read_bytes()).hexdigest()
            self.assertEqual(check["logSha256"],digest)
        return report,checks

    def test_report_keeps_original_keys_and_counts_only_test_phases(self):
        report,checks = self.verify()
        self.assertEqual(report["status"],"passed")
        self.assertEqual(report["package"]["name"],"example.eext")
        self.assertNotIn("counts",checks["extension-build"])
        self.assertNotIn("counts",checks["dependency-install"])
        self.assertEqual(checks["evaluation"]["counts"],{"total":5,"passed":4,"skipped":1,"failed":0})
        self.assertEqual(checks["extension-tests"]["counts"]["total"],6)

    def test_zero_exit_does_not_override_missing_empty_skipped_or_failed_tests(self):
        for text,total in (("unrecognized",None),("Ran 0 tests in 0.000s\n\nNO TESTS RAN",0),
                           ("Ran 0 tests in 0.000s\n\nOK",0),(PYTHON.replace("skipped=1","skipped=5"),5),
                           ("Ran 1 test in 0.01s\n\nFAILED (failures=1)",1)):
            with self.subTest(log=text):
                report,checks = self.verify(text)
                self.assertEqual(report["status"],"failed")
                self.assertEqual(checks["evaluation"]["exitCode"],0)
                self.assertEqual(checks["evaluation"]["counts"]["total"],total)
                self.assertIn("evaluation.log",report["reason"])
                self.assertNotIn("package",report)

    def test_nonzero_exit_keeps_summary_and_overrides_success_text(self):
        report,checks = self.verify(PYTHON,3)
        self.assertEqual(report["status"],"failed")
        self.assertEqual(checks["evaluation"]["counts"]["passed"],4)
        self.assertIn("exited with 3",report["reason"])
