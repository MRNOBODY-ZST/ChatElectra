from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import workbench_mcp


class Workbench(unittest.TestCase):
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
