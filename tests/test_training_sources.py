"""Check public practice references against the real benchmark, without network access."""

import csv
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
A1 = ROOT / "evaluation/AgenticPCBDesignBenchmark"


class TrainingSources(unittest.TestCase):
    def test_oshwhub_crosswalk(self):
        with (A1 / "Boards.csv").open(encoding="utf-8-sig", newline="") as f:
            boards = [row["Board"] for row in csv.DictReader(f)]
        with (A1 / "Scorecard.csv").open(encoding="utf-8-sig", newline="") as f:
            items = {(row["Board"], row["Item"]) for row in csv.DictReader(f)}

        catalog = (ROOT / "docs/PCB-Training-OSHWHub.md").read_text(encoding="utf-8")
        main, alternatives = catalog.split("\n## 备选项目\n")
        ids, urls = {}, {}
        for group in (main, alternatives):
            seen = []
            for line in group.splitlines():
                if not line.startswith("| `L"):
                    continue
                keys, source, evidence, task, gap = line.strip("| ").split(" | ")
                board, codes = keys.split("<br>")
                board = board.strip("`")
                seen.append(board)
                for code in codes.split(" · "):
                    self.assertIn((board, code), items)
                link, identity, stamp = source.split("<br>")
                sid, account = identity.split(" · ")
                self.assertRegex(sid, r"^OH-\d+$")
                url = link.split("](")[1].removesuffix(")")
                self.assertRegex(url, rf"^https://oshwhub\.com/{re.escape(account)}/[^/?#\s]+$")
                self.assertEqual(ids.setdefault(sid, url), url)
                self.assertEqual(urls.setdefault(url, sid), sid)
                self.assertRegex(stamp, r"^\d{4}-\d{2}-\d{2} · .+")
                self.assertTrue(evidence and task and gap)
            if group == main:
                self.assertCountEqual(seen, boards)
            else:
                self.assertTrue(seen and set(seen) <= set(boards))
