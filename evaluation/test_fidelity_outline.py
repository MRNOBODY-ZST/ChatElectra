"""Compare EAGLE Dimension wires with native LCEDA board-edge measurements."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

from holdout import digest
from outline_fidelity import audit_eagle_outline, compare_outline


BOARD = """<board><plain>
  <wire x1="0" y1="2.54" x2="2.54" y2="0" width="0.2032" layer="20" curve="90"/>
  <wire x1="2.54" y1="0" x2="5.08" y2="2.54" width="0.2032" layer="20" curve="-90"/>
  <wire x1="5.08" y1="2.54" x2="0" y2="2.54" width="0.2032" layer="20"/>
  <wire x1="1" y1="1" x2="2" y2="2" width="0.25" layer="21"/>
</plain></board>"""


def shape(identifier, path):
    return {"id": identifier, "type": "POLY", "kind": "BOARD_OUTLINE", "layer": 11, "width": 8, "path": path}


class OutlineFidelity(unittest.TestCase):
    def setUp(self):
        self.board = ElementTree.fromstring(BOARD)
        self.row = {"id": "outline-fixture", "maskedSha256": "0" * 64,
                    "classification": "rectangle", "reservedEdgeBoxes": 0, "shapes": [
                        shape("id-a", [0, 100, "ARC", 90, 100, 0]),
                        shape("id-b", [100, 0, "ARC", -90, 200, 100]),
                        shape("id-c", [200, 100, "L", 0, 100]),
                    ]}

    def test_edges_survive_reordering_endpoint_reversal_and_both_sweep_signs(self):
        self.row["shapes"] = [shape("id-c", [0, 100, "L", 200, 100]),
                              shape("id-b", [200, 100, "ARC", 90, 100, 0]),
                              shape("id-a", [100, 0, "ARC", -90, 0, 100])]
        result = compare_outline(self.board, self.row)
        self.assertEqual((result["status"], result["missing"], result["extra"]), ("verified", [], []))

    def test_arc_requires_matching_sweep_and_native_token_order(self):
        for bad_path in ([100, 0, "ARC", 90, 0, 100],       # reversed endpoints, unchanged sweep
                         [0, 100, "ARC", -90, 100, 0],      # original endpoints, wrong sign
                         [0, 100, "ARC", 100, 0, 90]):      # (x2,y2,sweep) in the native slots
            with self.subTest(path=bad_path):
                self.row["shapes"][0]["path"] = bad_path
                result = compare_outline(self.board, self.row)
                self.assertEqual(result["status"], "mismatch")
                self.assertEqual((len(result["missing"]), len(result["extra"])), (1, 1))

    def test_fixed_precision_accounts_for_floating_unit_conversion(self):
        first = self.row["shapes"][0]
        first["width"] = 8.0000001
        first["path"] = [0.0000001, 100, "ARC", 90.0000001, 99.9999999, 0]
        self.assertEqual(compare_outline(self.board, self.row)["status"], "verified")
        for field, token in (("width", None), ("path", 3), ("path", 4)):
            with self.subTest(field=field, token=token):
                changed = deepcopy(self.row)
                entry = changed["shapes"][0]
                if field == "width":
                    entry["width"] += 0.0001
                else:
                    entry["path"][token] += 0.0001
                result = compare_outline(self.board, changed)
                self.assertEqual(result["status"], "mismatch")
                self.assertEqual((len(result["missing"]), len(result["extra"])), (1, 1))

    def test_duplicate_source_and_native_records_keep_their_multiplicity(self):
        native_extra = deepcopy(self.row)
        native_extra["shapes"].append({**native_extra["shapes"][0], "id": "duplicate-geometry"})
        result = compare_outline(self.board, native_extra)
        self.assertEqual((result["status"], len(result["missing"]), len(result["extra"])), ("mismatch", 0, 1))
        self.board.find("plain").append(deepcopy(self.board.find("plain/wire")))
        result = compare_outline(self.board, self.row)
        self.assertEqual((result["status"], len(result["missing"]), len(result["extra"])), ("mismatch", 1, 0))
        self.assertEqual(compare_outline(self.board, native_extra)["status"], "verified")

    def test_unknown_source_or_native_geometry_is_unverified(self):
        for edit in ({"path": [0, 100, "BEZIER", 90, 100, 0]}, {"type": "IMAGE"}, {"layer": 4},
                     {"path": [0, 100, "ARC", 90]}, {"width": float("nan")}):
            with self.subTest(change=edit):
                row = deepcopy(self.row)
                row["shapes"][0].update(edit)
                result = compare_outline(self.board, row)
                self.assertEqual(result["status"], "unverified")
                self.assertIsInstance(result["missing"], list)
                self.assertIsInstance(result["extra"], list)
        ElementTree.SubElement(self.board.find("plain"), "polygon", layer="20", width="0")
        self.assertEqual(compare_outline(self.board, self.row)["status"], "unverified")

    def test_absent_shape_inventory_cannot_be_inferred_from_classification(self):
        del self.row["shapes"]
        result = compare_outline(self.board, self.row)
        self.assertEqual(result["status"], "unverified")
        self.assertIsInstance(result["missing"], list)
        self.assertIsInstance(result["extra"], list)

    def test_dimension_primitive_outside_plain_requires_its_own_coordinate_transform(self):
        library = ElementTree.fromstring('<libraries><library name="test"><packages><package name="edge">'
                                         '<wire x1="0" y1="0" x2="1" y2="1" width="0" layer="20"/>'
                                         '</package></packages></library></libraries>')
        self.board.append(library)
        result = compare_outline(self.board, self.row)
        self.assertEqual(result["status"], "unverified")
        self.assertTrue(result["sourceUnparsed"])

    def test_native_records_with_unknown_opcode_or_duplicate_id_cannot_disappear(self):
        for bad_row in (shape("extra-id", [0, 0, "SPLINE", 0, 1]), self.row["shapes"][0], None):
            with self.subTest(record=bad_row):
                row = deepcopy(self.row)
                row["shapes"].append(bad_row)
                result = compare_outline(self.board, row)
                self.assertEqual(result["status"], "unverified")
                self.assertTrue(result["nativeUnparsed"])

    def test_audit_rejects_wrong_mask_source_and_changed_capture_bytes(self):
        original = ("<eagle><drawing>" + BOARD + "</drawing></eagle>").encode("utf8")
        spec = {"id": self.row["id"], "sourceSha256": digest(original)}
        self.row["maskedSha256"] = digest(original)
        capture = json.dumps([self.row]).encode("utf8")
        with patch("outline_fidelity.CAPTURE") as archive, patch("outline_fidelity.CAPTURE_SHA", digest(capture)):
            archive.read_bytes.return_value = capture
            self.assertEqual(audit_eagle_outline(spec, original, original)["status"], "verified")
            # Whitespace leaves all edges unchanged but belongs to another file revision.
            self.assertEqual(audit_eagle_outline(spec, original, original + b"\n")["status"], "mismatch")
            self.assertEqual(audit_eagle_outline(spec, original + b"\n", original)["status"], "mismatch")
            archive.read_bytes.return_value = capture + b" "
            self.assertEqual(audit_eagle_outline(spec, original, original)["status"], "mismatch")

    def test_cached_frozen_eagle_files_match_independent_imports(self):
        from holdout import MANIFEST, get_board, inspect_eagle
        cache = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache") / "ChatElectra" / "holdout-v1"
        records = json.loads(Path(__file__).with_name("outline-regression").joinpath("imported-outlines.json").read_bytes())
        names = {"qwiic-twist": 4, "bmp280": 8}
        if any(not (cache / (name + suffix)).is_file() for name in names for suffix in (".brd", ".rights.txt")):
            self.skipTest("Frozen EAGLE inputs are optional in offline checkouts")
        for name, count in names.items():
            with self.subTest(board=name):
                spec = next(b for b in MANIFEST["boards"] if b["id"] == name)
                raw = get_board(spec, cache, False)
                masked = inspect_eagle(raw, spec["targetNet"])[2].encode("utf8")
                row = next(r for r in records if r["id"] == name)
                self.assertEqual(digest(masked), row["maskedSha256"])
                self.assertEqual(len(row["shapes"]), count)
                self.assertEqual(compare_outline(ElementTree.fromstring(masked).find("drawing/board"), row)["status"],
                                 "verified")
