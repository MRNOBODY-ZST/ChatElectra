from pathlib import Path
import io
import json
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import workbench_mcp


class Workbench(unittest.TestCase):
    def rpc(self,name,args):
        request = {"id":1,"method":"tools/call","params":{"name":name,"arguments":args}}
        with patch("sys.stdin",io.StringIO(json.dumps(request)+"\n")), patch("sys.stdout",new_callable=io.StringIO) as out:
            workbench_mcp.serve()
        return json.loads(out.getvalue())["result"]

    def test_failed_writes_keep_evidence_while_read_only_findings_remain_readable(self):
        partial = {"state":"partial","copyId":"copy","saved":False,"error":{"code":"BAD_GEOMETRY"}}
        missing = {"status":"unknown","saved":None,"saveDisposition":"not-dispatched","reason":"No baseline"}
        native = {"state":"completed","saved":True,"operation":"save-reviewed-native-route","sourceBoardId":"source",
                  "requestId":"save","copyId":"copy","jobId":"job","reviewId":"c"*64,
                  "status":"in-scope","saveDisposition":"saved-and-read-back"}
        for name,data,error in (
            ("apply_route_copy",partial,True),
            ("apply_route_copy_refill",{"state":"failed","saved":False},True),
            ("save_reviewed_native_route_copy",missing,True),
            ("apply_route_copy",{"state":"completed","saved":True},True),
            ("apply_route_copy",{"state":"outcome-unknown","saved":None},True),
            ("create_project_board",{"status":"error","reason":"no board"},True),
            ("capture_native_route_baseline",{"status":"unknown","reason":"offline"},True),
            ("apply_route_copy",native,True),
            ("apply_route_copy_refill",native,True),
            ("save_reviewed_native_route_copy",native,False),
            ("route_copy_receipt",partial,False),
            ("route_copy_receipt",{"state":"outcome-unknown","saved":None},False),
            ("review_native_route_copy",{"status":"out-of-scope"},False),
            ("preview_routes",{"status":"partial"},False),
            ("preview_routes",{"status":"blocked"},False),
            ("inspect_locked_enclosure",{"status":"unknown"},False),
        ):
            with self.subTest(name=name,data=data), patch.object(workbench_mcp,"call_action",return_value=data):
                result = self.rpc(name,{})
                self.assertEqual(bool(result.get("isError")),error)
                self.assertEqual(json.loads(result["content"][0]["text"]),data)

    def test_invalid_params_do_not_stop_the_stdio_server(self):
        requests = [{"id":1,"method":"initialize","params":None},
                    {"id":2,"method":"tools/call","params":["bad"]},
                    {"id":3,"method":"ping"}]
        body = "".join(json.dumps(r)+"\n" for r in requests)
        with patch("sys.stdin",io.StringIO(body)), patch("sys.stdout",new_callable=io.StringIO) as out:
            workbench_mcp.serve()
        replies = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([r["error"]["code"] for r in replies[:2]],[-32602,-32602])
        self.assertEqual(replies[2]["result"],{})

    def test_nonzero_exit_with_stdout_is_not_a_successful_write(self):
        args = {"session":"s","boardId":"b","nets":["A"],"layer":1,"requestId":"r","baselineId":"a"*64,
                "bounds":{"left":0,"bottom":0,"right":10,"top":20}}
        raw = {"sourceBoardId":"b","requestId":"r","copyId":"copy","copyScope":"pcb-only","state":"completed",
               "saved":True,"protectedRecordsVerified":True,"geometryVerified":True,"net":"A","layer":1,
               "widthMil":4,"segments":[{"id":"x","start":{"x":1,"y":1},"end":{"x":2,"y":1}}]}
        with TemporaryDirectory() as folder, patch.object(workbench_mcp.write_receipts,"database_path",return_value=Path(folder)/"r.db"), \
                patch.object(workbench_mcp.subprocess,"run") as run:
            for code,state,error in ((0,"completed",False),(1,"completed",True),(2,"partial",True),(2,"failed",True)):
                with self.subTest(code=code,state=state):
                    key = str(code)+state
                    raw.update(requestId=key,state=state)
                    run.return_value = subprocess.CompletedProcess([],code,json.dumps(raw),"child error" if code else "")
                    result = self.rpc("apply_route_copy",{**args,"requestId":key})
                    self.assertEqual(bool(result.get("isError")),error)
                    data = json.loads(result["content"][0]["text"])
                    if code == 1:
                        self.assertEqual(data["state"],"outcome-unknown")
                        self.assertEqual(data["hostReceipt"],raw)
                    else:
                        self.assertEqual(data,raw)
                    self.assertEqual(self.rpc("apply_route_copy",{**args,"requestId":key}),result)
            self.assertEqual(run.call_count,4)

    def test_bad_child_output_and_nonzero_read_exit_are_errors(self):
        for code,stdout in ((0,"[]"),(1,'{"status":"unknown","reason":"offline"}')):
            child = subprocess.CompletedProcess([],code,stdout,"")
            with self.subTest(code=code), patch.object(workbench_mcp.subprocess,"run",return_value=child):
                result = self.rpc("inspect_active_board",{"session":"s"})
                self.assertTrue(result.get("isError"))

    def test_planner_catalog_exposes_units_scope_and_offline_recovery(self):
        tools = {t["name"]:t for t in workbench_mcp.TOOLS}
        for name in ("preview_routes","apply_route_copy"):
            fields = tools[name]["inputSchema"]["properties"]
            self.assertIn("mil", fields["bounds"]["description"])
            self.assertIn("mil", fields["gridMil"]["description"])
            self.assertIn("信号层", fields["layer"]["description"])
            self.assertIn("差分", fields["nets"]["description"])
        for name in ("apply_route_copy","apply_route_copy_refill","save_reviewed_native_route_copy"):
            self.assertFalse(tools[name]["annotations"]["readOnlyHint"])
            self.assertIn("route_copy_receipt",tools[name]["description"])
            self.assertIn("requestId",tools[name]["description"])

    def test_project_creation_tools_forward_only_structured_arguments(self):
        actions = {
            "create_local_project":{"session":"s","folderPath":"D:/Projects","name":"新板","requestId":"r"},
            "open_local_project":{"projectPath":"D:/Projects/新板/新板.eprj3"},
            "create_project_board":{"session":"s","projectId":"p","requestId":"r"},
        }
        for name, args in actions.items():
            with self.subTest(name=name), patch.object(workbench_mcp.subprocess,"run",
                    return_value=subprocess.CompletedProcess([],0,'{"ok":true}','')) as run:
                self.assertEqual(workbench_mcp.call_action(name,args),{"ok":True})
                self.assertEqual(run.call_args.args[0][-1],name)
                self.assertEqual(json.loads(run.call_args.kwargs["input"]),args)
                with patch.object(workbench_mcp,"BINDING",{"session":"s","boards":{"pcb"}}), self.assertRaisesRegex(ValueError,"outside"):
                    workbench_mcp.call_action(name,args)
    def test_board_view_tool_sends_binary_content_separately_from_json(self):
        action = "capture_board_view"
        request = {"id":7, "method":"tools/call", "params":{"name":action,"arguments":{"boardId":"a","session":"s"}}}
        image = {"type":"image","mimeType":"image/png","data":"YWJj"}
        result = {"boardId":"a","byteLength":3,"image":image,"sha256":"a"*64}
        with patch.object(workbench_mcp, "call_action", return_value=result), \
                patch("sys.stdin", io.StringIO(json.dumps(request)+"\n")), patch("sys.stdout", new_callable=io.StringIO) as output:
            workbench_mcp.serve()
        text, returned = json.loads(output.getvalue())["result"]["content"]
        self.assertEqual(returned, image)
        self.assertIn("image",result)
        self.assertEqual(json.loads(text["text"]), {"boardId":"a","byteLength":3,"sha256":"a"*64})

    def test_object_view_rejects_invalid_scaling_and_unbound_boards_before_launch(self):
        action = "show_board_object"
        args = {"session":"s","boardId":"a","id":"line","scaleRatio":32}
        with patch.object(workbench_mcp,"BINDING",{"session":"s","boards":{"a"}}), \
                patch.object(workbench_mcp.subprocess,"run") as run:
            for name in (action,"locate_board_object"):
                for scale in (0,-1,float("nan"),float("inf"),True,"32",None):
                    with self.assertRaisesRegex(ValueError,"scaleRatio"):
                        workbench_mcp.call_action(name,{**args,"scaleRatio":scale})
                with self.assertRaisesRegex(ValueError,"outside"):
                    workbench_mcp.call_action(name,{**args,"boardId":"b"})
            with self.assertRaisesRegex(ValueError,"outside"):
                workbench_mcp.call_action("open_project_board",{"session":"s","projectId":"p","boardId":"b"})
            with self.assertRaisesRegex(ValueError,"outside"):
                workbench_mcp.call_action("list_project_boards",{"session":"s"})
            run.assert_not_called()

    def test_locate_object_is_a_text_only_action_with_optional_scale(self):
        name="locate_board_object"
        args={"session":"s","boardId":"a","id":"trace"}
        spec=next(t for t in workbench_mcp.TOOLS if t["name"]==name)
        self.assertEqual(set(spec["inputSchema"]["required"]),set(args))
        self.assertFalse(spec["annotations"]["readOnlyHint"])
        self.assertFalse(spec["annotations"]["destructiveHint"])
        result={"boardId":"a","id":"trace","located":True}
        for fields in (args,{**args,"scaleRatio":32}):
            request={"id":1,"method":"tools/call","params":{"name":name,"arguments":fields}}
            with patch.object(workbench_mcp.subprocess,"run",return_value=subprocess.CompletedProcess([],0,json.dumps(result),"")) as run, \
                    patch("sys.stdin",io.StringIO(json.dumps(request)+"\n")), patch("sys.stdout",new_callable=io.StringIO) as out:
                workbench_mcp.serve()
            self.assertEqual(run.call_args.args[0][-1],name)
            self.assertEqual(json.loads(run.call_args.kwargs["input"]),fields)
            self.assertEqual(json.loads(out.getvalue())["result"]["content"],[{"type":"text","text":json.dumps(result)}])

    def test_visible_session_discovery_is_unbound_and_has_no_write_receipt(self):
        name="list_visible_eda_sessions"
        spec=next(t for t in workbench_mcp.TOOLS if t["name"]==name)
        self.assertEqual(spec["inputSchema"]["properties"], {})
        self.assertTrue(spec["annotations"]["readOnlyHint"])
        with patch.object(workbench_mcp.subprocess,"run") as run:
            with self.assertRaises(ValueError):
                workbench_mcp.call_action(name, {"session":"other"})
            with patch.object(workbench_mcp, "BINDING", {"session":"fixture"}), self.assertRaises(ValueError):
                workbench_mcp.call_action(name, {})
            run.assert_not_called()
            run.return_value=subprocess.CompletedProcess([],0,'{"sessions":[]}','')
            self.assertEqual(workbench_mcp.call_action(name, {}), {"sessions":[]})
            self.assertEqual(Path(run.call_args.args[0][1]).name, "list-visible-eda-sessions.mjs")

    def test_first_board_read_remains_in_the_bound_fixture(self):
        binding={"session":"lab","boardId":"source","boards":{"source","copy"}}
        with patch.object(workbench_mcp,"BINDING",binding), patch.object(workbench_mcp.subprocess,"run") as run:
            for fields in ({"session":"other"},{"session":"lab","boardId":"other"}):
                with self.assertRaisesRegex(ValueError,"outside the test session"):
                    workbench_mcp.call_action("inspect_active_board",fields)
            run.assert_not_called()
            run.return_value=subprocess.CompletedProcess([],0,'{"boardId":"source"}','')
            workbench_mcp.call_action("inspect_active_board",{"session":"lab"})
            self.assertEqual(workbench_mcp.json.loads(run.call_args.kwargs["input"]),{"session":"lab","boardId":"source"})
            workbench_mcp.call_action("inspect_active_board",{"session":"lab","boardId":"copy"})
            self.assertEqual(workbench_mcp.json.loads(run.call_args.kwargs["input"])["boardId"],"copy")

    def test_copy_scope_reaches_cli_and_is_bound_to_the_receipt(self):
        request={"session":"s","boardId":"pcb","nets":["A"],"layer":1,
                 "bounds":{"left":0,"bottom":0,"right":100,"top":100}}
        apply={**request,"baselineId":"a"*64,"requestId":"r"}
        paired={"copyScope":"board-with-schematic"}
        reply=json.dumps({"state":"completed","requestId":"r","sourceBoardId":"pcb","copyId":"copy",
                          "copyScope":"pcb-only","net":"A","layer":1,"widthMil":6,"saved":True,
                          "geometryVerified":True,"protectedRecordsVerified":True,
                          "segments":[{"id":"x","start":{"x":1,"y":1},"end":{"x":2,"y":1}}]})
        with TemporaryDirectory() as folder, patch.object(workbench_mcp.write_receipts,"database_path",return_value=Path(folder)/"r.db"), \
                patch.object(workbench_mcp.subprocess,"run",return_value=subprocess.CompletedProcess([],0,reply,'')) as run:
            for difference in ({"copyScope":"invalid"},{**paired,"nets":["A","B"]}):
                with self.assertRaises(ValueError):
                    workbench_mcp.call_action("preview_routes",{**request,**difference})
            with patch.object(workbench_mcp,"BINDING",{**request,"boards":{"pcb"}}), self.assertRaises(ValueError):
                workbench_mcp.call_action("apply_route_copy",{**apply,**paired})
            run.assert_not_called()
            workbench_mcp.call_action("preview_routes",{**request,**paired})
            self.assertEqual(run.call_args.args[0][-2:],["--copy-scope","board-with-schematic"])
            self.assertEqual(workbench_mcp.call_action("apply_route_copy",apply),json.loads(reply))
            self.assertNotIn("--copy-scope",run.call_args.args[0])
            self.assertEqual(workbench_mcp.call_action("apply_route_copy",{**apply,"copyScope":"pcb-only"}),json.loads(reply))
            with self.assertRaisesRegex(ValueError,"already bound"):
                workbench_mcp.call_action("apply_route_copy",{**apply,**paired})
            self.assertEqual(run.call_count,2)

    def test_enclosure_reads_only_the_requested_board_and_two_distinct_nets(self):
        args = {"session":"test", "boardId":"pcb", "targetNet":"TX", "guardNet":"SHIELD"}
        with patch.object(workbench_mcp, "BINDING", {"session":"test", "boards":{"pcb"}}), \
                patch.object(workbench_mcp.subprocess, "run") as run:
            for override in ({"boardId":"another"}, {"guardNet":"TX"}, {"targetNet":""}, {"layers":[1]}):
                with self.subTest(override=override), self.assertRaises(ValueError):
                    workbench_mcp.call_action("inspect_locked_enclosure", {**args, **override})
            run.assert_not_called()
            run.return_value = subprocess.CompletedProcess([], 0, '{"status":"unknown","reason":"open"}', '')
            result = workbench_mcp.call_action("inspect_locked_enclosure", args)
            self.assertEqual(result["status"], "unknown")
            self.assertEqual(Path(run.call_args.args[0][1]).name, "inspect-locked-enclosure.mjs")
            self.assertEqual(workbench_mcp.json.loads(run.call_args.kwargs["input"]), args)

    def test_placement_read_requires_distinct_designators_on_bound_board(self):
        args = {"session":"test", "boardId":"source", "refs":["J1", "R2"]}
        binding = {"session":"test", "boards":{"source"}}
        with patch.object(workbench_mcp, "BINDING", binding):
            for override in ({"refs":[]}, {"refs":["J1","J1"]}, {"refs":[{}]}, {"boardId":"other"}):
                with self.subTest(override=override), self.assertRaises(ValueError):
                    workbench_mcp.call_action("inspect_placement_group", {**args, **override})
            with patch.object(workbench_mcp.subprocess, "run") as run:
                run.return_value = subprocess.CompletedProcess([], 0, '{"boardId":"source","components":[]}', '')
                result = workbench_mcp.call_action("inspect_placement_group", args)
            self.assertEqual(result["boardId"], "source")
            self.assertEqual(Path(run.call_args.args[0][1]).name, "inspect-placement-group.mjs")

    def test_negative_window_reaches_node_arg_parser_for_both_planners(self):
        # Exercise Node's actual parser without connecting to a user PCB.
        original_run = subprocess.run
        for nets, script in [(["-5V"], "plan-selected-net.mjs"), (["A", "-VEE"], "multi-net.mjs")]:
            request = {"session":"-session","boardId":"-board","nets":nets,"layer":1,
                       "bounds":{"left":-50,"bottom":-40,"right":0,"top":10}}
            def parse(command, **_):
                self.assertEqual(Path(command[1]).name, script)
                js = """const {values}=require('node:util').parseArgs({
                    args:process.argv.slice(1), options:{apply:{type:'boolean'},...Object.fromEntries(
                        ['session','board','net','layer','bounds','baseline','request-id'].map(key=>[key,{type:'string',multiple:key==='net'}]))}});
                    console.log(JSON.stringify(values));"""
                return original_run(["node","-e",js,"--",*command[2:]],capture_output=True,text=True,check=True)
            with self.subTest(nets=nets), patch.object(workbench_mcp.subprocess,"run",side_effect=parse), \
                    patch.object(workbench_mcp.write_receipts,"dispatch",side_effect=lambda args,execute:execute()):
                result = workbench_mcp.call_action("preview_routes",request)
                self.assertEqual(result["bounds"], "-50,-40,0,10")
                self.assertEqual(result["net"], nets)
                self.assertEqual(result["session"], "-session")
                self.assertEqual(result["board"], "-board")
                applied = workbench_mcp.call_action("apply_route_copy",{**request,"baselineId":"a"*64,"requestId":"-apply"})
                self.assertEqual(applied["request-id"],"-apply")


