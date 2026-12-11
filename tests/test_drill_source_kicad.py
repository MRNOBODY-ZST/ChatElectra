"""Verify physical drill coordinates and fail-closed coverage of the legacy KiCad reader."""
from hashlib import sha256
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evaluation"))
from drill_source_kicad import extract_holes


def board(*records):
    body = "\n".join(records)
    return f"(kicad_pcb (version 20171130) (setup (aux_axis_origin 8.2 9.6)) {body})".encode()


def footprint(ref, side, at, *pads):
    return f"(module demo (layer {side}) (at {at}) (fp_text reference {ref}) {' '.join(pads)})"


def pad(number, role, at, drill):
    return f'(pad "{number}" {role} oval (at {at}) (size 2 3) (layers *.Cu *.Mask) (drill {drill}))'


class LegacyDrills(unittest.TestCase):
    def test_round_and_slot_rotation_on_both_board_faces(self):
        pads = [pad("1", "thru_hole", "2 -3 90", "oval .6 1.2"),
                pad("", "np_thru_hole", "4 2 0", ".7"), pad("1", "thru_hole", "-2 -3 0", "oval 1.5 .3")]
        for side in ("F.Cu", "B.Cu"):
            with self.subTest(side=side):
                report = extract_holes(board(footprint("J1", side, "50 60 90", *pads)))
                self.assertEqual(report["status"], "observed", report["unmodeled"])
                slot, hole, horizontal = report["rows"]
                self.assertEqual([slot["pointMm"], slot["endMm"], slot["diameterMm"]],
                                 [[46.7,58], [47.3,58], .6])
                self.assertEqual((hole["pointMm"], hole["plating"]), ([52,56], "NPTH"))
                self.assertEqual([horizontal["pointMm"], horizontal["endMm"], horizontal["boardSide"]],
                                 [[46.4,62], [47.6,62], side])
                self.assertEqual(len({r["id"] for r in report["rows"]}), 3)
                self.assertEqual(report["auxOriginMm"], [8.2, 9.6])

    def test_oblique_land_unshifted_via_and_duplicate_physical_holes(self):
        via = "(via (at 1 2) (size .9) (drill .35) (layers F.Cu B.Cu))"
        flange = footprint("J2", "B.Cu", "30 20 45", pad("0", "np_thru_hole", "2 2 45", "oval 2 1"))
        report = extract_holes(board(via, via, flange))
        self.assertEqual(report["status"], "observed")
        self.assertEqual([r["pointMm"] for r in report["rows"][:2]], [[1,2],[1,2]])
        self.assertEqual(report["counts"], {"total": 3, "vias": 2, "padHoles": 1, "slots": 1, "PTH": 2, "NPTH": 1})
        slot = report["rows"][2]
        self.assertEqual((slot["pointMm"], slot["endMm"]), ([32.474874,20.353553], [33.181981,19.646447]))

    def test_malformed_or_unmodeled_geometry_returns_no_accepted_rows(self):
        good = footprint("R", "F.Cu", "0 0", pad("1", "thru_hole", "0 0", ".4"))
        invalid = ["(via (at 0 0) (layers F.Cu B.Cu))",
                   "(via blind (at 0 0) (drill 1) (layers F.Cu In1.Cu))", "(misc (drill .4))",
                   "(footprint modern (layer F.Cu))",
                   footprint("X", "F.Cu", "1 2", pad("0", "thru_hole", "0 0", "oval 1 -2")),
                   footprint("X", "F.Cu", "1 NaN", pad("1", "thru_hole", "0 0", ".5")),
                   footprint("X", "B.Cu", "1 2", pad("0", "np_thru_hole", "0 0", ".5 (offset .1 0)")),
                   footprint("X", "F.Cu", "1 2", pad("1", "smd", "0 0", ".5")),
                   footprint("R", "F.Cu", "0 0", pad("1", "thru_hole", "0 0", ".4"))]
        for record in invalid:
            with self.subTest(record=record):
                report = extract_holes(board(good, record))
                self.assertEqual(report["status"], "unsupported")
                self.assertTrue(report["unmodeled"])
                self.assertEqual(report["rows"], [])

    def test_frozen_esp32_poe_revision_d(self):
        root = Path(os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home()/".cache")
        src = root / "ChatElectra" / "holdout-v1" / "esp32-poe.kicad_pcb"
        if not src.is_file():
            self.skipTest("frozen ESP32-PoE board unavailable locally")
        raw = src.read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), "d20560f0fe9dc740e36e2766c746b77a24b763d13da69d43fd8aeac7f7f0bea6")
        report = extract_holes(raw)
        self.assertEqual(report["status"], "observed", report["unmodeled"])
        self.assertEqual(report["counts"], {"total": 309, "vias": 234, "padHoles": 75, "slots": 6, "PTH": 299, "NPTH": 10})
        self.assertEqual(report["auxOriginMm"], [90.15,170.15])
        self.assertEqual(len({r["id"] for r in report["rows"]}), 309)
        self.assertEqual({r["ref"] for r in report["rows"] if "endMm" in r}, {"LAN_CON1", "USB-UART1"})
        self.assertEqual({r["ref"] for r in report["rows"] if r.get("boardSide") == "B.Cu"}, {"U8", "U4", "EXT1", "EXT2"})


if __name__ == "__main__":
    unittest.main()
