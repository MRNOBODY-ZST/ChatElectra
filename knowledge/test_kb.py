from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import kb
from evaluate import evaluate
from verify_sources import inspect


class Retrieval(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect(":memory:")
        kb.ensure_index(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_scope_is_exact(self):
        for scope in ("cp2102n-usb", "unknown"):
            self.assertEqual(kb.search(self.db, "差分阻抗", scope)["status"], "no_evidence")
        default_hits = kb.search(self.db, "USB 板上规则 90 欧姆")["hits"]
        self.assertTrue(all(card["scope"] == "lceda-pro" for card in default_hits))
        scoped = kb.search(self.db, "铜边距", "locked-guard", 1)["hits"]
        self.assertEqual(scoped[0]["id"], "locked-guard.clearance")

    def test_catalogue_finds_boards_inside_a_collective_scope(self):
        with patch.object(kb.local_library, "scopes", return_value={}):
            self.assertEqual(kb.list_scopes(), {"defaultScope": "lceda-pro", "scopes": kb.SCOPES})
            directory = kb.list_scopes("ＴｉｎｙＦＰＧＡ‑ＢＸ")
            self.assertEqual(set(directory["scopes"]), {"holdout-v2"})
            for entry in directory["matchingCards"]:
                self.assertEqual(set(entry), {"id","title","scope"})
                full = kb.show(self.db, entry["id"])
                self.assertEqual(entry, {key:full[key] for key in entry})
            self.assertIn("holdout.tinyfpga-led-gap", [c["id"] for c in directory["matchingCards"]])
            self.assertIn("key-gle",kb.list_scopes("KEY1")["scopes"])
            missing = kb.list_scopes("unsupported-part-123")
            self.assertEqual((missing["scopes"],missing["matchingCards"],missing["hasMore"],missing["nextOffset"]), ({},[],False,None))
            for term in ("", "  ", 5, "a"*129):
                with self.assertRaises(ValueError):
                    kb.list_scopes(term)

    def test_card_directory_pagination_is_bounded_and_stable(self):
        full = kb.list_scopes("holdout",limit=20)
        self.assertGreater(full["totalMatchingCards"], 2)
        matched, page = [], kb.list_scopes("holdout",limit=2)
        while True:
            self.assertLessEqual(len(page["matchingCards"]), 2)
            matched.extend(page["matchingCards"])
            if not page["hasMore"]:
                break
            self.assertEqual(page["nextOffset"],len(matched))
            page = kb.list_scopes("holdout",offset=page["nextOffset"],limit=2)
            self.assertEqual(full["scopes"],page["scopes"])
        self.assertIsNone(page["nextOffset"])
        self.assertEqual(len({c["id"] for c in matched}),full["totalMatchingCards"])
        self.assertEqual(matched[:20],full["matchingCards"])
        self.assertEqual(kb.list_scopes("holdout",offset=len(matched)+1)["matchingCards"], [])
        for offset,limit in [(True,2),(0,False),(-1,1),(0,0),(0,21)]:
            with self.assertRaises(ValueError):
                kb.list_scopes("holdout",offset,limit)

    def test_source_provenance(self):
        card = kb.show(self.db, "esp32s3.usb-impedance")
        ref = card["citations"][0]
        self.assertIn("90 Ω", ref["excerpt"])
        self.assertIn("±10%", ref["excerpt"])
        self.assertIn(ref["revision"], ref["url"])
        self.assertTrue(ref["url"].endswith("#L402"))
        self.assertEqual(ref["license"], "CC BY-SA 4.0")
        self.assertEqual(kb.show(self.db, "missing")["status"], "no_evidence")
        subjects = inspect()
        for r in subjects:
            self.assertEqual(r["status"], "verified" if r.get("target") in {"checkout-file","pinned-git-object"} else "remote_not_checked")

    def test_development_questions(self):
        results = evaluate(self.db)["modes"]
        self.assertEqual(results["hybrid"]["hitAt5"], results["hybrid"]["positive"])
        self.assertEqual(results["hybrid"]["correctEmpty"], results["hybrid"]["negative"])
        self.assertGreaterEqual(results["hybrid"]["hitAt5"], results["lexical"]["hitAt5"])

    def test_pdf_rule_preserves_device_scope_and_page(self):
        card = kb.search(self.db,"同一 byte 的 DQ 到 DQS 偏斜上限","am64x-am243x-ddr4",1)["hits"][0]
        self.assertEqual(card["id"],"ti.ddr4-byte-skew")
        source = card["citations"][0]
        self.assertEqual(source["revision"],"SPRACU1A, revised June 2021")
        self.assertIn("DRS37",source["locator"])
        self.assertTrue(source["url"].endswith("#page=20"))
        self.assertFalse(kb.search(self.db,"DDR4 的偏斜","stm32-ddr4")["hits"])

    def test_punctuation_and_fts_input(self):
        self.assertEqual(kb.terms("D−"), kb.terms("D-"))
        self.assertEqual(kb.terms("ESP32‑S3"), kb.terms("ESP32-S3"))
        self.assertNotEqual(kb.terms("D+"), kb.terms("D-"))
        self.assertEqual(kb.search(self.db, '\" OR - **')["status"], "no_evidence")
        with self.assertRaises(ValueError):
            kb.search(self.db, " " * 600)

    def test_cli_cold_concurrency_and_stale_refresh(self):
        with tempfile.TemporaryDirectory() as directory:
            command = [sys.executable, str(kb.DATA_DIR / "kb.py"), "--cache-dir", directory, "index"]
            def run(_):
                return json.loads(subprocess.check_output(command, timeout=15))["catalogHash"]
            with ThreadPoolExecutor(4) as pool:
                digests = list(pool.map(run, range(4)))
            self.assertEqual(len(set(digests)), 1)
            with closing(sqlite3.connect(kb.cache_path(Path(directory)))) as db:
                db.execute("UPDATE metadata SET digest='stale'")
                db.commit()
                self.assertEqual(kb.ensure_index(db), digests[0])
                cards, evidence, _ = kb.read_catalog()
                with patch.object(kb, "read_catalog", return_value=(cards + [cards[0]], evidence, "invalid")):
                    with self.assertRaises(ValueError):
                        kb.ensure_index(db)
                self.assertEqual(kb.indexed_digest(db), digests[0])

    def test_scoped_vendor_comparison(self):
        # Synthetic model input exercises boundary handling only.
        obs = {"device":"ESP32-S3","interface":"native-usb","pairConfirmed":True,"pairNets":["DP","DM"],
               "boardRevision":"synthetic","referenceLayer":"GND-L2","dielectricHeightMm":0.12,"dielectricDk":4,
               "copperThicknessUm":35,"traceWidthMm":0.15,"pairGapMm":0.15,"solverReport":"synthetic-example"}
        for value, status in [(81, "within_predicted_range"), (99, "within_predicted_range"),
                              (80.999, "outside_predicted_range"), (99.001, "outside_predicted_range")]:
            self.assertEqual(kb.check_impedance(self.db, {**obs, "predictedOhm":value})["status"], status)
        for field in ("device","interface","boardRevision","referenceLayer","solverReport","pairNets",
                      "dielectricDk","predictedOhm","pairConfirmed"):
            incomplete = {**obs, "predictedOhm":90}
            incomplete.pop(field)
            self.assertIn(field, kb.check_impedance(self.db, incomplete)["missing"])
        for field, value in (("boardRevision", " Latest "), ("boardRevision", "当前"),
                             ("referenceLayer", "TBD"), ("solverReport", "?"), ("solverReport", "N/A"),
                             ("device", "未知"), ("interface", "tbd"), ("pairNets", ["DP", "?"])):
            with self.subTest(field=field, value=value):
                result = kb.check_impedance(self.db, {**obs, "predictedOhm":90, field:value})
                self.assertEqual(result["status"], "unknown")
                self.assertIn(field, result["missing"])
        self.assertEqual(kb.check_impedance(self.db, {**obs, "interface":"bridge"})["status"], "inapplicable")
        self.assertEqual(kb.check_impedance(self.db, {**obs, "device":"ESP32-C3"})["status"], "inapplicable")
        self.assertIn("predictedOhm", kb.check_impedance(self.db, {**obs, "predictedOhm":True})["missing"])


if __name__ == "__main__":
    unittest.main()
