from pathlib import Path
import io
import json
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import workbench_mcp


class Workbench(unittest.TestCase):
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
        reply='{"state":"completed","requestId":"r","sourceBoardId":"pcb","copyId":"copy"}'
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
            workbench_mcp.call_action("apply_route_copy",apply)
            self.assertNotIn("--copy-scope",run.call_args.args[0])
            workbench_mcp.call_action("apply_route_copy",{**apply,"copyScope":"pcb-only"})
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
        for nets, script in [(["A"], "plan-selected-net.mjs"), (["A", "B"], "multi-net.mjs")]:
            request = {"session":"fixture","boardId":"fixture","nets":nets,"layer":1,
                       "bounds":{"left":-50,"bottom":-40,"right":0,"top":10}}
            def parse(command, **_):
                self.assertEqual(Path(command[1]).name, script)
                js = """const {values}=require('node:util').parseArgs({
                    args:process.argv.slice(1), options:Object.fromEntries(
                        ['session','board','net','layer','bounds'].map(key=>[key,{type:'string',multiple:key==='net'}]))});
                    console.log(JSON.stringify(values));"""
                return original_run(["node","-e",js,"--",*command[2:]],capture_output=True,text=True,check=True)
            with self.subTest(nets=nets), patch.object(workbench_mcp.subprocess,"run",side_effect=parse):
                result = workbench_mcp.call_action("preview_routes",request)
            self.assertEqual(result["bounds"], "-50,-40,0,10")
            self.assertEqual(result["net"], nets)
