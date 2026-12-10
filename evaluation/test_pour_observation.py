import json
from pathlib import Path
import unittest
from unittest.mock import patch

from verify_pour_spacing import explicit_eagle_pours, track_to_pour
from probe_poured import probe, summarize


class PourComparison(unittest.TestCase):
    def test_observed_lower_triangle_cell(self):
        path = Path(__file__).parent / "outline-regression/copper-gap/spacing-snapshot.json"
        rule = json.loads(path.read_text(encoding="utf8"))["rule"]
        probe = track_to_pour(rule, "1")
        self.assertEqual(probe["clearanceMil"], "6")
        self.assertEqual(probe["cells"], [{"row": 7, "column": 0, "value": "0.1524"}])

    def test_missing_or_disagreeing_cell_cannot_establish_clearance(self):
        names = ["Track", "Copper/Plane Zone"]
        for matrix in ([[6], []], [[6, 10], [6, 6]], [[6], [None, 6]]):
            with self.subTest(matrix=matrix), self.assertRaises(ValueError):
                track_to_pour({"row": names, "column": names, "unit": "mil", "tables": {"1": {"content": matrix}}}, "1")

    def test_inherited_isolation_is_distinct_from_explicit_source_requirement(self):
        xml = b"""<eagle><drawing><board><signals><signal name="G">
        <polygon layer="1" isolate="0.254" width="0.254"><vertex x="0" y="0"/></polygon>
        <polygon layer="16" isolate="0"/><polygon layer="15"/></signal></signals></board></drawing></eagle>"""
        self.assertEqual([p["explicitIsolateMil"] for p in explicit_eagle_pours(xml)], ["10", None, None])

    def test_native_path_summary_preserves_subpath_count_and_orientation_digest(self):
        def sample(polygon):
            region = {"fills": [{"id": "island", "fill": True, "width": 0, "paths": [polygon, [1, 1, "L", 2, 1, 1, 1]]}]}
            result = summarize({"pours": [{"region": None}, {"region": region}]})
            self.assertIsNone(result["pours"][0]["region"])
            return result["pours"][1]["region"]["fills"][0]
        forward = sample([0, 0, "L", 3, 0, 0, 3, 0, 0])
        reverse = sample([0, 0, "L", 0, 3, 3, 0, 0, 0])
        self.assertEqual((forward["pathCount"], forward["commandCounts"]), (2, {"L": 2}))
        self.assertNotEqual(forward["pathSha256"], reverse["pathSha256"])

    def test_default_probe_does_not_attempt_a_copy_or_rebuild(self):
        responses = [[{"uuid": "source"}], {"source": "source", "project": "p"}, {"all": [], "pours": []}]
        observed = {}
        with patch("probe_poured.invoke", side_effect=responses) as native:
            probe(Path("."), "session", observed, False)
        self.assertEqual(observed["phase"], "source-read")
        self.assertEqual(observed["sourceRead"]["all"], [])
        for call in native.call_args_list:
            self.assertNotIn("copyPcb", call.args[2])
            self.assertNotIn("rebuildAllCopperRegions", call.args[2])


if __name__ == "__main__":
    unittest.main()
