"""Offline checks at the MCP boundary, without pairing or connecting to EDA."""
import json
import unittest
from unittest.mock import Mock

import online_mcp


class OnlineResults(unittest.TestCase):
    def setUp(self):
        self.bridge = Mock()
        request = {"boardId":"source","requestId":"r"}
        preview = {**request,"previewId":"preview"}
        path = {"net":"A","layer":1,"widthMil":6}
        points = [{"x":0,"y":1},{"x":5,"y":1}]
        seen = {**path,"segments":[{"id":"track","start":points[0],"end":points[1]}]}
        proof = {"state":"completed","saved":True,"geometryVerified":True,"protectedRecordsVerified":True,
                 "copyId":"copy"}
        routed = {**proof,"sourceBoardId":"source","requestId":"r","copyScope":"pcb-only","verified":False}
        tune = {"projectId":"project","documentId":"source","previewId":"length-1","requestId":"r"}
        self.writes = {
            "applyLengthTuneCopy": (tune, {**tune, "state":"completed", "saved":True, "geometryVerified":True,
                                            "copyId":"copy", "removedIds":["p","n"],
                                            "createdIds":[f"L{i}" for i in range(10)],
                                            "drcBefore":3, "drcAfter":2, "newViolations":0}),
            "applyPlacementCopy": (preview, {**preview,"state":"completed","verified":True,"copyBoardId":"copy",
                                             "moves":[{"id":"R1"}],"confirmedIds":["R1"]}),
            "applyEcoRouteCopy": (preview, {**proof,**preview,"removedIds":["old"]}),
            "routePathCopy": ({**request,**path,"points":points}, {**routed,**seen}),
            "routePathsCopy": ({**request,"paths":[{**path,"net":n,"points":points} for n in ("A","B")]},
                               {**routed,"paths":[seen,{**seen,"net":"B"}]}),
        }

    def call(self, method, args, data):
        self.bridge.call.return_value = data
        arguments = {"session":"s","method":method,"args":args}
        request = {"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"online_call","arguments":arguments}}
        response = online_mcp.dispatch(self.bridge,None,request,board_only=True)
        self.bridge.call.assert_called_with(**arguments)
        return response["result"]

    def test_write_methods_have_distinct_success_proofs(self):
        for method, (args, data) in self.writes.items():
            with self.subTest(method=method):
                result = self.call(method,args,data)
                self.assertFalse(result.get("isError"))
                self.assertEqual(json.loads(result["content"][0]["text"]),data)

    def test_unconfirmed_writes_return_error_and_keep_host_evidence(self):
        invalid = {
            "applyLengthTuneCopy":[{"projectId":"other"},{"documentId":"other"},{"previewId":"old"},
                                   {"copyId":"source"},{"saved":False},{"saved":None},{"geometryVerified":1},
                                   {"removedIds":[]},{"removedIds":["same","same"]},{"createdIds":["L1","L1"]},
                                   {"createdIds":[]},{"newViolations":1},{"newViolations":False},
                                   {"drcBefore":None},{"drcAfter":-1},{"drcAfter":4}],
            "applyPlacementCopy":[{"verified":False},{"copyBoardId":"source"},{"confirmedIds":[]},{"previewId":"old"}],
            "applyEcoRouteCopy":[{"saved":False},{"protectedRecordsVerified":False},{"removedIds":[]},{"boardId":"other"}],
            "routePathCopy":[{"saved":None},{"geometryVerified":False},{"net":"other"},{"segments":[]}],
            "routePathsCopy":[{"copyId":"source"},{"sourceBoardId":"other"},{"paths":[]},{"protectedRecordsVerified":1}],
        }
        for method, (args, data) in self.writes.items():
            for change in invalid[method] + [{"state":"partial"},{"state":"failed"},{"state":"outcome-unknown"},
                                             {"requestId":"other"},{"error":{"code":"STALE"}}]:
                with self.subTest(method=method,change=change):
                    raw = {**data,**change}
                    result = self.call(method,args,raw)
                    self.assertTrue(result.get("isError"))
                    self.assertEqual(json.loads(result["content"][0]["text"]),raw)
        self.assertTrue(self.call("routePathCopy",{},None).get("isError"))

    def test_length_tune_receipt_uses_the_agent_contract_and_keeps_partial_saves(self):
        method = "applyLengthTuneCopy"
        args, data = self.writes[method]
        single = {**data, "removedIds":["p"], "createdIds":data["createdIds"][:5], "drcBefore":0, "drcAfter":0}
        self.assertFalse(self.call(method,args,single).get("isError"))
        for incomplete in ({**args,"state":"failed","error":"stale preview","saved":False},
                           {**single,"state":"partial","error":"canvas changed after saving"},
                           {k:v for k,v in single.items() if k!="newViolations"}):
            with self.subTest(raw=incomplete):
                self.bridge.call.reset_mock()
                result = self.call(method,args,incomplete)
                self.bridge.call.assert_called_once()
                self.assertTrue(result["isError"])
                self.assertEqual(json.loads(result["content"][0]["text"]),incomplete)
                self.assertIn("勿自动重发",result["content"][1]["text"])
        legacy = {"boardId":"source", "previewId":args["previewId"], "requestId":args["requestId"]}
        self.assertTrue(self.call(method,legacy,single)["isError"])

    def test_engineering_findings_and_images_are_readable(self):
        for method, data in (("runDrc",{"state":"failed","violations":3}),
                             ("diagnoseConnection",{"status":"blocked"})):
            result = self.call(method,{},data)
            self.assertFalse(result.get("isError"))
            self.assertEqual(json.loads(result["content"][0]["text"]),data)
        data = {"boardId":"b","image":{"mimeType":"image/png","base64":"YWJj"}}
        content = self.call("captureBoard",{},data)["content"]
        self.assertEqual(json.loads(content[0]["text"]),{"boardId":"b"})
        self.assertEqual(content[1],{"type":"image","mimeType":"image/png","data":"YWJj"})
        self.assertIn("image",data)

    def test_caller_cannot_substitute_planner_arguments_for_online_points(self):
        args, data = self.writes["routePathCopy"]
        changed = {**args,"nets":["A"],"points":[{"x":1,"y":1},{"x":5,"y":1}]}
        self.assertTrue(self.call("routePathCopy",changed,data).get("isError"))

    def test_board_only_catalog_does_not_leak_knowledge_tools(self):
        request = {"jsonrpc":"2.0","id":1,"method":"tools/list"}
        response = online_mcp.dispatch(self.bridge,None,request,board_only=True)
        self.assertEqual(response["result"]["tools"],online_mcp.TOOLS)
        self.assertEqual(len(online_mcp.dispatch(self.bridge,None,request)["result"]["tools"]),
                         len(online_mcp.TOOLS)+len(online_mcp.kb.TOOLS))

    def test_missing_reply_closes_window_before_any_retry(self):
        for reply in (None,{"id":1}):
            bridge = online_mcp.Bridge()
            window = online_mcp.Window(Mock(),True,[{"name":"routePathCopy"}])
            bridge.windows["s"] = window
            window.replies.put(reply)
            args,_ = self.writes["routePathCopy"]
            with self.subTest(reply=reply), self.assertRaisesRegex(ValueError,"结果未知"):
                bridge.call("s","routePathCopy",args)
            self.assertNotIn("s",bridge.windows)
            with self.assertRaisesRegex(ValueError,"会话已断开"):
                bridge.call("s","routePathCopy",args)
            window.socket.send.assert_called_once()
            window.socket.close.assert_called_once()

class SessionView(unittest.TestCase):
    def setUp(self):
        self.bridge = Mock()
        self.base = {"serverVersion": "example", "sessions": [
            {"session": "a", "write": False, "methods": [{"name": "inspectBoard", "params": []}]},
            {"session": "b", "write": True, "methods": [{"name": "writeCopy", "params": [["id"]]}]}]}
        self.bridge.sessions.return_value = self.base

    def request(self, options, name="online_sessions"):
        return online_mcp.dispatch(self.bridge, None, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": name, "arguments": options}}, board_only=True)["result"]

    def test_only_reveal_requested_signatures_and_keep_scope(self):
        def read(options):
            return json.loads(self.request(options)["content"][0]["text"])
        self.assertEqual(read({}), self.base)
        summary = read({"methods": []})
        self.assertEqual([w["methods"] for w in summary["sessions"]], [[], []])
        self.assertEqual(summary["sessions"][0]["availableMethods"], ["inspectBoard"])
        result = read({"session": "a", "methods": ["inspectBoard", "writeCopy"]})
        self.assertEqual(result, {"serverVersion": "example", "sessions": [
            {**self.base["sessions"][0], "availableMethods": ["inspectBoard"], "unavailableMethods": ["writeCopy"]}]})
        self.assertEqual(read({"session": "b"})["sessions"], self.base["sessions"][1:])
        self.assertEqual(read({}), self.base)
        self.bridge.call.assert_not_called()

    def test_reject_stale_binding_and_malformed_inputs(self):
        for options in ({"session":"gone"}, {"methods":None}, {"methods":["a","a"]}, {"methods":[[]]},
                        {"methods":[" "]}, {"session":True}, {"write":True}, [], None):
            self.assertTrue(self.request(options)["isError"])
        for options in ({"session":"a","method":"x","args":None}, {"session":"a","method":{}}, {"session":""}):
            self.assertTrue(self.request(options, "online_call")["isError"])
        self.bridge.call.assert_not_called()
