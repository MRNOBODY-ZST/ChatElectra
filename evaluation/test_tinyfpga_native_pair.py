from collections import Counter
import gzip
import json
import unittest
from zipfile import ZipFile

from holdout import digest
from probe_tinyfpga_native_pair import ARCHIVE, PCB_NAME, RESULT, analyze, binding
from probe_tinyfpga_project_import import electrical_rows
from review_rescued_tinyfpga import CASE, SCHEMATIC, reference
from tinyfpga_electrical import HASHES
from tinyfpga_split_junctions import split_wires


class RealTinyFpgaPair(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.receipt = json.loads((RESULT / "report.json").read_bytes())
        cls.raw = [json.loads(gzip.decompress((RESULT / (k + "-readback.json.gz")).read_bytes()))
                   for k in ("cold", "portable")]

    def test_bound_hierarchy_survives_packaging_and_fresh_session(self):
        r = self.receipt
        self.assertEqual(r["pcbSha256"], HASHES[PCB_NAME])
        self.assertEqual(r["schematicSha256"], digest(split_wires((CASE / SCHEMATIC).read_bytes())[0]))
        self.assertEqual(r["initial"]["pcbs"], [])
        self.assertEqual(r["beforeAttach"]["boards"], r["initial"]["boards"])
        self.assertEqual(r["existingProjectImport"]["uuid"], r["initial"]["project"])
        self.assertEqual(binding(r["beforeAttach"]), binding(r["attached"]))
        self.assertEqual(len({r[k] for k in ("savedSession", "coldSession", "portableSession")}), 3)
        a, p = binding(r["attached"]), binding(r["portable"])
        self.assertNotEqual(a.pop("project"), p.pop("project"))
        self.assertEqual(a, p)
        self.assertEqual(r["attached"]["boards"], r["portable"]["boards"])
        board, = r["portable"]["boards"]
        self.assertEqual((board["pcb"], board["schematic"]), (p["pcb"], p["schematic"]))
        z = RESULT / ARCHIVE
        self.assertEqual(digest(z.read_bytes()), r["zipSha256"])
        with ZipFile(z) as archive:
            files = {n.removeprefix("TinyFPGA-BX/"): digest(archive.read(n)) for n in archive.namelist()}
            self.assertEqual(files, r["portableFiles"])
            index = json.loads(archive.read("TinyFPGA-BX/TinyFPGA-BX.eprj3"))["profile"]
            self.assertEqual(index["sheets"][p["page"]]["schematic_uuid"], p["schematic"])
            parent = index["schematics"][p["schematic"]]["board"]
            self.assertEqual(index["boards"][parent]["title"], board["name"])
            self.assertEqual(index["pcbs"][p["pcb"]]["board"], parent)
            self.assertEqual(archive.read("TinyFPGA-BX/LICENSE.upstream"), (CASE / "LICENSE.upstream").read_bytes())

    def test_schematic_uids_and_group_membership_match_the_physical_board(self):
        prior = json.loads((CASE / "split-junctions/report.json").read_bytes())["cold"]["electrical"]["pins"]
        frozen, _ = reference()
        expected_physical = Counter((r["ref"], r["pin"], pad["net"]) for r in frozen["endpointRows"] for pad in r["pcbPads"])
        for raw, stage in zip(self.raw, ("attached", "portable"), strict=True):
            result = analyze(raw)
            self.assertEqual(result, self.receipt["analysis"])
            self.assertEqual(result["schematicVsUpstream"]["componentRecords"], 44)
            self.assertEqual(json.loads(raw["sch"]["data"]["netlist"])["projectId"], self.receipt[stage]["project"])
            self.assertEqual(electrical_rows(raw["sch"]["data"]["netlist"])["pins"], prior)
            physical = Counter((c["ref"], p, n) for c in raw["pcb"]["data"] for p, n in c["pins"])
            self.assertEqual(physical, expected_physical)
            self.assertEqual((physical.total(), len(physical)), (231, 224))
            self.assertEqual(len(result["uids"]), 44)
            self.assertEqual(len({u["schKey"] for u in result["uids"]}), 44)
            self.assertTrue(all(u["schKey"] and u["schKey"] == u["schUniqueId"] == u["pcbUniqueId"] for u in result["uids"]))
            extra, = result["pcbOnly"]
            self.assertEqual((extra["ref"], extra["pins"]), ("REF***", []))
            self.assertEqual((result["sameNameAndMembers"], result["renamedWithSameMembers"]), (53, 7))
            self.assertEqual(sum(len(g["members"]) for g in result["groups"]
                                 if g["schNetWithSameMembers"] not in (None, g["pcbNet"])), 18)
            unpaired = [g for g in result["groups"] if g["schNetWithSameMembers"] is None]
            self.assertEqual(len(unpaired), 10)
            self.assertTrue(all(len(g["members"]) == 1 for g in unpaired))
            self.assertEqual(sorted((*g["members"][0], g["pcbNet"]) for g in unpaired),
                             sorted(map(tuple, result["blankSchematicEndpoints"])))

    def test_raw_drc_and_pad_reports_survive_the_zip_round_trip(self):
        cold, reopened = self.raw
        self.assertEqual(cold["pcb"]["data"], reopened["pcb"]["data"])
        self.assertEqual(cold["pcb"]["drc"], reopened["pcb"]["drc"])
        for accessor in (lambda stage: stage["pcb"]["netlist"], lambda stage: stage["sch"]["data"]["netlist"]):
            a, b = [json.loads(accessor(stage)) for stage in self.raw]
            self.assertNotEqual(a.pop("projectId"), b.pop("projectId"))
            self.assertEqual(a, b)
        self.assertEqual(cold["sch"]["drc"], reopened["sch"]["drc"])
        r = self.receipt["analysis"]
        self.assertEqual(r["pcbDrc"], {"Clearance Error": {"Device to TH Pad": 14, "SMD Pad to Via": 1},
                                      "Connection Error": {"+3V3": 3}, "Netlist Error": {"Netlist Error": 1}})
        conn, = [g for g in cold["pcb"]["drc"] if g["name"] == "Connection Error"]
        self.assertEqual(sorted(leaf["obj1"]["suffix"] for leaf in conn["list"][0]["list"]),
                         ["(+3V3): U1_C6", "(+3V3): U1_C8", "(+3V3): U1_H8"])
        self.assertEqual(r["schematicDrcRecords"], {"CHECKFLOATPIN": 1, "MISSFOOTPRINT": 51, "SHOWDANDLING": 6})
        fp, = [e for e in cold["sch"]["drc"] if e["rule"] == "CHECKFLOATPIN"]
        self.assertEqual(len(fp["primitives"]), 10)
        self.assertEqual(r["schematicFootprintPropertiesPopulated"], 0)
