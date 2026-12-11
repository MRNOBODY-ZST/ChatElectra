import gzip
import json
import unittest

from holdout import digest
from kicad_outline_fidelity import sexpr_tree
from probe_tinyfpga_nc_pins import RESULT, source_rows, summarize
from probe_tinyfpga_project_import import electrical_rows
from review_rescued_tinyfpga import CASE, SCHEMATIC
from tinyfpga_split_junctions import split_wires


def page_records(page):
    records = {}
    for line in page.splitlines():
        if not line.strip():
            continue
        header, payload = line.split("||", 1)
        header = json.loads(header)
        key = header["type"], header.get("id")
        if key in records:
            raise ValueError("Repeated page record")
        records[key] = json.loads(payload.removesuffix("|"))
    return records


class SingletonReadback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((RESULT / "report.json").read_bytes())
        cls.raw = {name: json.loads(gzip.decompress((RESULT / f"{name}.json.gz").read_bytes()))
                   for name in ("baseline-before", "control-before", "control-after", "control-cold")}

    def test_source_names_types_and_unmarked_positions(self):
        source = source_rows()
        self.assertEqual(source, self.report["source"])
        self.assertEqual(len({r["kicad10Net"] for r in source}), 10)
        self.assertTrue(all(r["kicad10Net"].startswith("unconnected-(") and not r["sourceMarkers"]
                            and not r["sourceWires"] for r in source))
        self.assertEqual([(r["ref"], r["pin"], r["name"], r["kicad10PinType"]) for r in source
                          if r["ref"] != "U1"], [("J3", "4", "ID", "passive"), ("U4", "4", "NC", "bidirectional")])
        self.assertEqual({r["pin"] for r in source if r["ref"] == "U1" and r["kicad10PinType"] == "bidirectional"},
                         {"C3", "C4", "C5", "D3", "D7", "E7", "F3", "G5"})
        split, _ = split_wires((CASE / SCHEMATIC).read_bytes())
        self.assertEqual(digest(split), self.report["splitSha256"])
        self.assertFalse(any(isinstance(obj, list) and obj[0] == "no_connect"
                             for obj in sexpr_tree(split, "kicad_sch")))

    def test_every_snapshot_matches_the_bound_project_pins_and_drc_entries(self):
        expected = self.report["source"]
        base = self.report["baseline"]
        control = self.report["control"]
        self.assertNotEqual(base["binding"]["project"], control["binding"]["project"])
        self.assertEqual(len({base["session"], control["session"], control["coldSession"]}), 3)
        prior = json.loads((RESULT.parent / "report.json").read_bytes())["cold"]["electrical"]["pins"]
        for name, raw in self.raw.items():
            role, phase = name.split("-")
            entry = self.report[role]
            with self.subTest(name=name):
                self.assertEqual(json.loads(raw["netlist"])["projectId"], entry["binding"]["project"])
                self.assertEqual(electrical_rows(raw["netlist"])["pins"], prior)
                data = summarize(raw)
                self.assertEqual(data, entry[phase])
                self.assertEqual(data["totalEndpoints"], 224)
                self.assertEqual(len({p["pinId"] for p in data["pins"]}), 10)
                floating = []
                for actual, source in zip(data["pins"], expected, strict=True):
                    marked = phase != "before" and (source["ref"], source["pin"]) == ("J3", "4")
                    self.assertEqual((actual["ref"], actual["pin"], actual["name"], actual["subPart"], actual["net"]),
                                     (source["ref"], source["pin"], source["name"], str(source["unit"]), ""))
                    self.assertEqual(actual["pinType"], {"B": "BI", "P": "Passive"}[source["libraryTypeCode"]])
                    self.assertIs(actual["noConnected"], marked)
                    if not marked:
                        floating.append([entry["binding"]["page"], actual["ref"], actual["pin"], actual["pinId"], "warn"])
                self.assertEqual(data["floatingPinEntries"], sorted(floating))
                self.assertEqual(data["drcRuleRecords"], {"CHECKFLOATPIN": 1, "MISSFOOTPRINT": 51, "SHOWDANDLING": 6})
                self.assertEqual(data["otherDrcSha256"], base["before"]["otherDrcSha256"])

    def test_one_page_override_survives_cold_reopen_with_same_netlist(self):
        control = self.report["control"]
        before = self.raw["control-before"]
        write = control["write"]
        target, = [p for p in before["rows"] if (p["ref"], p["pin"]) == ("J3", "4")]
        self.assertEqual(write["changed"], {"ok": True, "value": {"primitiveId": target["primitiveId"],
                         "pinId": target["pinId"], "noConnect": True}})
        self.assertIs(write["saved"], True)
        self.assertIs(write["stable"]["ok"], True)
        self.assertIs(write["persisted"]["ok"], True)
        self.assertEqual(write["persisted"]["value"]["pendingDocs"], [])
        original = page_records(before["drawing"])
        header = original.pop(("DOCHEAD", None))
        self.assertEqual((header["docType"], header["uuid"]), ("SCH_PAGE", control["binding"]["page"]))
        for phase in ("after", "cold"):
            current = self.raw["control-" + phase]
            self.assertEqual(current["netlist"], before["netlist"])
            records = page_records(current["drawing"])
            head = records.pop(("DOCHEAD", None))
            self.assertEqual((head["docType"], head["uuid"]), (header["docType"], header["uuid"]))
            new, = records.keys() - original.keys()
            self.assertEqual(new[0], "ATTR")
            marker = records.pop(new)
            self.assertEqual((marker["parentId"], marker["key"], marker["value"]), (target["pinId"], "NO_CONNECT", "yes"))
            self.assertEqual(records, original)
