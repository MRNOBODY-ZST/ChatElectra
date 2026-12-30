from collections import Counter
import gzip
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from probe_tinyfpga_electrical_route import export_masked_project
from probe_tinyfpga_native_pair import ARCHIVE, RESULT
from review_tinyfpga_electrical_route import TRIAL, review


class RealSchematicRoute(unittest.TestCase):
    def test_offline_export_matches_every_cold_masked_track_and_keeps_real_page(self):
        captured = json.loads(gzip.decompress((TRIAL / "before.json.gz").read_bytes()))["host"]
        def geometry(net, layer, width, a, b):
            # The SDK sometimes prints the next floating point digit differently
            # from the serialized native file. Compare coordinates/width at 1e-8 mil.
            ends = sorted(tuple(round(v,8) for v in xy) for xy in (a,b))
            return (net,layer,round(width,8),*ends)
        reference = Counter(geometry(l["net"],l["layer"],l["width"],l["a"],l["b"]) for l in captured["lines"])
        self.assertEqual(sum(r["net"] == "LED" for r in captured["rats"]), 1)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp).resolve() / "replay"
            reply = export_masked_project(out)
            project = Path(reply["projectPath"])
            self.assertEqual(project, out / "TinyFPGA-BX/TinyFPGA-BX.eprj3")
            index = json.loads(project.read_bytes())["profile"]
            board, = index["boards"]
            sch, = index["schematics"].values()
            pcb, = index["pcbs"].values()
            self.assertEqual(sch["board"], board)
            self.assertEqual(pcb["board"], board)
            with ZipFile(RESULT / ARCHIVE) as archive:
                for name in archive.namelist():
                    raw = (out / name).read_bytes()
                    if name.endswith(".epcb2"):
                        original_rows = archive.read(name).splitlines(keepends=True)
                        kept = raw.splitlines(keepends=True)
                        removed, = (Counter(original_rows)-Counter(kept)).elements()
                        self.assertEqual(kept,[l for l in original_rows if l != removed])
                        source = Counter()
                        is_pcb = False
                        for row in kept:
                            h, data = row.rstrip(b"\r\n").split(b"||",1)
                            kind = json.loads(h)["type"]
                            body = json.loads(data.removesuffix(b"|"))
                            if kind == "DOCHEAD": is_pcb = body["docType"] == "PCB" and body["uuid"] == pcb["uuid"]
                            if is_pcb and kind == "LINE":
                                source[geometry(body["netName"],body["layerId"],body["width"],[body["startX"],body["startY"]],
                                                [body["endX"],body["endY"]])] += 1
                        self.assertEqual(source,reference)
                        self.assertEqual(source.total(),802)
                    elif name.endswith("NOTICE.txt"):
                        self.assertTrue(raw.startswith(archive.read(name)))
                    else:
                        self.assertEqual(raw,archive.read(name))
            with self.assertRaises(FileExistsError):
                export_masked_project(out)

    def test_cold_read_independently_restores_single_led_segment(self):
        result = review(TRIAL)
        self.assertEqual(result, json.loads((TRIAL / "review.json").read_bytes()))
        self.assertTrue(result["verified"], result["checks"])
        self.assertEqual(result["anchors"], ["ie1063", "ie1067"])
        line, = result["addedCopper"]
        self.assertEqual((line["layer"], line["net"], line["width"]), (1, "LED", 3.937))
        self.assertLess(result["newCopperReadbackDifferences"]["maxAxisMil"], 0.00003)
        self.assertGreater(result["newCopperReadbackDifferences"]["absoluteWidthMil"], 0)
        counts = result["counts"]
        for phase, stage in counts.items():
            original_geometry = phase in ("original", "copy")
            with self.subTest(phase=phase):
                self.assertEqual((stage["commonUids"], stage["schematicEndpoints"], stage["physicalPads"]), (44,224,231))
                self.assertEqual(stage["pageDrawing"]["drawingRecords"], 1816)
                self.assertEqual((stage["rats"],stage["ledRats"]), (2,0) if original_geometry else (3,1))
                self.assertEqual(stage["nativeRecords"], 1721 if original_geometry else 1720)
                self.assertEqual(stage["pcbDrc"]["total"], 19 if original_geometry else 21)
                self.assertEqual(stage["pcbDrc"]["importChanges"], 1)
                self.assertEqual(stage["schDrcRecords"], {"CHECKFLOATPIN":1,"MISSFOOTPRINT":51,"SHOWDANDLING":6})
