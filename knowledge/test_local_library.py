from concurrent.futures import ThreadPoolExecutor
import json
import hashlib
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import kb
import local_library
import mcp_server


class ImportedNotes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        # Restoring all of os.environ can drop empty GIT_CONFIG_VALUE_* on Windows.
        key = "CHATELECTRA_KB_LIBRARY"
        if key in os.environ:
            self.addCleanup(os.environ.__setitem__, key, os.environ[key])
        else:
            self.addCleanup(os.environ.pop, key, None)
        os.environ[key] = str(self.root / "notes.db")
        self.file = self.root / "fixture.md"
        self.file.write_text(
            "# J5 装配约束\n插座缺口朝北，逐位对照装配图。\n", encoding="utf8"
        )
        self.scope = "project:fixture"
        self.db = sqlite3.connect(":memory:")
        kb.ensure_index(self.db)
        self.addCleanup(self.db.close)

    def add(self):
        return local_library.import_file(self.file, self.scope, "assembly", "装配试验")

    def test_atomic_import_scope_and_old_revision(self):
        with ThreadPoolExecutor(2) as pool:
            imports = list(pool.map(lambda _: self.add(), range(2)))
        self.assertEqual(sum(row["changed"] for row in imports), 1)
        self.assertIn(self.scope, local_library.scopes())
        card = kb.search(self.db, "插座缺口", self.scope)["hits"][0]
        self.assertEqual(kb.show(self.db, card["id"])["title"], card["title"])
        self.assertEqual(card["citations"][0]["locator"], "L1-L2")
        self.assertEqual(kb.search(self.db, "插座缺口", "project:other")["hits"], [])
        self.file.write_text("# J5 装配约束\n挡块移至西侧。\n", encoding="utf8")
        self.assertTrue(self.add()["changed"])
        self.assertFalse(kb.search(self.db, "插座缺口", self.scope)["hits"])
        self.assertIn(
            "朝北",
            local_library.source(self.scope, "assembly", imports[0]["sha256"])["text"],
        )
        with self.assertRaises(ValueError):
            local_library.import_file(
                self.file, "lceda-pro", "assembly", "invalid scope"
            )

    def test_live_stdio_discovers_import_without_restart(self):
        with subprocess.Popen(
            [sys.executable, str(kb.DATA_DIR / "mcp_server.py")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf8",
        ) as proc:

            def call(name, args):
                data = {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": name, "arguments": args},
                }
                print(json.dumps(data), file=proc.stdin, flush=True)
                return json.loads(
                    json.loads(proc.stdout.readline())["result"]["content"][0]["text"]
                )

            try:
                self.assertNotIn(self.scope, call("kb_scopes", {})["scopes"])
                receipt = self.add()
                self.assertIn(self.scope, call("kb_scopes", {})["scopes"])
                result = call(
                    "kb_search",
                    {"scope": self.scope, "query": "缺口朝向", "mode": "vector"},
                )
                self.assertEqual(
                    result["hits"][0]["citations"][0]["sha256"], receipt["sha256"]
                )
            finally:
                proc.stdin.close()

    def test_scope_lookup_by_current_document_title_or_id(self):
        self.add()
        other = "project:next-revision"
        local_library.import_file(self.file, other, "coral-notes", "珊瑚测量板 Ｒ７")
        for term in ("珊瑚测量板 r7", "CORAL‑NOTES", "next-revision"):
            self.assertEqual(set(kb.list_scopes(term)["scopes"]), {other})
        self.assertEqual(set(kb.list_scopes("装配试验")["scopes"]), {self.scope})
        self.assertEqual(kb.list_scopes("插座缺口朝北")["scopes"], {})
        local_library.import_file(self.file, other, "coral-notes", "更名后的控制板")
        self.assertEqual(kb.list_scopes("珊瑚测量板 r7")["scopes"], {})
        self.assertEqual(set(kb.list_scopes("更名后的控制板")["scopes"]), {other})

    def test_import_preserves_an_unrelated_database(self):
        from contextlib import closing

        with (
            closing(sqlite3.connect(local_library.library_path())) as unrelated,
            unrelated,
        ):
            unrelated.execute("CREATE TABLE cards (example TEXT)")
            unrelated.execute("INSERT INTO cards VALUES ('keep')")
        with self.assertRaisesRegex(ValueError, "ChatElectra project library"):
            self.add()
        with closing(sqlite3.connect(local_library.library_path())) as unrelated:
            self.assertEqual(
                unrelated.execute("SELECT example FROM cards").fetchall(), [("keep",)]
            )

    def test_rank_and_citations_match_existing_project_libraries(self):
        from contextlib import closing

        self.add()
        self.file.write_text("# J4 装配约束\n插座缺口朝西。\n", encoding="utf8")
        local_library.import_file(self.file, self.scope, "alternate", "另一份装配指引")
        modes = ("lexical", "vector", "hybrid")
        expected = [
            kb.search(self.db, "装配缺口", self.scope, mode=mode) for mode in modes
        ]
        with closing(sqlite3.connect(local_library.library_path())) as notes, notes:
            notes.execute("DROP TABLE vector_terms_index")
            notes.execute("DROP TABLE term_idf")
        previous = [
            kb.search(self.db, "装配缺口", self.scope, mode=mode) for mode in modes
        ]
        self.assertEqual(expected, previous)
        self.assertEqual(len(previous[0]["hits"]), 2)

    def test_pdf_keeps_physical_pages_and_original_revision(self):
        pdf = self.root / "guide.pdf"
        original = b"%PDF-1.4 test input"
        pdf.write_bytes(original)
        extracted = "\fFerrite bead\n" + "test line\n" * 1100 + "\f"
        version = local_library.Document(
            extracted, hashlib.sha256(original).hexdigest(), original
        )
        with patch.object(local_library, "read_document", return_value=version):
            receipt = local_library.import_file(
                pdf, self.scope, "guide", "Assembly guide"
            )
        self.assertEqual((receipt["pages"], receipt["pagesWithoutText"]), (2, [1]))
        hit = kb.search(self.db, "Ferrite", self.scope)["hits"][0]["citations"][0]
        self.assertEqual((hit["sha256"], hit["page"]), (version.digest, 2))
        self.assertTrue(hit["locator"].startswith("p. 2, L1-"))
        args = {
            "scope": self.scope,
            "document": "guide",
            "sha256": version.digest,
            "page": 2,
        }
        page = mcp_server.invoke(self.db, "kb_pdf_page", args)
        rest = mcp_server.invoke(
            self.db, "kb_pdf_page", {**args, "offset": page["nextOffset"]}
        )
        self.assertEqual(page["text"] + rest["text"], extracted.strip("\f"))
        self.assertIsNone(rest["nextOffset"])
        with self.assertRaises(ValueError):
            mcp_server.invoke(self.db, "kb_pdf_page", {**args, "page": 3})
        self.file.write_text("Latest assembly revision", encoding="utf8")
        local_library.import_file(self.file, self.scope, "guide", "Assembly guide")
        restored = self.root / "restored.pdf"
        local_library.source(self.scope, "guide", version.digest, output=restored)
        self.assertEqual(restored.read_bytes(), original)
        with self.assertRaises(FileExistsError):
            local_library.source(self.scope, "guide", version.digest, output=restored)
