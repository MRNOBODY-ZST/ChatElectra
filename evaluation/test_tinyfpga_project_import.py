import json
from collections import Counter
from pathlib import Path
import unittest

from probe_tinyfpga_project_import import INPUT_HASH, compare


CASE = Path(__file__).parent / "rule-regression/tinyfpga-electrical"


class TinyFpgaProjectImport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        receipt = json.loads((CASE / "project-import-4.1.128.json").read_bytes())
        cls.attempts = {a["variant"]: a for a in receipt["attempts"]}
        cls.upstream = json.loads((CASE / "upstream-v1.json").read_bytes())
        cls.receipt = receipt

    def test_archive_envelopes_never_published_a_project(self):
        self.assertEqual(self.receipt["host"], "JLCEDA Pro 4.1.128.eafc08c8")
        self.assertEqual(self.receipt["inputSha256"], INPUT_HASH)
        self.assertEqual(len(self.receipt["files"]), 13)
        archives = [a for a in self.attempts.values() if a["filename"].endswith(".zip")]
        self.assertEqual(len(archives), 7)
        for attempt in archives:
            with self.subTest(attempt=attempt["variant"]):
                self.assertEqual(attempt["sdk"], {"returned": None})
                self.assertEqual(attempt["files"], [])
                self.assertEqual(attempt["projects"], [])

    def test_original_schematic_drawing_and_electrical_readback(self):
        project, = self.attempts["schematic-alone"]["projects"]
        self.assertEqual(project["inventory"]["pcbs"], [])
        page, = project["pages"]
        native_schematic, = project["inventory"]["schematics"]
        self.assertEqual((page["project"], page["schematic"], page["page"]),
                         (project["inventory"]["project"], native_schematic["uuid"], native_schematic["pages"][0]["uuid"]))
        self.assertEqual((page["drawingKinds"]["COMPONENT"], page["drawingKinds"]["WIRE"]), (107, 129))
        expected = {(r["ref"], r["pin"]): r["exportNet"] for r in self.upstream["endpointRows"]}
        self.assertEqual(compare(page["electrical"], expected), page["comparison"])
        self.assertEqual(page["comparison"]["commonPins"], 0)
        self.assertEqual(page["comparison"]["expectedPins"], 224)
        self.assertEqual(page["comparison"]["expectedGroups"], 70)
        self.assertEqual(page["electrical"]["refs"], [])
        self.assertEqual(page["electrical"]["pins"], [])

    def test_pcb_control_matches_all_duplicate_pads_without_a_sheet(self):
        project, = self.attempts["pcb-control"]["projects"]
        self.assertEqual(project["inventory"]["schematics"], [])
        pcb, = project["pcbs"]
        self.assertEqual(len(pcb["parts"]), 45)
        actual = Counter((part["ref"], pin, net) for part in pcb["parts"] for pin, net in part["pins"] if pin and net)
        expected = Counter((r["ref"], r["pin"], pad["net"]) for r in self.upstream["endpointRows"]
                           for pad in r["pcbPads"] if pad["net"])
        self.assertEqual(actual.total(), 231)
        self.assertEqual(actual, expected)
