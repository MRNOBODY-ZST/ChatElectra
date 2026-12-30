import json
import hashlib
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import tomllib
import unittest
from contextlib import closing
from unittest.mock import patch

import project


class ProjectIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name).resolve() / "板 project"
        self.directory.mkdir()
        # Keep transaction recovery and MCP data in this test's private temp root.
        cache = Path(self.tmp.name).resolve() / "cache"
        cache.mkdir()
        clock = patch("project.tempfile.gettempdir", return_value=str(cache))
        clock.start()
        self.addCleanup(clock.stop)

    def change(self, remove=False):
        with project.transaction(self.directory) as db:
            changes, dirs = project.plan(self.directory, remove, sys.executable)
            if changes:
                project.apply(self.directory, changes, dirs, db)
        return changes

    def test_preview_idempotent_install_and_preservation(self):
        codex = self.directory / project.CODEX
        codex.parent.mkdir()
        original_toml = b'\xef\xbb\xbf# mine\r\n[mcp_servers.team]\r\ncommand="my-tool"'
        codex.write_bytes(original_toml)
        claude = self.directory / project.CLAUDE
        original_json = b'\xef\xbb\xbf{ "mcpServers" : {\r\n  "team" : {"command":"my-tool"} \r\n } , "local":2\r\n}  '
        claude.write_bytes(original_json)
        before, _ = project.plan(self.directory, False, sys.executable)
        self.assertEqual(claude.read_bytes(), original_json)
        self.assertEqual(self.change(), before)
        self.assertEqual(self.change(), {})
        installed = tomllib.loads(codex.read_text(encoding="utf-8-sig"))["mcp_servers"]
        self.assertEqual(installed["lceda"]["command"], str(Path(sys.executable).resolve()))
        self.assertEqual(installed["chatelectra_workbench"]["env"]["CHATELECTRA_LCEDA_CLI"], installed["lceda"]["command"])
        for directory in [".agents", ".claude"]:
            wrapper = self.directory / directory / "skills/lookup-pcb-knowledge/SKILL.md"
            self.assertIn(str(project.ROOT / ".agents/skills/lookup-pcb-knowledge/SKILL.md"), wrapper.read_text(encoding="utf8"))
        codex.write_bytes(codex.read_bytes() + b'\n[mcp_servers.later]\ncommand="new"')
        claude.write_bytes(claude.read_bytes().replace(b'"local":2', b'"local":3'))
        self.change(True)
        self.assertEqual(codex.read_bytes(), original_toml + b'\n[mcp_servers.later]\ncommand="new"')
        self.assertEqual(claude.read_bytes(), original_json.replace(b'"local":2', b'"local":3'))
        self.assertEqual(self.change(True), {})
        self.assertEqual(sorted(v.name for v in self.directory.iterdir()), [".codex", ".mcp.json"])

    def test_collision_and_edited_skill_preflight(self):
        conf = self.directory / project.CLAUDE
        conf.write_text('{"mcpServers":{"lceda":{"command":"my-lceda"}}}', encoding="utf8")
        with self.assertRaisesRegex(ValueError, "同名服务"):
            self.change()
        self.assertEqual(list(self.directory.iterdir()), [conf])
        conf.unlink()
        self.change()
        wrapper = self.directory / ".claude/skills/lookup-pcb-knowledge/SKILL.md"
        wrapper.write_text("my changes", encoding="utf8")
        before = conf.read_bytes()
        with self.assertRaisesRegex(ValueError, "Skill 入口已被修改"):
            self.change(True)
        self.assertEqual(conf.read_bytes(), before)
        self.assertEqual(wrapper.read_text(), "my changes")

    def test_removed_configuration_is_recreated_then_removed_cleanly(self):
        self.change()
        (self.directory / project.CLAUDE).unlink()
        self.assertIn(project.CLAUDE, self.change())
        (self.directory / project.CODEX).unlink()
        self.change(True)
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_interrupted_first_install_is_recovered_on_next_command(self):
        with project.transaction(self.directory) as db:
            changes, dirs = project.plan(self.directory, False, sys.executable)
            # Simulate termination after the first file is replaced with a committed undo journal.
            before, after = changes[project.CODEX]
            with db:
                db.execute("INSERT INTO undo (path, original, after_sha) VALUES (?, ?, ?)",
                           (project.CODEX, before, project.digest(after)))
                db.execute("INSERT INTO new_dirs VALUES (?)", (".codex",))
            project.replace(self.directory / project.CODEX, after)
        self.change()
        self.change(True)
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_remove_after_editor_converts_toml_to_crlf(self):
        codex = self.directory / project.CODEX
        codex.parent.mkdir()
        original = b'# ours\n[mcp_servers.team]\ncommand = "my-tool"\n'
        codex.write_bytes(original)
        self.change()
        added = b'# added in editor\r\n[mcp_servers.later]\r\ncommand = "new"\r\n'
        codex.write_bytes(codex.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n') + added)

        self.change(remove=True)
        self.assertEqual(codex.read_bytes(), original.replace(b'\n', b'\r\n') + added)
        self.assertEqual(self.change(remove=True), {})

    def interrupt_before_state_write(self):
        real_replace = project.replace
        state = self.directory / project.STATE

        def interrupt(path, data):
            if path == state:
                raise SystemExit("simulated process exit")
            real_replace(path, data)

        with project.transaction(self.directory) as db:
            changes, dirs = project.plan(self.directory, False, sys.executable)
            # A terminated process cannot execute apply's in-process recovery.
            with patch.object(project, "replace", side_effect=interrupt), patch.object(project, "restore"):
                with self.assertRaisesRegex(SystemExit, "simulated process exit"):
                    project.apply(self.directory, changes, dirs, db)
        self.assertFalse(state.exists())
        codex = self.directory / project.CODEX
        claude = self.directory / project.CLAUDE
        self.assertEqual(set(tomllib.loads(codex.read_text(encoding="utf8"))["mcp_servers"]), project.SERVICES)
        self.assertEqual(set(json.loads(claude.read_bytes())["mcpServers"]), project.SERVICES)
        return codex, claude

    def test_remove_interrupted_install_preserves_later_user_services(self):
        codex, claude = self.interrupt_before_state_write()
        new_table = b'[mcp_servers.extra]\ncommand = "ours"\n'
        codex.write_bytes(codex.read_bytes() + new_table)
        config = json.loads(claude.read_bytes())
        new_service = {"command": "also-ours", "args": ["arg with spaces"]}
        config["mcpServers"]["extra"] = new_service
        claude.write_text(json.dumps(config, indent=2), encoding="utf8")

        self.change(remove=True)
        self.assertEqual(codex.read_bytes(), new_table)
        self.assertEqual(json.loads(claude.read_bytes()), {"mcpServers": {"extra": new_service}})
        self.assertEqual({p for p in self.directory.rglob("*") if p.is_file()}, {codex, claude})
        after = (codex.read_bytes(), claude.read_bytes())
        self.assertEqual(self.change(remove=True), {})
        self.assertEqual((codex.read_bytes(), claude.read_bytes()), after)

    def test_interrupted_service_conflict_is_retryable_after_user_restores_command(self):
        codex, claude = self.interrupt_before_state_write()
        new_table = b'[mcp_servers.extra]\ncommand = "ours"\n'
        codex.write_bytes(codex.read_bytes() + new_table)
        config = json.loads(claude.read_bytes())
        managed = config["mcpServers"]["lceda"]
        original_command = managed["command"]
        managed["command"] = "user-edited-program"
        new_service = {"command": "also-ours"}
        config["mcpServers"]["extra"] = new_service
        claude.write_text(json.dumps(config, indent=2), encoding="utf8")
        edited = claude.read_bytes()
        journal, = (Path(self.tmp.name).resolve() / "cache").rglob("chatelectra-project-*.sqlite")

        for attempt in (1, 2):
            with self.subTest(attempt=attempt), self.assertRaises(ValueError):
                self.change(remove=True)
            self.assertEqual(claude.read_bytes(), edited)
            with closing(sqlite3.connect(journal.as_uri() + "?mode=ro", uri=True)) as db:
                self.assertIsNotNone(db.execute("SELECT path FROM undo WHERE path=?", (project.CLAUDE,)).fetchone())

        managed["command"] = original_command
        claude.write_text(json.dumps(config, indent=2), encoding="utf8")
        self.change(remove=True)
        self.assertEqual(codex.read_bytes(), new_table)
        self.assertEqual(json.loads(claude.read_bytes()), {"mcpServers": {"extra": new_service}})
        self.assertEqual({p for p in self.directory.rglob("*") if p.is_file()}, {codex, claude})

    def test_external_stdio_scoped_query_and_workbench_tools(self):
        self.change()
        config = json.loads((self.directory / project.CLAUDE).read_bytes())["mcpServers"]
        env = {**os.environ, "LOCALAPPDATA": self.tmp.name, "XDG_CACHE_HOME": self.tmp.name,
               "CHATELECTRA_KB_LIBRARY": str(Path(self.tmp.name).resolve() / "library")}
        for key in ("chatelectra_knowledge", "chatelectra_workbench"):
            service = config[key]
            packets = [
                {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18",
                 "capabilities": {}, "clientInfo": {"name": "project-test", "version": "1"}}},
                {"method": "notifications/initialized"},
                {"id": 2, "method": "tools/list"},
            ]
            if key == "chatelectra_knowledge":
                packets.append({"id": 3, "method": "tools/call", "params": {"name": "kb_search", "arguments":
                    {"scope": "lceda-pro", "query": "inspectNetRules", "limit": 1}}})
            lines = "".join(json.dumps({"jsonrpc": "2.0", **packet}) + "\n" for packet in packets)
            proc = subprocess.run([service["command"], *service["args"]], cwd=self.directory,
                                  env={**env, **service.get("env", {})}, input=lines.encode("utf8"),
                                  capture_output=True, check=True, timeout=30)
            results = {r["id"]: r["result"] for r in map(json.loads, proc.stdout.splitlines())}
            self.assertEqual(results[1]["protocolVersion"], "2025-06-18")
            names = [tool["name"] for tool in results[2]["tools"]]
            if key == "chatelectra_workbench":
                self.assertIn("preview_routes", names)
            else:
                self.assertIn("kb_search", names)
                result = json.loads(results[3]["content"][0]["text"])
                self.assertEqual(result["scope"], "lceda-pro")
                self.assertEqual(result["hits"][0]["id"], "lceda.net-rules")
                self.assertTrue(result["hits"][0]["citations"])

    def test_installed_service_discovers_an_external_board_document_by_its_title(self):
        self.change()
        codex = tomllib.loads((self.directory / project.CODEX).read_text(encoding="utf8"))["mcp_servers"]
        claude = json.loads((self.directory / project.CLAUDE).read_bytes())["mcpServers"]
        env = {**os.environ, "LOCALAPPDATA": self.tmp.name, "XDG_CACHE_HOME": self.tmp.name,
               "CHATELECTRA_KB_LIBRARY": str(Path(self.tmp.name).resolve() / "local-notes.db")}
        text = "# J5 连接器装配\n本版 J5 卡扣朝左。\n"
        doc = self.directory / "装配说明.md"
        doc.write_text(text, encoding="utf8")
        scope = "project:fixture-r7"
        imported = subprocess.check_output(
            [sys.executable, str(project.ROOT / "knowledge/local_library.py"), "import", doc.name,
             "--scope",scope,"--id","notes","--title","珊瑚测量板 装配"],
            cwd=self.directory, env=env, timeout=15)
        self.assertEqual(json.loads(imported)["sha256"], hashlib.sha256(text.encode()).hexdigest())

        def call(service, name, args):
            packet = {"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":name,"arguments":args}}
            out = subprocess.run([service["command"], *service["args"]], cwd=self.directory,
                                 env={**env, **service.get("env", {})}, input=(json.dumps(packet)+"\n").encode(),
                                 capture_output=True, check=True, timeout=15)
            return json.loads(json.loads(out.stdout)["result"]["content"][0]["text"])

        for client in (codex, claude):
            service = client["chatelectra_knowledge"]
            directory = call(service, "kb_scopes", {"match":"珊瑚测量板"})
            self.assertEqual(list(directory["scopes"]), [scope])
            result = call(service, "kb_search", {"scope":next(iter(directory["scopes"])), "query":"J5 卡扣"})
            card = call(service, "kb_show", {"id":result["hits"][0]["id"]})
            citation, = card["citations"]
            self.assertEqual((citation["source"], citation["sha256"], citation["locator"], citation["excerpt"]),
                             ("notes", json.loads(imported)["sha256"], "L1-L2", text.rstrip("\n")))

    @unittest.skipUnless(shutil.which("node"), "Node unavailable")
    def test_nested_planner_uses_the_configured_official_cli(self):
        script = (project.ROOT / "extension/scripts/official-mcp.mjs").as_uri()
        js = f"import {{connect}} from {json.dumps(script)}; const c = connect('lceda-pro', 5000);" + (
             "try { await c.request('initialize', {}); } catch (error) { console.error(error.message); } finally { c.close(); }")
        # Empty PATH and a missing sentinel ensure the failure cannot contact an editor.
        missing = str(self.directory / "absent-cli")
        env = {**os.environ, "PATH": str(self.directory), "CHATELECTRA_LCEDA_CLI": missing}
        run = subprocess.run([shutil.which("node"), "--input-type=module", "-e", js],
                             cwd=self.directory, env=env, capture_output=True, timeout=10)
        self.assertIn(os.fsencode("absent-cli"), run.stderr)


if __name__ == "__main__":
    unittest.main()
