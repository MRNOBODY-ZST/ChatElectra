from copy import deepcopy
import os
from pathlib import Path
import unittest

from holdout import MANIFEST, get_board, inspect_kicad
from kicad_outline_fidelity import compare_kicad_outline, source_edges
from outline_fidelity import audit_outline


LINE = '(gr_line (start 0 2.54) (end 2.54 5.08) (angle 90) (layer Edge.Cuts) (width 0.254))'
SHAPE = {"id": "edge", "type": "POLY", "kind": "BOARD_OUTLINE", "layer": 11, "width": 10,
         "path": [100, -200, "L", 0, -100]}


def compare(content, shapes):
    raw = f'(kicad_pcb (version 20171130) {content})'.encode()
    return compare_kicad_outline(source_edges(raw), {"shapes": shapes})


class KicadBoardEdges(unittest.TestCase):
    def test_signed_y_axis_reordered_endpoints_and_width_are_separate(self):
        self.assertEqual(compare(LINE, [SHAPE])["status"], "verified")
        result = compare(LINE, [{**SHAPE, "width": 6}])
        self.assertEqual((result["status"], result["centerlines"]), ("mismatch", "verified"))
        self.assertEqual(result["matches"][0]["widthDeltaMil"], -4)
        for path in ([100, 200, "L", 0, 100], [100, -200.0001, "L", 0, -100]):
            result = compare(LINE, [{**SHAPE, "path": path}])
            self.assertEqual((len(result["missing"]), len(result["extra"])), (1, 1))

    def test_nested_objects_are_counted_and_text_cannot_inject_fake_edges(self):
        quoted = '(gr_text "(layer Edge.Cuts) (gr_line)" (layer F.SilkS))'
        self.assertEqual(compare(quoted + LINE, [SHAPE])["status"], "verified")
        for other in (f'(module "case" {LINE})', '(gr_arc (layer Edge.Cuts))',
                      LINE.replace('(width 0.254)', '(width 0.254) (width 5)')):
            result = compare(LINE + other, [SHAPE])
            self.assertEqual(result["status"], "unverified")
            self.assertEqual(len(result["sourceUnparsed"]), 1)

    def test_each_duplicate_centerline_requires_a_native_stroke(self):
        self.assertEqual(len(compare(LINE + LINE, [SHAPE])["missing"]), 1)
        duplicate = deepcopy(SHAPE)
        duplicate["id"] = "second-edge"
        self.assertEqual(compare(LINE + LINE, [SHAPE, duplicate])["status"], "verified")

    def test_real_kicad_centerlines_and_widths(self):
        cache = Path(os.environ.get("LOCALAPPDATA") or Path.home()/".cache") / "ChatElectra/holdout-v1"
        for name, count, delta in (("tinyfpga-bx", 4, 0), ("esp32-poe", 8, -4.09449)):
            spec = next(b for b in MANIFEST["boards"] if b["id"] == name)
            if not all((cache / (name + suffix)).is_file() for suffix in (".kicad_pcb", ".rights.txt")):
                self.skipTest("Install the frozen sources with holdout.py --fetch")
            with self.subTest(name=name):
                raw = get_board(spec, cache, False)
                masked = inspect_kicad(raw, spec["targetNet"])[2].encode()
                result = audit_outline(spec, raw, masked)
                evidence = result["evidence"]
                self.assertEqual(evidence["centerlines"], "verified")
                self.assertEqual(result["status"], "verified" if delta == 0 else "mismatch")
                self.assertEqual([m["widthDeltaMil"] for m in evidence["matches"]], [delta] * count)
