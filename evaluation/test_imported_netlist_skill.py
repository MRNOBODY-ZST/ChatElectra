"""Exercise the Skill through its normal file inputs, including two independently reopened real projects."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".agents/skills/review-imported-netlist/scripts/compare_netlists.py"
BANK = ROOT / "tests/cases/eco-4l/bank"
TINY = ROOT / "evaluation/rule-regression/tinyfpga-electrical"


def run(source, host, *args):
    proc = subprocess.run([sys.executable, "-B", str(SCRIPT), str(source), str(host), *args], capture_output=True)
    return proc.returncode, json.loads(proc.stdout)


class ImportedNetlist(unittest.TestCase):
    def test_real_raw_positive_and_visible_but_electrically_empty_page(self):
        code, report = run(BANK / "schematic-readback.json", BANK / "qualified-source-jlceda.json")
        self.assertEqual((code, report["status"], report["sameNameAndMembers"], len(report["endpoints"])), (0, "match", 43, 88))
        code, report = run(TINY / "upstream-v1.json", TINY / "project-import-4.1.128.json",
                           "--host-at", "/attempts/7/projects/0/pages/0/electrical")
        self.assertEqual((code, report["status"], report["sourceNamedGroups"], len(report["missingComponents"])),
                         (1, "empty-host-netlist", 70, 44))
        self.assertEqual(report["host"]["page"], "30968987fbc1647d")
        self.assertEqual(report["host"]["drawingRecords"], 944)
        self.assertEqual(len(report["endpoints"]), 224)
        self.assertTrue(all(r["state"] == "missing-in-host" for r in report["endpoints"]))
        template = ROOT / "evaluation/rule-regression/tinyfpga-paired-workbench/trial-3.json"
        code, report = run(TINY / "upstream-v1.json", template, "--host-at", "/originalPages/0/electrical")
        self.assertEqual((code, report["status"], report["host"]["drawingRecords"], report["host"]["originalSchematicImported"]),
                         (1, "empty-host-netlist", 34, False))

    def test_kicad_group_rename_split_and_explicitly_unassigned_pin(self):
        with tempfile.TemporaryDirectory() as folder:
            src, dst = Path(folder)/"source.net", Path(folder)/"host.json"
            src.write_text('(export (version D) (components (comp (ref J1)) (comp (ref R1))) (nets '
                           '(net (code 1) (name A) (node (ref J1) (pin 1)) (node (ref R1) (pin 1))) '
                           '(net (code 2) (name B) (node (ref J1) (pin 2)) (node (ref R1) (pin 2)))))')
            parts = [{"ref": ref, "uid": ref, "pins": [["1","A2"],["2","B"]]} for ref in ("J1","R1")]
            dst.write_text(json.dumps({"sch": parts}))
            code, report = run(src, dst)
            self.assertEqual((code, report["status"], report["sameNameAndMembers"]), (1, "equivalent-groups-with-renamed-nets", 1))
            self.assertEqual(report["renamedWithIdenticalMembers"][0]["members"], [["J1","1"],["R1","1"]])
            parts[0]["pins"][1][1] = ""
            parts[1]["pins"].pop(0)
            dst.write_text(json.dumps({"sch": parts}))
            code, report = run(src, dst)
            self.assertEqual((code, report["status"]), (1, "different"))
            pins = {(r["ref"],r["pin"]):r["state"] for r in report["endpoints"]}
            self.assertEqual((pins["J1","2"],pins["R1","1"],pins["R1","2"]),
                             ("host-unassigned","missing-in-host","same-name-group-changed"))
            parts[0]["pins"].append(parts[0]["pins"][0])
            dst.write_text(json.dumps({"sch": parts}))
            self.assertEqual(run(src,dst)[1]["status"], "incomplete")

    def test_unknown_observation_and_duplicate_raw_json_keys_are_not_empty_pages(self):
        with tempfile.TemporaryDirectory() as folder:
            host = Path(folder)/"host.json"
            for data in ('{"status":"no-netlist-returned"}', '{"version":"2.0.0","components":{},"components":{}}'):
                host.write_text(data)
                code, report = run(BANK/"schematic-readback.json", host)
                self.assertEqual((code, report["status"], report["input"]), (2, "incomplete", "host"))
