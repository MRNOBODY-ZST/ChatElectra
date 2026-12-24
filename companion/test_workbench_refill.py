import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import workbench_mcp
import write_receipts


class RefillLedger(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        db = patch.object(write_receipts,"database_path",return_value=Path(temp.name)/"receipts.db")
        db.start()
        self.addCleanup(db.stop)
        self.route = {"sourceBoardId":"source","copyId":"copy","requestId":"route","state":"completed","saved":True,
                      "layer":2,"net":"KEY","widthMil":6,
                      "segments":[{"id":"track","start":{"x":1,"y":2},"end":{"x":3,"y":2}}],"geometryVerified":True,
                      "protectedRecordsVerified":True,"copyScope":"board-with-schematic",
                      "sourcePair":{"pcbId":"source"},"copyPair":{"pcbId":"copy"}}
        self.query = {"session":"lab","sourceBoardId":"source","boardId":"copy","routeRequestId":"route"}
        self.write = {**self.query,"baselineId":"a"*64,"frameIds":["g","v"],"requestId":"fill"}
        self.refill = {"state":"completed","saved":True,"sourceBoardId":"source","boardId":"copy","copyId":"copy",
                       "requestId":"fill","routeRequestId":"route","operation":"refill-route-copy",
                       "baselineId":"a"*64,"frameIds":["g","v"],"layer":2,"protectedRecordsVerified":True,
                       "rebuilt":[{"id":"p"+i,"parent":i,"layer":2,"fills":1} for i in ("g","v")]}

    def record(self, **overrides):
        route = {**self.route, **overrides}
        write_receipts.dispatch({"boardId":"source","requestId":"route","nets":["KEY"],"layer":2,
                                 "copyScope":"board-with-schematic"}, lambda:route)

    def test_only_persisted_saved_paired_route_can_authorize_a_copy(self):
        with patch("workbench_refill.subprocess.run") as run:
            for q in (self.query, {**self.query,"routeReceipt":self.route}):
                with self.assertRaises(ValueError):
                    workbench_mcp.call_action("preview_route_copy_refill",q)
            self.record(saved=False)
            with self.assertRaises(ValueError):
                workbench_mcp.call_action("preview_route_copy_refill",self.query)
            run.assert_not_called()

    def test_exact_copy_request_and_replay_offline(self):
        self.record()
        result = self.refill
        with patch("workbench_refill.subprocess.run",return_value=subprocess.CompletedProcess([],0,json.dumps(result),"")) as run:
            for change in ({"boardId":"source"},{"sourceBoardId":"missing"},{"routeRequestId":"other"},{"frameIds":["v","v"]}):
                with self.assertRaises(ValueError):
                    workbench_mcp.call_action("apply_route_copy_refill",{**self.write,**change})
            self.assertEqual(workbench_mcp.call_action("apply_route_copy_refill",self.write),result)
            payload=json.loads(run.call_args.kwargs["input"])
            self.assertEqual(payload["fields"]["routeReceipt"],self.route)
            self.assertEqual(workbench_mcp.call_action("apply_route_copy_refill",{**self.write,"frameIds":["v","g"]}),result)
            self.assertEqual(workbench_mcp.call_action("route_copy_receipt",{"boardId":"source","requestId":"fill"}),result)
            with self.assertRaisesRegex(ValueError,"already bound"):
                workbench_mcp.call_action("apply_route_copy_refill",{**self.write,"frameIds":["g"]})
            self.assertEqual(run.call_count,1)

    def test_incomplete_refill_does_not_confirm_save_or_dispatch_again(self):
        self.record()
        for i, delta in enumerate(({"protectedRecordsVerified":False},{"rebuilt":self.refill["rebuilt"][:1]},
                                   {"baselineId":"b"*64},{"operation":None},{"copyId":"other"})):
            args = {**self.write,"requestId":str(i)}
            raw = {**self.refill,"requestId":str(i),**delta}
            child = subprocess.CompletedProcess([],0,json.dumps(raw),"")
            with self.subTest(delta=delta), patch("workbench_refill.subprocess.run",return_value=child) as run:
                result = workbench_mcp.call_action("apply_route_copy_refill",args)
                self.assertEqual(result["state"],"outcome-unknown")
                self.assertEqual(result["hostReceipt"],raw)
                self.assertEqual(workbench_mcp.call_action("apply_route_copy_refill",args),result)
                run.assert_called_once()

    def test_unconfirmed_dispatch_is_durable_and_never_reissued(self):
        self.record()
        with patch("workbench_refill.subprocess.run",side_effect=subprocess.TimeoutExpired("node",180)) as run:
            first=workbench_mcp.call_action("apply_route_copy_refill",self.write)
            self.assertEqual(first["state"],"outcome-unknown")
            self.assertIsNone(first["saved"])
            self.assertEqual(workbench_mcp.call_action("apply_route_copy_refill",self.write),first)
            self.assertEqual(run.call_count,1)
