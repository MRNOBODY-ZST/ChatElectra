"""Independently exercise board-side placement, duplicate numbering and coverage of physical pads."""
from collections import Counter
from hashlib import sha256
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"evaluation"))
from tinyfpga_pad_geometry import extract_geometry


def board(*parts):
    stack = "(layers(0 F.Cu signal)(1 In1.Cu power hide)(2 In2.Cu power)(31 B.Cu signal)(32 B.Adhes user))"
    return f"(kicad_pcb(version 4){stack}{' '.join(parts)})".encode()


def part(ref, side, xy, pads):
    return f"(module Lib:Part(layer {side})(at {xy})(fp_text reference {ref}){pads})"


class PadGeometry(unittest.TestCase):
    def test_rotations_come_from_separate_footprint_and_pad_frames(self):
        for side in ("F.Cu", "B.Cu"):
            with self.subTest(side=side):
                pad = f"(pad A12 smd oval(at 3 -2 150)(size 1 2)(layers {side}))"
                r = extract_geometry(board(part("U1", side, "12 34 -90", pad)))
                self.assertEqual(r["status"], "observed",r)
                self.assertEqual((r["components"][0]["centerMm"],r["components"][0]["angleDeg"]), ([12,34],270))
                row = r["pads"][0]
                self.assertEqual((row["centerMm"],row["angleDeg"],row["localAnchorMm"]), ([14,37],150,[3,-2]))
                self.assertEqual((row["side"],row["copperLayers"],row["sizeMm"]), (side,[side],[1,2]))
        r = extract_geometry(board(part("J2","B.Cu","30 20 45",
                                        "(pad 1 smd rect(at 2 2)(size .5 1)(layers B.Cu))")))
        self.assertEqual(r["pads"][0]["centerMm"], [32.828427,20])
        self.assertEqual(r["pads"][0]["angleDeg"], 0)

    def test_occurrences_wildcard_and_empty_footprint_survive(self):
        pads = ('(pad 6 thru_hole circle(at -1 0)(size 2 2)(drill 1)(layers *.Cu *.Mask))'
                '(pad 6 thru_hole rect(at 1 0)(size 1 3)(drill .7)(layers *.Cu *.Mask))'
                '(pad "" np_thru_hole circle(at 0 1)(size 1 1)(drill 1)(layers *.Cu *.Mask))')
        r = extract_geometry(board(part("J1","F.Cu","10 10",pads), part("LOGO","B.Cu","5 5","")))
        self.assertEqual(r["status"], "observed")
        self.assertEqual(len(r["components"]), 2)
        self.assertEqual(r["components"][1]["physicalPads"], 0)
        self.assertEqual((r["counts"]["physicalPads"],r["counts"]["numberedEndpoints"],r["counts"]["unnumberedPads"]), (3,1,1))
        self.assertEqual(len({p["id"] for p in r["pads"]}), 3)
        self.assertEqual(r["pads"][0]["copperLayers"], ["F.Cu","In1.Cu","In2.Cu","B.Cu"])

    def test_unknown_geometry_keeps_anchor_and_does_not_claim_a_copper_center(self):
        pads = ('(pad 1 smd rect(at 0 0)(size 2 2)(layers F.Cu))'
                '(pad 2 smd custom(at 1 2)(size 2 2)(layers F.Cu)(primitives(gr_poly)))'
                '(pad 3 thru_hole oval(at 3 4)(size 3 2)(layers *.Cu)(drill .7(offset 1 0)))'
                '(pad 4 smd rect(at 0 1)(size 2 1)(layers In9.Cu))')
        r = extract_geometry(board(part("J3","F.Cu","10 20",pads)))
        self.assertEqual(r["status"], "partial")
        self.assertEqual(r["counts"]["unmodeledPads"], 3)
        self.assertEqual(r["pads"][0]["centerMm"], [10,20])
        for p in r["pads"][1:]:
            self.assertTrue(p["unmodeled"])
            self.assertIsNone(p["centerMm"])
        self.assertEqual(r["pads"][2]["anchorMm"], [13,24])

    def test_bad_reference_or_dimensions_reject_inventory(self):
        p = part("J1","B.Cu","0 0","(pad 1 smd rect(at 1 2)(size 2 3)(layers B.Cu))")
        for raw in (board(p,p), board(p.replace("size 2 3", "size NaN 3")), board(p.replace("(at 1 2)","(at 1)")),
                    board(p).replace(b"version 4",b"version 20241229")):
            r = extract_geometry(raw)
            self.assertEqual(r["status"], "unsupported")
            self.assertEqual(r["pads"], [])
            self.assertTrue(r["unmodeled"])

    def test_frozen_bx_reference_occurrences_and_positions(self):
        root = Path(os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home()/".cache")
        pcb = root/"ChatElectra"/"holdout-v1"/"tinyfpga-bx.kicad_pcb"
        if not pcb.is_file():
            self.skipTest("pinned TinyFPGA-BX KiCad PCB is unavailable")
        raw = pcb.read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), "d306995aa8af2915ec273a1a34d3da432d4a729a11690b1ca40c8fad5f323e97")
        r = extract_geometry(raw)
        self.assertEqual(r["status"], "observed",r["unmodeled"])
        self.assertEqual((len(r["components"]),len(r["pads"]),r["counts"]["numberedEndpoints"]), (45,231,224))
        self.assertEqual(r["counts"]["componentSides"], {"F.Cu":39,"B.Cu":6})
        self.assertEqual(r["counts"]["shapes"], {"circle":56,"rect":120,"oval":55})
        duplicate = Counter((p["ref"],p["number"]) for p in r["pads"])
        self.assertEqual({key:n for key,n in duplicate.items() if n > 1}, {("J3","6"):6,("SW1","1"):2,("SW1","2"):2})
        expected = {("D2","2"):[146.183,102.5871],("U1","B3"):[150.33,112.914],("J5","3"):[147.326,102.8791]}
        self.assertEqual({(p["ref"],p["number"]):p["centerMm"] for p in r["pads"] if (p["ref"],p["number"]) in expected}, expected)


if __name__ == "__main__":
    unittest.main()
