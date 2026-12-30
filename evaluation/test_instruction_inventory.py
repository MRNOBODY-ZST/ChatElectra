"""Synthetic checkout tests. No model, EDA, server startup or .git directory required."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import instruction_inventory as audit


class Inventory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        header = "---\nname: probe\ndescription: 只读\n---\n"
        self.files = {
            "AGENTS.md": "[入口](.agents/skills/probe/SKILL.md#%E5%85%A5%E5%8F%A3)\n",
            "nested/AGENTS.override.md": "[root](../AGENTS.md)",
            "CLAUDE.md": "@AGENTS.md",
            ".agents/skills/probe/SKILL.md": header + "# 入口\n",
            ".claude/skills/probe/SKILL.md": header + "[ref](../../../.agents/skills/probe/SKILL.md)",
            "extension/src/index.ts": "  register('test', 'hello', [], '', cb)\n",
            audit.LAUNCHER: "",
            "extension/scripts/official-mcp.mjs": "",
            "other.jsonl": '{"prompt": 1}\n',
        }
        for args in audit.SERVERS.values():
            self.files[args[0]] = ""
        for name in (".codex/config.toml", ".mcp.json"):
            self.files[name] = (audit.ROOT / name).read_text(encoding="utf8")

    def scan(self, updates=None, catalogs=False):
        files = self.files | (updates or {})
        for rel, text in files.items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode())
        with patch.object(audit.subprocess, "check_output", return_value="\0".join(files).encode() + b"\0"):
            return audit.inventory(self.root, catalogs, verbose=True)

    def test_scoped_entries_lf_and_visible_links(self):
        with patch.object(audit, "stdio_tools", side_effect=AssertionError):
            data = self.scan()
        self.assertIn("nested/AGENTS.override.md", data["entryFiles"])
        self.assertEqual((data["skills"], data["anchors"], data["extraLinks"]), (1, 1, 1))
        self.assertIn("other.jsonl", data["candidatePaths"])
        self.assertEqual(self.scan({"AGENTS.md": self.files["AGENTS.md"].replace("\n", "\r\n")})["catalogDigest"],
                         data["catalogDigest"])
        self.assertNotEqual(self.scan({"nested/AGENTS.override.md": "change"})["catalogDigest"], data["catalogDigest"])
        self.assertNotIn("tools", data)

    def test_broken_forwarding_anchors_and_untracked_paths(self):
        (self.root / "ignored.md").write_text("file on disk", encoding="utf8")
        wrapper = ".claude/skills/probe/SKILL.md"
        for changes in ({"AGENTS.md": "[x](ignored.md)"}, {"AGENTS.md": "[x](%2e%2e/other.md)"},
                        {"AGENTS.md": "[x](AGENTS.md#absent)"}, {"CLAUDE.md": "missing"},
                        {wrapper: self.files[wrapper].replace("只读", "other")},
                        {wrapper: self.files[wrapper].replace("[ref](", "").replace(")", "")},
                        {".agents/skills/Bad/SKILL.md": "hidden"},
                        {".agents/skills/probe/SKILL.md": "---\nname: probe\nname: second\n---\n# 入口"}):
            with self.subTest(file=next(iter(changes))), self.assertRaises(ValueError):
                self.scan(changes)

    def test_heading_collisions_and_fenced_examples(self):
        example = "# 中文 Body\n~~~\n# 中文 Body\n[fake](absent.md)\n~~~\n## 中文 Body ###\n"
        self.assertEqual(audit.heading_ids(example), {"中文-body", "中文-body-1"})
        data = self.scan({"AGENTS.md": example + "[x](#中文-body-1)"})
        self.assertEqual((data["skillLinks"], data["anchors"]), (2, 1))

    def test_registration_mismatch_and_duplicates(self):
        config = ".codex/config.toml"
        index = "extension/src/index.ts"
        launcher = audit.SERVERS["chatelectra_online"][0]
        self.assertIn(launcher, self.files[config])
        for changes in ({config: self.files[config].replace(launcher, "wrong-server.py", 1)},
                        {config: self.files[config].replace("[mcp_servers.lceda]", "[mcp_servers.lceda]\nenabled=false")},
                        {index: self.files[index] * 2}, {index: self.files[index] + "register(dynamic, '')"}):
            with self.subTest(file=next(iter(changes))), self.assertRaises(ValueError):
                self.scan(changes)
        with patch.object(audit, "stdio_tools", return_value=[{"name": "same"}]), self.assertRaises(ValueError):
            self.scan(catalogs=True)

    def test_matching_configs_cannot_substitute_another_launcher_or_service(self):
        configs = (".codex/config.toml", ".mcp.json")
        for before, after in ((audit.LAUNCHER, "other.mjs"), ("node", "python"),
                              (audit.SERVERS["chatelectra_online"][0], 'companion/online_mcp.py", "--board-only'),
                              ("--mcp", "open")):
            with self.subTest(before=before), self.assertRaisesRegex(ValueError, "Check launcher"):
                self.scan({f: self.files[f].replace(before,after) for f in configs})

    def test_mcp_no_empty_partial_ambiguous_or_malformed_success(self):
        hello = {"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "2025-06-18",
                 "serverInfo": {"name": "some-server"}, "capabilities": {"tools": {}}}}
        schema = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"],
                  "additionalProperties": False}
        tool = {"name": "ok", "description": "Hello", "inputSchema": schema}
        listing = {"jsonrpc": "2.0", "id": 2, "result": {"tools": [tool]}}

        def parse(*rows):
            return audit.parse_catalog("\n".join(map(json.dumps, rows)), "some_server")

        self.assertEqual(parse(hello, listing), [tool])
        for bad in ({"tools": []}, {"tools": [tool, tool]}, {"tools": [tool], "nextCursor": "more"},
                    {"tools": [{**tool, "description": " "}]},
                    {"tools": [{**tool, "inputSchema": {**schema, "required": ["typo"]}}]},
                    {"tools": [{**tool, "inputSchema": {**schema, "required": ["n", "n"]}}]}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse(hello, {**listing, "result": bad})
        for rows in ((hello,), (hello, listing, listing), ({**hello, "id": True}, listing),
                     ({**hello, "result": {**hello["result"], "serverInfo": None}}, listing),
                     (hello, {**listing, "error": {}})):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                parse(*rows)

    def test_catalog_uses_an_empty_profile_for_the_shared_agent(self):
        def launch(command, *, env, **kwargs):
            self.assertEqual(command[2:], audit.SERVERS["chatelectra_online"])
            self.assertEqual(env["HOME"], env["USERPROFILE"])
            self.assertNotEqual(env["HOME"], str(self.root))
            self.assertEqual(list(Path(env["HOME"]).iterdir()), [])
            return audit.subprocess.CompletedProcess(command, 0, b"")
        with patch.dict(audit.os.environ, HOME=str(self.root), USERPROFILE=str(self.root)), \
                patch.object(audit.subprocess, "run", side_effect=launch), \
                patch.object(audit, "parse_catalog", return_value=[]):
            audit.stdio_tools(self.root, audit.SERVERS["chatelectra_online"])

    def test_lceda_is_never_launched_during_audit(self):
        for args in (["lceda-pro", "--mcp", "stdio"], [audit.LAUNCHER, "--mcp", "stdio"],
                     ["companion/online_mcp.py", "--board-only"]):
            with self.subTest(args=args), patch.object(audit.subprocess, "run", side_effect=AssertionError), \
                    self.assertRaises(ValueError):
                audit.stdio_tools(self.root, args)