class EditorControls(unittest.TestCase):
    project={"session":"s","projectId":"p"}
    doc={**project,"documentId":"d"}
    pcb={"session":"s","boardId":"b"}
    settings={"corner":"arc90","singleSide":False,"gapMil":6,"minAmplitudeMil":8,"additionalLengthMil":0}

    def test_catalog_binds_session_and_forwards_only_structured_editor_parameters(self):
        examples={
            "list_editor_pages":{"session":"s"},
            "switch_editor_page":{**self.project,"direction":"previous"},
            "open_pcb_preview":{**self.project,"boardId":"b","mode":"3d"},
            "inspect_schematic_filters":self.doc,
            "set_schematic_filters":{**self.doc,"filters":[{"key":"wire","selectable":False}]},
            "inspect_pcb_filters":self.pcb,
            "set_pcb_filters":{**self.pcb,"filters":[{"key":"TRACK","selectable":True,"visible":False}]},
            "set_pour_visibility":{**self.pcb,"visible":False},
            "inspect_pcb_layers":self.pcb,
            "set_pcb_layers":{**self.pcb,"layers":[{"id":3,"visible":False}],"activeLayerId":2},
            "pcb_tuning":{**self.pcb,"action":"differential","settings":self.settings},
            "list_editor_commands":{**self.doc,"query":"铺铜","offset":0,"limit":100},
            "run_editor_command":{**self.doc,"command":"edit","confirm":"edit"},
        }
        tools={tool["name"]:tool for tool in workbench_mcp.TOOLS}
        self.assertEqual(set(examples),workbench_mcp.EDITOR_ACTIONS)
        for name,args in examples.items():
            with self.subTest(name=name), patch.object(workbench_mcp.subprocess,"run",
                    return_value=subprocess.CompletedProcess([],0,'{"ok":true}','')) as run:
                self.assertIn("session",tools[name]["inputSchema"]["required"])
                self.assertFalse(tools[name]["inputSchema"]["additionalProperties"])
                self.assertEqual(tools[name]["annotations"]["readOnlyHint"],name.startswith(("inspect_","list_")))
                self.assertEqual(workbench_mcp.call_action(name,args),{"ok":True})
                self.assertEqual(Path(run.call_args.args[0][1]).name,"board-view.mjs")
                self.assertEqual(run.call_args.args[0][-1],name)
                self.assertEqual(json.loads(run.call_args.kwargs["input"]),args)
                with patch.object(workbench_mcp,"BINDING",{"session":"s","boards":{"b"}}), self.assertRaisesRegex(ValueError,"outside"):
                    workbench_mcp.call_action(name,args)
                for invalid in ({k:v for k,v in args.items() if k!="session"},{**args,"session":" "},{**args,"code":"return 1"}):
                    with self.assertRaises(ValueError):
                        workbench_mcp.call_action(name,invalid)
                run.assert_called_once()

    def test_bad_controls_are_rejected_before_launch(self):
        actions={
            "switch_editor_page":(self.project,[{},{"direction":"up"},{"documentId":"p","tabId":"t"}]),
            "open_pcb_preview":({**self.project,"boardId":"b"},[{"mode":"pdf"}]),
            "set_schematic_filters":(self.doc,[{"filters":[{"key":"wire","visible":True}]}]),
            "set_pcb_filters":(self.pcb,[{"filters":value} for value in (
                [],[{}],[{"key":"VIA"}],[{"key":"PAD","visible":False}]*2,
                [{"key":"VIA","visible":True,"extra":False}],[{"key":"VIA","selectable":1}])]),
            "set_pour_visibility":(self.pcb,[{"visible":1},{"visible":"false"}]),
            "set_pcb_layers":(self.pcb,[{},{"activeLayerId":0},{"activeLayerId":True},{"layers":[]},
                {"layers":[{"id":3,"visible":False}]*2},{"layers":[{"id":2,"visible":1}]},
                {"layers":[{"id":1,"visible":True,"locked":False}]}]),
            "pcb_tuning":(self.pcb,[
                {"action":"draw"},{"action":"inspect","nets":["n","n"]},{"action":"cancel","nets":[]},
                {"action":"routeDifferential","settings":self.settings},
                *({"action":"single","settings":{**self.settings,**bad}} for bad in (
                    {"extra":0},{"targetLengthMil":3},{"singleSide":0},{"corner":"bad"},{"gapMil":0},
                    {"minAmplitudeMil":float("inf")},{"additionalLengthMil":float("nan")}))]),
            "list_editor_commands":(self.doc,[{"offset":-1},{"limit":True},{"limit":101},{"query":" "},{"query":"q"*129}]),
            "run_editor_command":({**self.doc,"command":"edit"},[{"args":{}},{"confirm":"other"},{"command":{}},{"command":" "}]),
        }
        with patch.object(workbench_mcp.subprocess,"run") as run:
            for name,(args,invalid) in actions.items():
                for fields in invalid:
                    with self.subTest(name=name,fields=fields), self.assertRaises(ValueError):
                        workbench_mcp.call_action(name,{**args,**fields})
            run.assert_not_called()
