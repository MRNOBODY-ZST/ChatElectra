from copy import deepcopy
from pathlib import Path
import unittest

from gerber_rect_pad import pad_clearance, rectangular_flashes


FOLDER = Path(__file__).parent / "native-holdout/gap-pour-3/captures/2898928321aa49c4872df9766ebdf63b"
GAP = {"net": "KEY1", "start": [65, 60], "end": [138.9815, 60], "widthMil": 5}
# LCEDA reports pad dimensions at 0.1 mil while retaining the rotated envelope.
C3_PAD = {
    "id": "e36e7", "type": "ComponentPad", "net": "3V3", "layer": 2,
    "bbox": {"left": 132.99853425585147, "right": 152.27497221777793,
             "bottom": 32.99853425585148, "top": 52.27497221777796},
    "detail": {"kind": "pad", "center": {"x": 142.6, "y": 42.6}, "rotation": 45,
               "shape": ["RECT", 14.5, 12.8, 0], "hole": None},
}


class RectPad(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lines = (FOLDER / "bottom-full.gbl").read_text("ascii").splitlines()
        cls.flashes = rectangular_flashes(cls.lines)

    def test_registered_rotated_capacitor_pad(self):
        result = pad_clearance(C3_PAD, self.flashes, GAP, 6)
        self.assertEqual(result["clearanceLowerNm"], 158202)
        self.assertEqual(result["angleDeg"], 45)
        self.assertEqual(self.lines[result["flashLine"] - 1], "G01X362297Y108297D03*")
        self.assertIsNone(pad_clearance(C3_PAD, self.flashes, GAP, 6.3))
        for segment in [dict(GAP, end=[142.6, 42.6]), dict(GAP, widthMil=20)]:
            self.assertIsNone(pad_clearance(C3_PAD, self.flashes, segment, 6))

    def test_wrong_owner_shape_layer_or_registration_stays_an_obstacle(self):
        for section, field, value in [
            (None, "net", "KEY1"), (None, "layer", 12), ("bbox", "left", 132.99),
            ("detail", "rotation", 135), ("detail", "hole", 1), ("detail", "shape", ["RECT", 14.5, 12.8, 5]),
            ("detail", "center", {"x": 144, "y": 42.6}),
        ]:
            with self.subTest(field=field):
                item = deepcopy(C3_PAD)
                (item if section is None else item[section])[field] = value
                self.assertIsNone(pad_clearance(item, self.flashes, GAP, 6))

    def test_duplicate_flash_conflicting_net_attribute_and_unknown_pad_block(self):
        i = self.lines.index("G01X362297Y108297D03*")
        for inserted in [
            [self.lines[i]], ["G04 #@! TO.N,OTHER*", "G04 #@! TO.C,C3*"], ["G01X10Y30D01*"],
        ]:
            flashes = rectangular_flashes(self.lines[:i] + inserted + self.lines[i:])
            self.assertIsNone(pad_clearance(C3_PAD, flashes, GAP, 6))


if __name__ == "__main__":
    unittest.main()
