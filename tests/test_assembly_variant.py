"""Synthetic inspection cases. No supplier data or native designs."""

from contextlib import redirect_stdout
from importlib.util import module_from_spec, spec_from_file_location
import io
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
SPEC = spec_from_file_location("assembly_variant", ROOT /
                               ".agents/skills/review-manufacturing-outputs/scripts/assembly_variant.py")
variant = module_from_spec(SPEC)
SPEC.loader.exec_module(variant)


class AssemblyVariantTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.snap = self.root / "board.json"
        self.intent = self.root / "plan.json"
        self.native = self.root / "pick-and-place.csv"
        self.bom = self.root / "eda-bom.csv"
        self.smt = self.root / "smt.csv"
        binding = dict(projectId="p", boardId="b", revision="r")
        self.design = [dict(designator="U1", device="Part", footprint="QFP", process="SMT"),
                       dict(designator="P2", device="Header", footprint="PIN", process="THT"),
                       dict(designator="Z3", device="Pad", footprint="Dot", process="DNP")]
        self.plan = dict(schema="chatelectra.variant/1", parts=self.design, **binding)
        self.board = dict(schema="chatelectra.assembly/1", unit="mil", copperLayerIds=[1, 2],
                          components=[dict(designator=p["designator"], x=i*100, y=0, layer=2, rotation=-90)
                                      for i, p in enumerate(self.design)], nonPlatedRoundHolesMil=[], **binding)
        self.header = "Designator,Device,Footprint,Layer,Rotation,Ref X,Ref Y,SMD,Mid X\n"
        self.only = "U1,Part,QFP,B,270,0mm,0mm,Yes,0mm\n"
        self.text = (self.header + self.only + "P2,Header,PIN,B,270,2.54mm,0mm,No,2.54mm\n"
                     "Z3,Pad,Dot,B,270,5.08mm,0mm,Yes,5.08mm\n")
        self.bill = "Designator,Quantity,Manufacturer Part,Footprint\nU1,1,Part,QFP\nP2,1,Header,PIN\n"
        self.native.write_text(self.text.replace(",", "\t"), encoding="utf-16")
        self.smt.write_text(self.header + self.only, encoding="utf-8-sig")
        self.bom.write_text(self.bill)
        with ZipFile(self.root / "gerber.zip", "w") as archive:
            for ext in ("GTL", "GBL", "GKO"):
                archive.writestr("layer." + ext, "%MOMM*%\nX100Y200D01*\nM02*\n")

    def check(self, smt=True):
        self.snap.write_text(json.dumps(self.board))
        self.intent.write_text(json.dumps(self.plan))
        return variant.audit(self.root, self.snap, self.intent, self.smt if smt else None)

    def test_explicit_intent_separates_purchased_and_mounted(self):
        original = self.native.read_bytes()
        first = self.check(False)
        self.assertFalse(first["smtSubsetChecked"])
        report = self.check()
        self.assertEqual(report["process"], {"SMT": ["U1"], "THT": ["P2"], "DNP": ["Z3"]})
        self.assertEqual(report["excludeFromSMT"], ["P2", "Z3"])
        self.assertEqual((report["boardCount"], report["bomCount"]), (3, 2))
        self.assertTrue(report["smtSubsetChecked"])
        self.assertEqual(self.native.read_bytes(), original)
        self.assertEqual(len(report["sha256"]), 6)

    def test_raw_export_must_include_even_the_unfitted_pose(self):
        for old, new in [("Z3", "Z9"), ("5.08mm", "5.09mm"), ("5.08mm", "5.08"),
                         ("Pad", "Wrong"), ("Dot", "Other"), ("270", "90"), ("B", "T"),
                         ("No", "Yes"), ("U1", "Z3"), ("2.54mm", "nanmm")]:
            with self.subTest(old=old, new=new), self.assertRaises(ValueError):
                self.native.write_text(self.text.replace(old, new))
                self.check()
        self.native.write_text(self.text.split("Z3,")[0])
        with self.assertRaises(ValueError):
            self.check()

    def test_no_inferred_dnp_or_bom_exceptions(self):
        for text in [self.bill + "Z3,1,Pad,Dot\n", self.bill.split("P2,")[0],
                     self.bill.replace("Header", "Head"), self.bill.replace("1,Part", "2,Part"),
                     self.bill.replace("PIN", "QFP"), self.bill + "U1,1,Part,QFP\n"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.bom.write_text(text)
                self.check()

    def test_variant_and_snapshot_binding(self):
        for key in ["projectId", "revision", "boardId", "schema"]:
            old = self.plan[key]
            self.plan[key] = "other"
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check()
            self.plan[key] = old
        for process in ("", "THT", "skip", "DNP"):
            self.design[0]["process"] = process
            with self.subTest(process=process), self.assertRaises(ValueError):
                self.check()
        self.design[0]["process"] = "SMT"
        self.design.append(self.design[-1])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.check()

    def test_subset_cannot_change_rows_or_keep_extra_positions(self):
        for text in [self.header, self.text, self.header + self.only * 2,
                     self.header + self.only.replace("Yes,0mm", "Yes,1mm")]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.smt.write_text(text)
                self.check()

    def test_duplicate_json_key_is_review(self):
        self.check()
        self.intent.write_text(self.intent.read_text().replace('"revision":', '"revision": "stale", "revision":'))
        with self.assertRaisesRegex(ValueError, "Duplicate JSON"):
            variant.audit(self.root, self.snap, self.intent)

    def test_cli_review_is_nonzero(self):
        self.check()
        self.native.write_text(self.header)
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            result = variant.main([str(self.root), str(self.snap), str(self.intent)])
        self.assertEqual(result, 2)
        self.assertEqual(json.loads(buffer.getvalue())["status"], "review")


if __name__ == "__main__":
    unittest.main()
