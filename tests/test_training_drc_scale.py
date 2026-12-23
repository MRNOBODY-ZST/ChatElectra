"""Synthetic unit checks, no LCEDA installation or design files."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / ".agents/skills/drive-lceda-cli/scripts/check_drc_scale.py"
SPEC = importlib.util.spec_from_file_location("check_drc_scale", SCRIPT)
SCALE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SCALE)


def sample():
    # 20 mil long, 4 mil diameter track. Round hole r=3 mil, 10 mil off axis.
    line = dict(kind="line", start=dict(x=-10, y=0), end=dict(x=10, y=0), widthMil=4)
    track = dict(id="L", type="Line", layer=1, detail=line)
    hole = dict(id="H", kind="round-npth", centerMm=[0, .254], diameterMm=.1524)
    v = dict(ruleName="safeClearance", obj1="L", obj2="H", obj1Type="Track",
             obj2Type="Slot Region", layerIds=[1, 12], minDistance=.5, clearance=.8)
    return dict(unit="mil", boardId="fixture", copperLayerIds=[1, 2], track=track, hole=hole, ruleMil=8,
                drc=dict(boardId="fixture", violations=[v]))


class ScaleCheck(unittest.TestCase):
    def setUp(self):
        self.data = sample()
        self.v = self.data["drc"]["violations"][0]
        self.line = self.data["track"]["detail"]
        self.hole = self.data["hole"]

    def test_scale_from_rule_cross_checked_on_geometry(self):
        self.assertAlmostEqual(SCALE.gap_mil(self.line, self.hole), 5)
        for k in [1, 10, .0254, 2.5]:
            with self.subTest(k=k):
                self.v.update(minDistance=5/k, clearance=8/k)
                result = SCALE.compare(self.data)
                self.assertEqual(result["status"], "consistent-mil" if k == 1 else "scale-suspect")
                self.assertAlmostEqual(result["ruleMilPerRaw"], k)
                self.assertAlmostEqual(result["geometryMilPerRaw"], k)
                self.assertAlmostEqual(result["gapMm"], .127)
                self.assertEqual(result["minDistanceRaw"], 5/k)

    def test_distance_is_not_to_infinite_line(self):
        for x in (-16, 16):
            self.hole["centerMm"] = [x*.0254, 8*.0254]
            self.assertAlmostEqual(SCALE.compare(self.data)["gapMil"], 5)
        self.hole["centerMm"] = [-6*.0254, 8*.0254]
        self.line.update(start={"x": 0, "y": 0}, end={"x": 8, "y": 6})
        self.assertAlmostEqual(SCALE.compare(self.data)["gapMil"], 5)

    def test_reversed_native_object_order_and_unrelated_violation(self):
        self.v.update(obj1="H", obj2="L", obj1Type="Slot Region", obj2Type="Track", layerIds=[12, 1])
        self.data["drc"]["violations"].insert(0, {"ruleName": "Common"})
        self.assertEqual(SCALE.compare(self.data)["status"], "scale-suspect")

    def test_inconsistent_scale_is_not_an_inferred_correction(self):
        self.v["minDistance"] = .6
        self.assertEqual(SCALE.compare(self.data)["status"], "inconsistent")
        self.v["minDistance"] = .5001
        self.assertEqual(SCALE.compare(self.data)["status"], "scale-suspect")

    def test_reject_stale_wrong_unsupported_or_ambiguous_evidence(self):
        for obj, field, value in [
            (self.data, "unit", "mm"), (self.data["drc"], "boardId", "other"),
            (self.data, "copperLayerIds", [2]), (self.data["track"], "id", "other"),
            (self.v, "layerIds", [True, 12]), (self.v, "obj2Type", "Pad"),
            (self.hole, "kind", "slot"), (self.line, "kind", "arc"),
            (self.line, "end", self.line["start"]), (self.hole, "diameterMm", -1),
            (self.line, "widthMil", 0), (self.v, "minDistance", False),
            (self.hole, "centerMm", [0, 0]), (self.hole, "centerMm", [0, 1]),
            (self.data, "ruleMil", float("nan")), (self.v, "clearance", float("inf")),
            (self.v, "minDistance", 0), (self.data["drc"], "violations", []),
            (self.data["drc"], "violations", [self.v, self.v]),
        ]:
            with self.subTest(field=field, value=value):
                original, obj[field] = obj[field], value
                with self.assertRaises(ValueError):
                    SCALE.compare(self.data)
                obj[field] = original

    def test_cli_exit_codes_read_only(self):
        suspect = json.dumps(self.data)
        self.v.update(minDistance=5, clearance=8)
        with tempfile.TemporaryDirectory() as base:
            path = Path(base) / "one.json"
            for content, code in [(suspect, 1), (json.dumps(self.data), 0),
                                  ('{"a":1,"a":2}', 2), ("null", 2), ("?", 2)]:
                path.write_bytes(content.encode())
                proc = subprocess.run([sys.executable, "-B", str(SCRIPT), str(path)], capture_output=True)
                self.assertEqual(proc.returncode, code, proc.stderr)
                self.assertIn("status", json.loads(proc.stdout))
                self.assertEqual(path.read_bytes(), content.encode())


if __name__ == "__main__":
    unittest.main()
