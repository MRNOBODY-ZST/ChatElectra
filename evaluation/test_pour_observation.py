import json
from pathlib import Path
import unittest

from verify_pour_spacing import explicit_eagle_pours, track_to_pour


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


if __name__ == "__main__":
    unittest.main()
