"""Cross-check the public practice ledger against A1 and the curated source table."""
import csv
from collections import Counter, defaultdict
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
A1 = ROOT / "evaluation/AgenticPCBDesignBenchmark"
STATUS = {"未开始", "进行中", "部分完成", "待验证", "已完成", "阻塞"}


def rows(label):
    path = ROOT / f"docs/PCB-Training-{label}.md"
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("| "):
            yield [v.strip() for v in line.strip("|").split("|")]


def table(name):
    with (A1 / name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


class TrainingCoverage(unittest.TestCase):
    def setUp(self):
        self.ledger = [r for r in rows("Coverage") if r[0].startswith("L")]

    def test_primary_board_and_criteria_coverage(self):
        boards = [row["Board"] for row in table("Boards.csv")]
        self.assertEqual(len(set(boards)), 36)
        primary = [r[0] for r in self.ledger if r[3].startswith("主选 ")]
        self.assertCountEqual(primary, boards)
        self.assertEqual(sum(r[3].startswith("备选 ") for r in self.ledger), 4)
        scores = defaultdict(list)
        for row in table("Scorecard.csv"):
            scores[row["Board"]].append(row["Item"])
        self.assertCountEqual(scores, boards)
        for board in boards:
            self.assertEqual(len(scores[board]), 10)
            self.assertEqual(len(set(scores[board])), 10)
        for board, focus, *_ in self.ledger:
            self.assertTrue(set(focus.split(" · ")) <= set(scores[board]), board)

    def test_source_links_and_reused_families(self):
        expected = {}
        links = {}
        for r in rows("OSHWHub"):
            if not r[0].startswith("`L"):
                continue
            board, focus = r[0].split("<br>")
            link, source = re.search(r"\]\((https://oshwhub\.com/[^)]+)\)<br>(OH-\d+)", r[1]).groups()
            key = board.strip("`"), source
            self.assertNotIn(key, expected)
            expected[key] = focus, r[3].split("**")[1]
            self.assertEqual(links.setdefault(source, link), link)
        self.assertEqual(len(set(links.values())), 38)
        self.assertEqual(len(links), 38)
        self.assertCountEqual([(r[0], r[2]) for r in self.ledger], list(expected))
        families = {}
        for board, focus, source, _, track, family, *_ in self.ledger:
            self.assertEqual((focus, track), expected[board, source])
            self.assertTrue(family)
            self.assertEqual(families.setdefault(source, family), family)
        self.assertEqual(families["OH-17"], families["OH-47"])
        reused = Counter(r[2] for r in self.ledger)
        self.assertEqual({s for s, n in reused.items() if n > 1}, {"OH-38", "OH-39"})

    def test_progress_scope(self):
        for board, _, source, choice, scope, family, practice, whole, cases in self.ledger:
            self.assertIn(practice, STATUS)
            if choice.startswith("备选 "):
                self.assertEqual(whole, "同主选")
            else:
                self.assertIn(whole, STATUS)
            if scope.endswith(" · R") and whole == "已完成":
                self.assertGreaterEqual(len(set(re.findall(r"T\d{4,}", cases))), 2,
                                        f"{board} 需另列独立整板题号")
            if practice != "未开始":
                self.assertRegex(cases, r"T\d{4,}", source)


if __name__ == "__main__":
    unittest.main()
