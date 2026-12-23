import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".agents/skills/place-interface-group/scripts/check_placement_delta.py"
spec = importlib.util.spec_from_file_location("placement_delta", SCRIPT)
delta = importlib.util.module_from_spec(spec)
spec.loader.exec_module(delta)


def encode(rows):
    return "|\n".join(json.dumps(k) + "||" + json.dumps(v) for k, v in rows)


def verify(a, b, preview, dst, digest=None):
    return delta.compare(a.encode(), b.encode(), preview, dst,
                         digest or hashlib.sha256(a.encode()).hexdigest())


def example(bottom=True):
    side = 2 if bottom else 1
    pose = {"x": 1, "y": -2, "angle": 0, "layerId": side, "locked": False}
    label = {"parentId": "a", "key": "Designator", "value": "X",
             "layerId": side + 2, "mirror": False, "locked": False,
             "x": 3, "y": -1, "angle": 180 if bottom else 0}
    source = [
        ({"type": "DOCHEAD"}, {"docType": "PCB", "uuid": "src"}),
        ({"type": "COMPONENT", "id": "a"}, pose),
        ({"type": "ATTR", "id": "ref"}, label),
        ({"type": "ATTR", "id": "hidden"}, dict(label, key="Device", x=None, y=None,
                                                  keyVisible=False, valueVisible=False)),
        ({"type": "COMPONENT", "id": "b"}, dict(pose, x=12, locked=True)),
        ({"type": "PAD_NET", "id": "endpoint"}, {"netName": "REF"}),
        ({"type": "LINE", "id": "wire"}, {"x": -10, "width": 4}),
        ({"type": "CANVAS", "id": "CANVAS"}, {"unit": "mil"}),
    ]
    after = copy.deepcopy(source)
    after[0][1]["uuid"] = "dst"
    after[1][1].update(x=10, y=20, angle=-90)
    after[2][1].update(x=11, y=18, angle=270 if bottom else -90)
    after[3][1]["angle"] = 270 if bottom else -90
    preview = {"boardId": "src", "previewId": "read",
               "moves": [{"id": "a", "from": {"x": 1, "y": -2, "rotation": 0},
                          "to": {"x": 10, "y": 20, "rotation": 270}}]}
    return source, after, preview


class PlacementAudit(unittest.TestCase):
    def test_both_faces_have_same_anchor_rotation_and_opposite_glyph_rotation(self):
        for bottom in [True, False]:
            a, b, p = example(bottom)
            b[1][0]["ticket"] = 125
            b[2][1]["x"] += 0.001
            r = verify(encode(a), encode(b[:1] + b[:0:-1]), p, "dst")
            self.assertEqual(r, dict(status="pose_only", records=7, moves=1, changed_components=1,
                                     changed_labels=2, top_labels=0 if bottom else 2,
                                     bottom_labels=2 if bottom else 0))

    def test_bad_pose_and_unexpected_edits_are_blocked(self):
        for row, key, value in [
            (0, "uuid", "src"), (0, "docType", "SCH_PAGE"),
            (1, "x", 10.003), (1, "angle", 0), (1, "locked", True),
            (1, "layerId", 1), (1, "x", True), (1, "y", float("inf")),
            (2, "angle", 90), (2, "x", 9), (2, "y", 22), (2, "value", "Y"),
            (2, "mirror", True), (2, "layerId", 3), (2, "parentId", "b"),
            (3, "angle", 90), (3, "x", 0), (3, "keyVisible", True),
            (4, "x", 20), (5, "netName", "GND"), (6, "width", 5),
        ]:
            with self.subTest(row=row, key=key, value=value):
                a, b, p = example()
                b[row][1][key] = value
                with self.assertRaises(ValueError):
                    verify(encode(a), encode(b), p, "dst")

    def test_neither_board_nor_plan_can_be_substituted(self):
        a, b, p = example()
        move = p["moves"][0]
        bad = [[], [move, move], [dict(move, id="missing")],
               [dict(move, to=dict(move["to"], x=1))],
               [dict(move, **{"from": dict(move["from"], y=0)})]]
        for moves in bad:
            with self.subTest(moves=moves), self.assertRaises(ValueError):
                verify(encode(a), encode(b), dict(p, moves=moves), "dst")
        for modified in [a, b[:-1], b + [b[1]], b + [b[0]]]:
            with self.assertRaises(ValueError):
                verify(encode(a), encode(modified), p, "dst")
        with self.assertRaises(ValueError):
            verify(encode(a), encode(a), p, "src")

    def test_preview_is_independent_and_baseline_is_anchored(self):
        a, b, p = example()
        with self.assertRaises(ValueError):
            verify(encode(a), encode(b), dict(p, state="partial", verified=False), "dst")
        digest = hashlib.sha256(encode(a).encode()).hexdigest()
        with self.assertRaises(ValueError):
            verify(encode(a[:5] + a[6:]), encode(b[:5] + b[6:]), p, "dst", digest)
        b[0][1]["other"] = True
        with self.assertRaises(ValueError):
            verify(encode(a), encode(b), p, "dst")
        a, b, p = example()
        with self.assertRaises(ValueError):
            verify(encode(a), encode(b[1:] + b[:1]), p, "dst")
        a[-1][1]["unit"] = b[-1][1]["unit"] = "mm"
        with self.assertRaises(ValueError):
            verify(encode(a), encode(b), p, "dst")

    def test_noop_and_boundaries(self):
        a, b, p = example()
        b[1][1]["x"] += 0.002
        b[2][1]["angle"] += 0.001
        verify(encode(a), encode(b), p, "dst")
        b[1][1]["x"] += 0.00001
        with self.assertRaises(ValueError):
            verify(encode(a), encode(b), p, "dst")
        p["moves"][0]["to"] = p["moves"][0]["from"]
        with self.assertRaises(ValueError):
            verify(encode(a), encode(b[:1] + a[1:]), p, "dst")

    def test_cli_rejects_duplicate_keys_and_suppresses_private_input(self):
        with tempfile.TemporaryDirectory() as temp:
            a, b, p = example()
            args = [Path(temp) / name for name in ("a", "b", "p")]
            for file, data in zip(args, (encode(a), encode(b), json.dumps(p))):
                file.write_text(data, encoding="utf-8")
            cmd = [sys.executable, "-O", str(SCRIPT), *args, "--copy-id", "dst",
                   "--source-sha256", hashlib.sha256(args[0].read_bytes()).hexdigest()]
            ok = subprocess.run(cmd, capture_output=True, check=True)
            self.assertEqual(json.loads(ok.stdout)["status"], "pose_only")
            args[2].write_text('{"private_name":0,"private_name":1}', encoding="utf-8")
            fail = subprocess.run(cmd, capture_output=True)
            self.assertEqual(fail.returncode, 1)
            self.assertEqual(json.loads(fail.stdout)["status"], "blocked")
            self.assertNotIn(b"private_name", fail.stdout + fail.stderr)
            self.assertNotIn(temp.encode(), fail.stdout + fail.stderr)


if __name__ == "__main__":
    unittest.main()
