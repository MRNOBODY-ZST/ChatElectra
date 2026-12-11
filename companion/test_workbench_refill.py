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
                      "layer":2,"net":"KEY","segments":[{"id":"track"}],"geometryVerified":True,
                      "protectedRecordsVerified":True,"copyScope":"board-with-schematic",
                      "sourcePair":{"pcbId":"source"},"copyPair":{"pcbId":"copy"}}
        self.query = {"session":"lab","sourceBoardId":"source","boardId":"copy","routeRequestId":"route"}
        self.write = {**self.query,"baselineId":"a"*64,"frameIds":["g","v"],"requestId":"fill"}

    def record(self, **overrides):
        route = {**self.route, **overrides}
        write_receipts.dispatch({"boardId":"source","requestId":"route"}, lambda:route)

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
        result = {"state":"completed","saved":True,"sourceBoardId":"source","boardId":"copy","copyId":"copy",
                  "requestId":"fill","routeRequestId":"route"}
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

    def test_unconfirmed_dispatch_is_durable_and_never_reissued(self):
        self.record()
        with patch("workbench_refill.subprocess.run",side_effect=subprocess.TimeoutExpired("node",180)) as run:
            first=workbench_mcp.call_action("apply_route_copy_refill",self.write)
            self.assertEqual(first["state"],"outcome-unknown")
            self.assertIsNone(first["saved"])
            self.assertEqual(workbench_mcp.call_action("apply_route_copy_refill",self.write),first)
            self.assertEqual(run.call_count,1)
