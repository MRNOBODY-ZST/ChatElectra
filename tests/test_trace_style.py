import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "evaluation/AgenticPCBDesignBenchmark/Results"
sys.path.insert(0, str(ROOT / ".agents/skills/pcb-routing-style/scripts"))
from trace_style import measure, records, report


def sample(*rows):
    return "\n".join(map(json.dumps, [
        ["DOCTYPE", "PCB", "1.8"], ["LAYER", 1, "TOP"], ["LAYER", 3, "TOP_SILK"],
        ["LAYER", 15, "SIGNAL"], *rows,
    ]))


class TraceStyle(unittest.TestCase):
    def test_lengths_and_non_copper(self):
        rows = sample(
            ["LINE", "a", 0, "V", 1, 0, 0, 30, 40, 8],
            ["LINE", "b", 0, "V", 15, 40, 40, 30, 50, 8],
            ["LINE", "c", 0, "V", 1, 0, 0, 0, 1, 8],
            ["LINE", "d", 0, "V", 1, 0, 0, 1, 0, 8],
            ["LINE", "e", 0, "V", 1, 0, 0, 0, 0, 8],
            ["LINE", "silk", 0, "", 3, 0, 0, 1000, 1000, 8],
            ["ARC", "arc", 0, "V", 1, 0, 0, 10, 10, 90, 8],
        )
        stats = measure(records(rows), 1.27)
        self.assertEqual(stats["lines"], 5)
        self.assertEqual(stats["arcsNotMeasured"], 1)
        self.assertTrue(all(n == 1 for n in stats["directions"].values()))
        self.assertEqual(stats["longCount"], 0)
        self.assertEqual([v["id"] for v in stats["review"]], ["a"])
        self.assertAlmostEqual(stats["longest"]["lengthMm"], 1.27)
        self.assertAlmostEqual(stats["longest"]["deviationMil"], 7.071068, places=5)

    def test_board_selection_and_filters(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "boards.epro"
            with ZipFile(path, "w") as z:
                z.writestr("PCB/a.epcb", sample())
                z.writestr("PCB/b.epcb", sample(["LINE", "a", 0, "D+", 15, 1, 1, 91, 91, 6]))
            with self.assertRaises(ValueError):
                report(path)
            self.assertIsNone(report(path, "PCB/a.epcb")["general"]["longest"])
            out = report(path, "PCB/b.epcb", nets=["D+"], special=["D+"])
            self.assertEqual(out["special"]["longCount"], 1)
            self.assertEqual(out["general"]["lines"], 0)
            with self.assertRaises(ValueError):
                report(path, "PCB/b.epcb", nets=["typo"])
            with self.assertRaises(ValueError):
                report(path, threshold=float("nan"))

    def test_invalid_data_does_not_look_like_zero_diagonals(self):
        for text in ["", sample(["LINE", "a", 0, "V", 1, 0]),
                     sample(["LINE", "a", 0, "V", 2, 0, 0, 2, 2, 5])]:
            with self.assertRaises(ValueError):
                list(records(text))

    def test_heart_revision_comparison(self):
        for revision, count, maximum in [("02", 34, 12.75), ("03", 0, 1.98)]:
            board = "L1-Heart-Run" + revision
            stats = report(RESULTS / board / (board + "-PCB.epro"))["general"]
            self.assertEqual(stats["longCount"], count)
            self.assertAlmostEqual(stats["longest"]["lengthMm"], maximum, places=2)

    def test_usb_data_is_separate_from_supply_and_cc(self):
        for board, maximum in [("L2A-CP2102-Run02", 3.412), ("L2B-CH340N-Run02", 3.592)]:
            result = report(RESULTS / board / (board + "-PCB.epro"), special=["USB_P", "USB_N"])
            longest = result["general"]["longest"]
            self.assertEqual(longest["net"], "VBUS")
            self.assertAlmostEqual(longest["lengthMm"], maximum, places=3)
            self.assertGreater(result["special"]["lines"], 0)
            self.assertEqual(result["special"]["longCount"], 0)
            self.assertIn("CC1", result["nets"])
