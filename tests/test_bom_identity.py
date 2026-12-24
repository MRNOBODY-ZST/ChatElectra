"""Reproducible checks with synthetic exports only."""
import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / ".agents/skills/review-imported-netlist/scripts/check_bom_identity.py"


def part(ref, fp="R0603", supplier="0603", bom="yes"):
    return {"props": {"Designator": ref, "Add into BOM": bom, "FootprintName": fp,
                      "Manufacturer Part": "EX0805", "Supplier Part": "Z", "Supplier Footprint": supplier}}


def net(*parts):
    return json.dumps({"version": "2.0.0", "components": dict(enumerate(parts))})


def export(*rows, unicode=False):
    out = io.StringIO(newline="")
    writer = csv.writer(out, delimiter="\t" if unicode else ",")
    writer.writerow(["Quantity", "Designator", "Footprint", "Manufacturer Part", "Supplier Part"])
    writer.writerows(rows)
    return out.getvalue().encode("utf-16" if unicode else "utf-8-sig")


ROW = ["1", "R1", "R0603", "EX0805", "Z"]


class BomIdentityTest(unittest.TestCase):
    def check(self, source, bom, code):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "net.json", Path(tmp) / "bom.csv"
            a.write_text(source, encoding="utf-8")
            b.write_bytes(bom)
            p = subprocess.run([sys.executable, "-B", SCRIPT, a, b], capture_output=True)
            self.assertEqual(p.returncode, code, p.stderr or p.stdout)
            return json.loads(p.stdout)

    def test_group_and_exclusion(self):
        for wide in (True, False):
            j = self.check(net(part("R1"), part("R2"), part("TP1", bom="no")),
                           export(["2", "R1, R2", *ROW[2:]], unicode=wide), 0)
            self.assertEqual(j["excluded"], ["TP1"])
            self.assertEqual(j["rc"]["equalSizeLabels"], ["R1", "R2"])

    def test_conflict_inside_consistent_bom(self):
        j = self.check(net(part("R1", supplier="0805")), export(ROW), 1)
        self.assertFalse(j["fieldDifferences"])
        self.assertEqual(j["rc"]["differentSizeLabels"],
                         [dict(ref="R1", footprint="R0603", supplierFootprint="0805")])

    def test_not_inferred_from_ordering_code(self):
        cases = [("C0603", ""), ("C0603", "1608Metric"), ("C0402_HAND", "0805"), ("C0603", "0603/0805")]
        for fp, supplier in cases:
            j = self.check(net(part("C1", fp, supplier)), export([1, "C1", fp, *ROW[3:]]), 0)
            self.assertEqual(j["rc"]["unverified"], ["C1"])
            self.assertFalse(j["rc"]["equalSizeLabels"])

    def test_missing_extra_and_change(self):
        j = self.check(net(part("R1"), part("R3")),
                       export([1, "R1", "R0402", "ALT", ""], [1, "R2", *ROW[2:]]), 1)
        self.assertEqual(j["missing"], ["R3"])
        self.assertEqual(j["extra"], ["R2"])
        self.assertEqual({v["field"] for v in j["fieldDifferences"]},
                         {"Footprint", "Manufacturer Part", "Supplier Part"})

    def test_reject_empty_ambiguous_inputs(self):
        src = net(part("R1"))
        for doc in (net(), net(part("R1"), part("R1")), net(part("R1", bom=None)),
                    src.replace("2.0.0", "1.0"), '{"components": {}, "components": {}}'):
            self.assertEqual(self.check(doc, export(ROW), 2)["status"], "incomplete")
        for b in (export(), export(ROW, ROW), export([3, *ROW[1:]]), export(ROW[:-1]),
                  b"\x00\x00", b"Quantity,Designator\n1,R1\n"):
            self.assertEqual(self.check(src, b, 2)["status"], "incomplete")


if __name__ == "__main__":
    unittest.main()
