import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile
from importlib.util import find_spec
import shutil

import import_live
from paired_replay import replay, compare_hosts


class OfflineSession(unittest.TestCase):
    def test_fewer_rats_or_equal_drc_totals_cannot_hide_regressions(self):
        before = dict(ratlineNets=["LED","+3V3"], pcbDrcFingerprints=["a","b"], schDrcFingerprints=[],
                      endpointMap="original",commonUids=44,commonPins=224,pcbPhysicalPads=231,
                      logicalNetsMatch=True,physicalPadNetsMatch=True)
        result = compare_hosts(before,dict(before,ratlineNets=["RESET"],pcbDrcFingerprints=["b","c"],
                                           endpointMap="swapped"))
        self.assertTrue(result["ledRatlineCleared"])
        self.assertFalse(result["otherRatlineNetCountsStable"])
        self.assertFalse(result["bindingsStable"])
        self.assertEqual((result["pcbDrcAdded"],result["pcbDrcRemoved"]),(1,1))

    def test_never_opens_an_online_fallback(self):
        with patch.object(import_live.subprocess, "check_output", return_value="open --path"), \
                patch.object(import_live, "cli", return_value={"mode":"ONLINE"}) as call:
            with self.assertRaises(ValueError), import_live.hidden(Path("test.eprj3")):
                self.fail()
            call.assert_called_once_with("mode","query")

    def test_scoped_open_and_rejected_mode_cleanup(self):
        for mode in ("OFFLINE","ONLINE"):
            replies = [{"path":"test.eprj3","headless":True,"mode":mode,"sessionId":"fixture"},
                       {"sessionId":"fixture","status":"closed"}]
            with patch.object(import_live.subprocess, "check_output", return_value="open --mode"), \
                    patch.object(import_live, "cli", side_effect=replies) as call:
                if mode == "OFFLINE":
                    with import_live.hidden(Path("test.eprj3")) as session:
                        self.assertEqual(session, "fixture")
                else:
                    with self.assertRaises(ValueError), import_live.hidden(Path("test.eprj3")):
                        self.fail()
                self.assertEqual(call.call_args_list[0].args,
                                 ("open","--headless","true","--mode","offline","--path","test.eprj3"))
                call.assert_called_with("session","close","--session","fixture","--destroy","true")


@unittest.skipUnless(shutil.which("node") and find_spec("shapely"), "requires Node and Shapely")
class PairedReplay(unittest.TestCase):
    def test_offline_replay_keeps_native_pair_and_never_claims_host_verification(self):
        with TemporaryDirectory() as temp, patch("paired_replay.hidden",side_effect=AssertionError):
            path = Path(temp)/"result.zip"
            report = replay(path)
            self.assertTrue(report["matchesOriginalPcb"])
            self.assertIsNone(report["freshHostDrc"])
            self.assertGreater(report["route"]["gapMil"],report["route"]["clearanceMil"])
            self.assertEqual(report["route"]["nearest"],"ie972")
            with ZipFile(path) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(json.loads(z.read("replay.json")),report)
                for name in z.namelist():
                    if not name.startswith("before/") or name.endswith("NOTICE.txt"):
                        continue
                    a,b = z.read(name), z.read("after/"+name[7:])
                    if name.endswith(".epcb2"):
                        self.assertEqual(len(a.splitlines())+1,len(b.splitlines()))
                    else:
                        self.assertEqual(a,b)
            with self.assertRaises(FileExistsError):
                replay(path)
