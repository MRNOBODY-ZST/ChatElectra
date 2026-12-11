import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import workbench_mcp
import workbench_native_scope
import write_receipts


class NativeScopeActions(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        for p in (patch.object(workbench_native_scope,"root",return_value=root/"baselines"),
                  patch.object(write_receipts,"database_path",return_value=root/"writes.db")):
            p.start()
            self.addCleanup(p.stop)
        self.capture={"session":"test","boardId":"src","routeRequestId":"route","nets":["B","A"],"layers":[1,2]}

    def baseline(self):
        source={"status":"captured","sourceBoardId":"src","projectId":"p","sourceTab":"s-tab","sourceRecords":15,
                "sourceDigest":"d"*64,"existingPcbIds":["src"],"physical":[]}
        with patch.object(workbench_native_scope,"invoke",return_value=source):
            return workbench_mcp.call_action("capture_native_route_baseline",self.capture)["baselineId"]

    def test_unknown_baseline_wrong_session_and_tampered_file_never_reach_host(self):
        review={"session":"test","boardId":"copy","jobId":"j","baselineId":"c"*64}
        with patch.object(workbench_native_scope,"invoke") as child:
            self.assertEqual(workbench_mcp.call_action("review_native_route_copy",review)["status"],"unknown")
            review["baselineId"]=self.baseline()
            with self.assertRaises(ValueError):
                workbench_mcp.call_action("review_native_route_copy",{**review,"session":"another"})
            path=workbench_native_scope.root()/(review["baselineId"]+".json")
            data=json.loads(path.read_bytes())
            data["nets"].append("GND")
            path.write_text(json.dumps(data),encoding="utf8")
            with self.assertRaisesRegex(ValueError,"digest"):
                workbench_mcp.call_action("review_native_route_copy",review)
            child.assert_not_called()

    def test_fresh_save_receipt_is_offline_replayable_and_conflict_checked(self):
        args={"session":"test","boardId":"copy","jobId":"job","baselineId":self.baseline(),"reviewId":"b"*64,"requestId":"save"}
        result={"status":"in-scope","saved":True,"copyId":"copy","sourceBoardId":"src","jobId":"job","reviewId":args["reviewId"],
                "saveDisposition":"saved-and-read-back"}
        with patch.object(workbench_native_scope,"invoke",return_value=result) as host:
            first=workbench_mcp.call_action("save_reviewed_native_route_copy",args)
            self.assertEqual(first["state"],"completed")
            self.assertEqual(first,workbench_mcp.call_action("save_reviewed_native_route_copy",args))
            self.assertEqual(first,workbench_mcp.call_action("route_copy_receipt",{"boardId":"src","requestId":"save"}))
            with self.assertRaisesRegex(ValueError,"already bound"):
                workbench_mcp.call_action("save_reviewed_native_route_copy",{**args,"reviewId":"a"*64})
            host.assert_called_once()

    def test_lost_reply_preserves_outcome_unknown_without_redispatch(self):
        args={"session":"test","boardId":"copy","jobId":"job","baselineId":self.baseline(),"reviewId":"b"*64,"requestId":"save"}
        with patch.object(workbench_native_scope,"invoke",side_effect=OSError("transport lost")) as host:
            first=workbench_mcp.call_action("save_reviewed_native_route_copy",args)
            self.assertEqual(first["state"],"outcome-unknown")
            self.assertIsNone(first["saved"])
            self.assertEqual(first,workbench_mcp.call_action("save_reviewed_native_route_copy",args))
            host.assert_called_once()
