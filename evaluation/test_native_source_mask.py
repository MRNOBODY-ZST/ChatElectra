"""Independent geometry and byte-preservation checks for the native one-line mask."""
from io import BytesIO
import json
import unittest
from zipfile import ZipFile

from native_source_mask import choose_segment, compare_packages, pad_geometry, point_clearance


LAYER = ["LAYER", 1, "TOP", "Top Layer"]
PCB_PATH = "PCB/fixture.epcb"


def line(uid, net, a, b):
    return ["LINE", uid, 0, net, 1, *a, *b, 6, 0]


def chain(uid, net, x, y, length=30, reverse=False):
    a, b = (x, y), (x + length, y)
    return [line(uid + "-left", net, (x-4, y-4), a),
            line(uid, net, b if reverse else a, a if reverse else b),
            line(uid + "-right", net, b, (x + length + 4, y+4))]


def archive(files):
    data = BytesIO()
    with ZipFile(data, "w") as z:
        z.comment = b"fixture"
        for path, value in files.items():
            z.writestr(path, value)
    return data.getvalue()


class NativeSourceMask(unittest.TestCase):
    def test_bottom_rotation_mirrors_local_pad_and_rect_corners_before_placement(self):
        component = ["COMPONENT", "c1", 0, 2, 100, 200, 90]
        pad = ["PAD", "p1", 0, "", 1, "1", 4, 7, 90, None, ["RECT", 8, 2, 0], []]
        actual = pad_geometry(pad, component)
        self.assertEqual(actual["layer"], 2)
        self.assertAlmostEqual(actual["center"][0], 107)
        self.assertAlmostEqual(actual["center"][1], 204)
        # Absolute board coordinates check the combined pin rotation, flip and placement.
        corners = {(round(x, 7), round(y, 7)) for x, y in actual["polygon"]}
        self.assertEqual(corners, {(103, 203), (103, 205), (111, 203), (111, 205)})
        self.assertEqual(point_clearance((110, 204), actual), 0)
        self.assertAlmostEqual(point_clearance((107, 208), actual), 3)

    def test_only_applicable_pad_layers_and_touching_end_caps_exclude_segment(self):
        rows = [LAYER, *chain("gap", "SIG", 0, 0)]
        for layer, y, expected in ((2, 5, 1), (1, 5, 0), (12, 5, 0), (12, 5.001, 1)):
            with self.subTest(layer=layer, center_y=y):
                pad = ["PAD", "pad", 0, "", layer, "1", 0, y, 0, None, ["ELLIPSE", 4, 4], []]
                selected, count = choose_segment(rows, [pad_geometry(pad)], {"SIG"})
                self.assertEqual(count, expected)
                self.assertEqual(selected[1] if selected else None, "gap" if expected else None)
        # Via radius 2 and copper end-cap radius 3 touch exactly at center distance 5.
        for x, expected in ((35, 0), (35.001, 1)):
            with self.subTest(via_x=x):
                via = ["VIA", "v", 0, "GND", "", x, 0, 2, 4]
                _, count = choose_segment([*rows, via], [], {"SIG"})
                self.assertEqual(count, expected)

    def test_equal_length_order_is_independent_of_input_and_endpoint_direction(self):
        # Geometry at the smaller coordinate has the later ID. Net comparison still comes first.
        rows = [*chain("early-id", "A", 80, 0), *chain("later-id", "A", 10, 0, reverse=True),
                *chain("a-first-id", "B", -100, 0)]
        for edges in (rows, list(reversed(rows))):
            selected, count = choose_segment([LAYER, *edges], [], ["B", "A"])
            self.assertEqual((selected[1], count), ("later-id", 3))

    def test_no_eligible_segment_if_a_retained_join_is_missing_or_width_differs(self):
        rows = chain("gap", "SIG", 0, 0)
        self.assertEqual(choose_segment([LAYER, *rows[:2]], [], ["SIG"]), (None, 0))
        rows[-1][9] = 7
        self.assertEqual(choose_segment([LAYER, *rows], [], ["SIG"]), (None, 0))

    def test_coincident_segment_or_zero_length_stubs_do_not_supply_two_real_neighbors(self):
        center = line("gap", "SIG", (0, 0), (30, 0))
        reverse = line("same-copper", "SIG", (30, 0), (0, 0))
        self.assertEqual(choose_segment([LAYER, center, reverse], [], ["SIG"]), (None, 0))
        for stub in (line("same-point", "SIG", (30, 0), (30, 0)),
                     line("other-layer", "SIG", (30, 0), (31, 1))):
            if stub[1] == "other-layer":
                stub[4] = 2
            with self.subTest(stub=stub[1]):
                left = line("left", "SIG", (-2, -2), (0, 0))
                layers = [LAYER, ["LAYER", 2, "BOTTOM", "Bottom Layer"]]
                self.assertEqual(choose_segment([*layers, left, center, stub], [], ["SIG"]), (None, 0))

    def test_archive_proof_requires_exact_other_bytes_including_pcb_json_whitespace(self):
        target = line("delete-me", "SIG", (0, 0), (30, 0))
        header = b'["DOCTYPE", "PCB", "1.8"]\r\n'
        kept = b'["NET",  "SIG"]\n'
        source = {PCB_PATH: header + json.dumps(target).encode() + b"\r\n" + kept,
                  "project.json": b'{"fixture":true}\n', "blob.bin": b"\x00\x01\xff"}
        masked = {**source, PCB_PATH: header + kept}
        reference = archive(source)
        result = compare_packages(reference, archive(masked), PCB_PATH, target)
        self.assertEqual((result["removedPcbRecords"], result["unchangedMembers"]), (1, 2))
        for changed in ({**masked, "blob.bin": b"\x00\x02\xff"},
                        {**masked, "project.json": b'{"fixture": true}\n'},
                        {**masked, PCB_PATH: header + b'["NET","SIG"]\n'},
                        {**masked, PCB_PATH: (header + kept).replace(b"\r\n", b"\n")}):
            with self.subTest(changed=next(k for k in changed if changed[k] != masked[k])):
                with self.assertRaises(ValueError):
                    compare_packages(reference, archive(changed), PCB_PATH, target)
