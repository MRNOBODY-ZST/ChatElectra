"""Synthetic LCEDA tab exports. No real project or supplier data."""
import contextlib
import csv
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "training" / "tools"))
import compare_eda_boms as bom

HEADER = "No.\tQuantity\tComment\tDesignator\tFootprint\tValue\tManufacturer Part\tManufacturer\tSupplier Part\tSupplier".split("\t")
ROW = ["1", "1", "1kΩ", "R1", "R0603", "1kΩ", "R-A", "Maker", "A1", "Source"]


def row(**updates):
    line = dict(zip(HEADER, ROW))
    line.update(updates)
    return [line[k] for k in HEADER]


class CompareBom(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.sch = Path(area.name) / "sheet.csv"
        self.pcb = Path(area.name) / "board.csv"
        self.export(self.sch, [ROW])
        self.export(self.pcb, [ROW])

    def export(self, path, lines, codec="utf-16", header=HEADER):
        with path.open("w", encoding=codec, newline="") as file:
            writer = csv.writer(file, delimiter="\t")
            writer.writerow(header)
            writer.writerows(lines)

    def cli(self, *args):
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            return bom.main([str(self.sch), str(self.pcb), *args])

    def test_split_group_reordered_columns_and_encoding(self):
        self.export(self.sch, [row(Quantity="2", Designator="R2, R1")])
        self.export(self.pcb, [ROW[::-1], row(Designator="R2")[::-1]], "utf-8-sig", HEADER[::-1])
        report = bom.compare(self.sch, self.pcb)
        self.assertEqual(report["status"], "same-fields")
        self.assertEqual(report["schematic"]["parts"], 2)
        self.assertNotEqual(report["schematic"]["sha256"], report["pcb"]["sha256"])
        self.assertEqual(self.cli(), 0)

    def test_equal_totals_conceal_replaced_ref(self):
        self.export(self.pcb, [row(Designator="R2")])
        report = bom.compare(self.sch, self.pcb)
        self.assertEqual(report["onlyPcb"], ["R2"])
        self.assertEqual(report["onlySchematic"], ["R1"])
        self.assertFalse(report["changed"])

    def test_independent_text_drift(self):
        for key in HEADER[2:3] + HEADER[4:]:
            with self.subTest(field=key):
                self.export(self.sch, [row(**{key: ""})])
                delta = bom.compare(self.sch, self.pcb)["changed"]
                self.assertEqual(delta, {"R1": {key: {"schematic": "", "pcb": ROW[HEADER.index(key)]}}})

    def test_equal_missing_fields_do_not_indicate_purchase_readiness(self):
        for p in (self.sch, self.pcb):
            self.export(p, [row(**{"Supplier Part": ""})])
        self.assertEqual(bom.compare(self.sch, self.pcb)["status"], "same-fields")

    def test_value_and_code_independent_even_with_fixed_mpn(self):
        self.export(self.sch, [row(Value="10kΩ", **{"Supplier Part": ""})], "utf-8")
        report = bom.compare(self.sch, self.pcb)
        self.assertEqual(set(report["changed"]["R1"]), {"Value", "Supplier Part"})
        self.assertEqual(self.cli(), 1)

    def test_preserve_exact_text(self):
        self.export(self.sch, [row(Comment="a\tb\nc", Value="1KΩ")])
        delta = bom.compare(self.sch, self.pcb)["changed"]["R1"]
        self.assertEqual(delta["Comment"]["schematic"], "a\tb\nc")
        self.assertIn("Value", delta)

    def test_reject_invalid_input(self):
        for bad in ([], [ROW, ROW], [row(Quantity="2", Designator="R1,R1")],
                    [row(Quantity="1", Designator="R1,R2")], [row(Designator="")],
                    [row(Quantity="2", Designator="R1,")], [row(Designator="R?")],
                    [row(Quantity="0")], [ROW[:-1]], [ROW + ["extra"]]):
            with self.subTest(bad=bad):
                self.export(self.pcb, bad)
                self.assertEqual(self.cli(), 2)

    def test_reject_header_drift(self):
        for header in ([], HEADER[:-1], HEADER + ["Revision"], HEADER[:-1] + ["Comment"]):
            self.export(self.sch, [ROW], header=header)
            self.assertEqual(self.cli(), 2)

    def test_bad_quoting_or_encoding(self):
        for data in (b"\xff\xfeA", b"\0", b"", b"\xff\xfa",
                     ("\t".join(HEADER) + '\n"bad').encode()):
            self.pcb.write_bytes(data)
            self.assertEqual(self.cli(), 2)

    def test_output_is_exclusive(self):
        target = self.sch.parent / "result.json"
        self.export(self.pcb, [row(Value="0")])
        self.assertEqual(self.cli("--output", str(target)), 1)
        self.assertEqual(json.loads(target.read_text("utf-8"))["status"], "different")
        before = self.pcb.read_bytes()
        self.assertEqual(self.cli("--output", str(self.pcb)), 2)
        self.assertEqual(self.pcb.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
