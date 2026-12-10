import json
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from verify_pour_spacing import explicit_eagle_pours, track_to_pour
from probe_poured import copy_native_project, directory_digest, inspect_filesystem_copy, probe, summarize


class PourComparison(unittest.TestCase):
    def test_sealed_rebuild_tracks_fill_kind_and_checks_original_bytes(self):
        base = Path(__file__).parent / "outline-regression/copper-gap"
        receipt = json.loads((base / "rebuilt-project.json").read_text())
        original = json.loads((base / "poured-native.json").read_text())
        self.assertEqual(receipt["maskedSha256"], original["maskedSha256"])
        self.assertEqual(receipt["source"], original["source"])
        self.assertTrue(receipt["saved"])
        self.assertEqual({r["sha256"] for r in receipt["sourceDirectoryChecks"]}, {receipt["sourceDirectorySha256"]})
        self.assertEqual(receipt["copyBefore"]["all"], [])
        for stage in ("copyAfter", "copyReopened"):
            result = receipt[stage]
            self.assertEqual(result["target"]["groundRatlines"], 0)
            self.assertEqual(len(result["target"]["groundPins"]), 13)
            self.assertEqual(result["topGroundToExistingTraces"]["status"], "unknown")
            for layer, solid, stroked in ((1, 11, 27), (2, 3, 7)):
                records = next(p["region"]["fills"] for p in result["pours"] if p["layer"] == layer and p["net"] == "GND")
                self.assertEqual(sum(f["fill"] is True and f["width"] == 0 for f in records), solid)
                self.assertEqual(sum(f["fill"] is False and f["width"] == 1 for f in records), stroked)

    def test_clone_has_independent_complete_directory_content(self):
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            source = work / "mask"
            folder = source / "native"
            folder.mkdir(parents=True)
            (folder / "board.epcb2").write_bytes(b"copper records")
            descriptor = folder / "case.eprj3"
            descriptor.write_bytes(b"project descriptor")
            clone, original = copy_native_project(source, descriptor, work / "scratch")
            self.assertEqual(directory_digest(work / "scratch"), directory_digest(source))
            (clone.parent / "board.epcb2").write_bytes(b"rebuilt records")
            self.assertEqual(directory_digest(source)[0], original)
            self.assertNotEqual(directory_digest(work / "scratch")[0], original)
            with self.assertRaises(ValueError):
                copy_native_project(source, descriptor, source / "inside")

    def test_whole_copy_reopens_only_the_independent_files(self):
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            source = work / "mask"
            source.mkdir()
            descriptor = source / "case.eprj3"
            descriptor.write_text("frozen")
            states = []

            @contextmanager
            def fake_session(path):
                self.assertEqual(path, work / "isolated-rebuild" / "case.eprj3")
                states.append("opened")
                try:
                    yield "scratch-session"
                finally:
                    states.append("closed")

            identity = {"source":"pcb", "project":"project", "hostVersion":"fixture"}
            observed = {}
            with patch("probe_poured.hidden", fake_session), patch("probe_poured.focus_import", return_value=identity), \
                 patch("probe_poured.inspect_copied_board", side_effect=[{"pours":[]}, {"pours":[]}, {"pours":[]}]), \
                 patch("probe_poured.invoke", side_effect=[[], True]):
                inspect_filesystem_copy(work, descriptor, observed)
            self.assertEqual(states, ["opened", "closed", "opened", "closed"])
            self.assertEqual(observed["phase"], "completed")
            self.assertEqual(observed["copyReopened"], {"pours":[]})
            self.assertIsNone(observed["reopenedSameTopGroundGeometry"])
            self.assertEqual({r["sha256"] for r in observed["sourceDirectoryChecks"]}, {directory_digest(source)[0]})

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
