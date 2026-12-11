import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from kicad_zone_import import analyze, prepare
import workbench_mcp


ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue"


def zone(net, stamp="0"):
    return (f'(zone (net 1) (net_name "{net}") (layer In2.Cu) (tstamp {stamp})\n'
            ' (polygon (pts (xy 0 0) (xy 5 0) (xy 3 5))))')


class ZoneImport(unittest.TestCase):
    def test_real_source_reproduces_the_actual_three_byte_host_experiment(self):
        with ZipFile(CASE / "project-input.zip") as archive:
            raw = archive.read("TinyFPGA-BX.kicad_pcb")
        receipt = json.loads((CASE / "paired-native/zone-import/report.json").read_bytes())
        report, out = analyze(raw)
        self.assertEqual(report["sourceSha256"], receipt["sourceHash"])
        self.assertEqual(report["candidateSha256"], next(r["sha256"] for r in receipt["results"]
                                                         if r["label"] == "distinct-timestamps"))
        self.assertEqual([c["new"] for c in report["changes"]], ["1","2","3"])
        self.assertEqual(sum(a != b for a, b in zip(raw, out)), 3)
        self.assertEqual(len(raw), len(out))
        self.assertEqual(report["multipleOutlineZones"], [2])
        self.assertEqual([r["net"] for r in report["zones"]], ["GND","+3V3","+1V2"])
        self.assertEqual(analyze(out)[0]["status"], "no-change")

    def test_offsets_preserve_bom_crlf_comments_quoted_text_and_nested_footprint_timestamps(self):
        text = ('(kicad_pcb (version 4) ; (zone (tstamp 0))\n (gr_text "雪 (tstamp 0)") '
                '(module CAP (tstamp 1) (pad 1 (tstamp 03))) ' +
                zone(r'5V\"Aux') + zone('SYS', '0000') + ')')
        raw = b'\xef\xbb\xbf' + text.replace('\n','\r\n').encode()
        report, out = analyze(raw)
        self.assertEqual([c["new"] for c in report["changes"]], ["2","0004"])
        self.assertEqual(report["zones"][0]["net"], '5V"Aux')
        expected = raw.replace(b'(layer In2.Cu) (tstamp 0)', b'(layer In2.Cu) (tstamp 2)').replace(
            b'(layer In2.Cu) (tstamp 0000)', b'(layer In2.Cu) (tstamp 0004)')
        self.assertEqual(out, expected)

    def test_ineligible_boards_never_offer_changed_bytes(self):
        basic = "(kicad_pcb (version 4) " + zone("SYS") + zone("GND") + ")"
        cases = [basic.replace("version 4","version 20240108"), basic.replace("tstamp 0","tstamp A"),
                 basic.replace("(tstamp 0)", "(tstamp 0)(tstamp 0)",1), basic.replace("In2.Cu","F.Mask",1),
                 basic.replace('(polygon', '(keepout (tracks not_allowed)) (polygon',1),
                 basic.replace("net 1", "net 0",1)]
        for doc in cases:
            with self.subTest(doc=doc):
                raw = doc.encode()
                r, out = analyze(raw)
                self.assertEqual(r["status"], "unsupported")
                self.assertEqual(r["changes"], [])
                self.assertEqual(out, raw)
        for doc in [basic+"junk", basic[: -1], basic+basic, basic.replace('"GND"', '"GND')]:
            with self.assertRaises(ValueError):
                analyze(doc.encode())
        self.assertEqual(analyze(("(kicad_pcb (version 4)"+zone("GND")+")").encode())[0]["status"], "no-change")

    def test_publish_reuses_identical_result_and_preserves_source_and_existing_destination(self):
        raw = ("(kicad_pcb (version 4)"+zone("GND")+zone("VDD")+")").encode()
        with TemporaryDirectory() as tmp:
            src, dst = (Path(tmp)/f"{n}.kicad_pcb" for n in ["source","candidate"])
            src.write_bytes(raw)
            base = prepare(src)["sourceSha256"]
            with self.assertRaises(ValueError):
                prepare(src, src, base)
            with self.assertRaises(ValueError):
                prepare(src, dst, "wrong")
            self.assertFalse(dst.exists())
            first = prepare(src, dst, base)
            self.assertEqual(first["status"], "prepared")
            self.assertEqual(prepare(src,dst,base), first)
            dst.write_bytes(b"existing")
            with self.assertRaises(ValueError):
                prepare(src,dst,base)
            self.assertEqual(dst.read_bytes(), b"existing")
            self.assertEqual(src.read_bytes(), raw)

    def test_workbench_distinguishes_preview_from_file_creation_and_enforces_fixture_scope(self):
        with TemporaryDirectory() as tmp:
            src, dst = (Path(tmp)/f"{n}.kicad_pcb" for n in ["src","dst"])
            src.write_bytes(("(kicad_pcb (version 4)"+zone("GND")+zone("SYS")+")").encode())
            args = {"sourcePath":str(src)}
            r = workbench_mcp.call_action("preview_kicad_zone_import",args)
            self.assertEqual(r["status"],"ready")
            self.assertFalse(dst.exists())
            with self.assertRaisesRegex(ValueError,"unexpected"):
                workbench_mcp.call_action("preview_kicad_zone_import",{**args,"outputPath":str(dst)})
            write = {**args,"sourceSha256":r["sourceSha256"],"outputPath":str(dst)}
            with patch.object(workbench_mcp,"BINDING",{"session":"bounded"}), self.assertRaisesRegex(ValueError,"outside"):
                workbench_mcp.call_action("prepare_kicad_zone_copy",write)
            self.assertFalse(dst.exists())
            self.assertEqual(workbench_mcp.call_action("prepare_kicad_zone_copy",write)["candidateSha256"],r["candidateSha256"])
