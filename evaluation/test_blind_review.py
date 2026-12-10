import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).parent / "blind-review"
module = importlib.util.spec_from_file_location("collect_reviews", ROOT / "collect.py")
collector = importlib.util.module_from_spec(module)
module.loader.exec_module(collector)
KEY = ROOT / "forms/organizer-key.json"


def mock_answer(packet, reviewer, mapping):
    return {"packet": packet, "reviewer": reviewer, "prior": "不确定", "comments": "",
            "scores": {code: {dim: {"score": None, "note": f"test-{code}"}
                              for dim in collector.DIMENSIONS} for code in mapping}}


class BlindReview(unittest.TestCase):
    def test_mcu_source_is_only_context(self):
        result = collector.collect(ROOT / "mcu-forms/organizer-key.json", [])
        self.assertEqual(set(result["scoresByImage"]), {"reference", "alternate"})
        self.assertIn("source", result["sourceSha256"])
        self.assertEqual(result["received"], 0)

    def test_empty_and_independent_mappings(self):
        self.assertEqual(collector.collect(KEY, [])["received"], 0)
        forms = json.loads(KEY.read_bytes())["forms"]
        with TemporaryDirectory() as temp:
            paths = []
            for i, (packet, form) in enumerate(forms.items()):
                path = Path(temp) / f"mock-{i}.json"
                path.write_text(json.dumps(mock_answer(packet, f"mock-{i}", form["mapping"])))
                paths.append(path)
            result = collector.collect(KEY, paths)
            self.assertEqual(result["pendingForms"], [])
            self.assertEqual(result["received"], 2)
            for scores in result["scoresByImage"].values():
                self.assertEqual(len(scores["marks"]), 2)
                self.assertIsNone(scores["marks"][0]["score"])
                self.assertNotEqual(scores["marks"][0]["note"], scores["marks"][1]["note"])
            with self.assertRaisesRegex(ValueError, "repeated packet"):
                collector.collect(KEY, [paths[0], paths[0]])
            data = json.loads(paths[1].read_bytes())
            data["reviewer"] = "MOCK-0"
            paths[1].write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "repeated reviewer"):
                collector.collect(KEY, paths)

    def test_low_missing_and_invalid_score(self):
        packet, form = next(iter(json.loads(KEY.read_bytes())["forms"].items()))
        answer = mock_answer(packet, "test", form["mapping"])
        with TemporaryDirectory() as temp:
            path = Path(temp) / "mock.json"
            for value in (None, 1, 2, False, 6):
                with self.subTest(value=value):
                    answer["scores"]["K"]["marks"] = {"score": value, "note": " "}
                    path.write_text(json.dumps(answer))
                    with self.assertRaises(ValueError):
                        collector.collect(KEY, [path])
