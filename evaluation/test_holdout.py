from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from holdout import MANIFEST, digest, inspect_eagle, inspect_kicad, run_matrix
from model_holdout import classify
from run_native import eagle_import_rules


class Holdout(unittest.TestCase):
    def test_nonpassing_native_evidence_must_match_the_recorded_run(self):
        boards=[{"id":b["id"],"maskedSha256":"abc"} for b in MANIFEST["boards"]]
        with TemporaryDirectory() as directory:
            output=Path(directory)
            evidence={"board":boards[0]["id"],"mode":"R0-native","trial":1,
                      "maskedSha256":"abc","status":"timeout","wallSeconds":120.4}
            receipt=output/"trial.json"
            receipt.write_bytes(json.dumps(evidence).encode())
            record={**evidence,"evidenceFile":receipt.name,"evidenceSha256":digest(receipt.read_bytes())}
            self.assertEqual(run_matrix([record],boards,output)[0]["timeout"],1)
            for field,value in (("trial",2),("status","failed"),("wallSeconds",1),("evidenceSha256","0"*64)):
                with self.subTest(field=field),self.assertRaises(ValueError):
                    run_matrix([{**record,field:value}],boards,output)

    def test_eagle_minimum_and_nominal_remain_separate(self):
        raw=b'''<eagle><drawing><board><designrules>
        <param name="msWidth" value="6mil"/><param name="msDrill" value="0.3mm"/>
        <param name="rvViaOuter" value="0.25"/><param name="rlMinViaOuter" value="0.1mm"/>
        <param name="rlMaxViaOuter" value="20mil"/></designrules>
        <classes><class number="0" name="default" width="0" drill="0"/></classes>
        <signals><signal name="X"><wire width="0.23" layer="1"/><wire width="0.23" layer="16"/></signal></signals>
        </board></drawing></eagle>'''
        info=eagle_import_rules(raw,"X")
        self.assertAlmostEqual(info["minWidthMm"],0.1524)
        self.assertEqual(info["classes"]["default"]["nominalCandidateMm"],0.23)
        self.assertEqual(info["classes"]["default"]["widthPolicy"],"uniform-remaining-target-copper")

    def test_model_requires_confirmed_write_before_native_readback(self):
        preview={"tool":"preview_routes","isError":False,"status":"planned"}
        write={"tool":"apply_route_copy","isError":False,"status":"completed","sourceBoardId":"source",
               "copyId":"copy","saved":True}
        answer={"copyId":"copy"}
        self.assertEqual(classify([preview,write],answer,"source"),{"status":"saved-copy","copyBoardId":"copy"})
        for changes in ({"saved":False},{"sourceBoardId":"other"},{"copyId":"source"},{"isError":True}):
            self.assertEqual(classify([preview,{**write,**changes}],answer,"source")["status"],"failed")
        self.assertEqual(classify([preview],answer,"source")["status"],"failed")

    def test_mask_exact_eagle_wire(self):
        segments = ['<wire x1="%d" y1="0" x2="%d" y2="0" width="0.1" layer="1"/>'%(a,b)
                    for a,b in [(0,1),(1,3),(3,4)]]
        template = '<eagle><drawing><board><designrules><param name="layerSetup" value="(1*16)"/></designrules><signals><signal name="T">%s</signal></signals></board></drawing></eagle>'
        raw = (template % "".join(segments)).encode()
        counts, edge, masked = inspect_eagle(raw, "T")
        self.assertEqual(counts["targetTrackRecords"], 3)
        self.assertEqual(edge["index"], 1)
        self.assertEqual(masked.encode(), raw.replace(segments[1].encode(), b"", 1))

    def test_mask_exact_kicad_edge_preserves_newlines(self):
        pieces = [f'  (segment (start {a} 0) (end {b} 0) (width 0.2) (layer F.Cu) (net 1))'
                  for a,b in [(0,1),(1,3),(3,4)]]
        for newline in ("\r\n","\n"):
            raw = newline.join(['(kicad_pcb', '  (net 0 "")','  (net 1 T)',*pieces,')']).encode()
            _, edge, masked = inspect_kicad(raw, "T")
            self.assertEqual(edge["index"], 1)
            self.assertEqual(masked.encode(), raw.replace(pieces[1].encode(), b"", 1))

    def test_missing_attempts_are_not_successes(self):
        report = [{"id":b["id"],"maskedSha256":"mock"} for b in MANIFEST["boards"]]
        summary = run_matrix([],report)
        self.assertEqual(sum(s["notRun"] for s in summary),54)
        base = {"board":report[0]["id"],"maskedSha256":"mock","mode":"R0-native","trial":1,"wallSeconds":120}
        timedout = {**base, "status":"timeout"}
        result = run_matrix([timedout], report)[0]
        self.assertEqual((result["observed"], result["passed"], result["notRun"]), (1,0,17))
        with self.assertRaises(ValueError):
            run_matrix([timedout,timedout], report)
        with self.assertRaises(ValueError):
            run_matrix([{**timedout,"maskedSha256":"another-hash"}], report)
        with self.assertRaises(ValueError):
            run_matrix([{**base,"status":"passed"}],report)
        with TemporaryDirectory() as temp:
            path = Path(temp)/"evidence.json"
            evidence = {**base, "sourceBoardId":"s","copyBoardId":"c","nativeFidelity":True,"reopenedConnected":True,
                        "noNewDrc":True,"protectedRecords":True}
            path.write_bytes(json.dumps(evidence).encode())
            passed = {**base,"status":"passed","evidenceFile":path.name,"evidenceSha256":digest(path.read_bytes()),
                      "replans":1,"candidates":2}
            self.assertEqual(run_matrix([passed], report, path.parent)[0]["threeOfThree"], 0)
            path.write_text("{}")
            with self.assertRaises(ValueError):
                run_matrix([passed], report, path.parent)
