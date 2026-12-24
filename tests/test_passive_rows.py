"""Synthetic placement groups in mil, independent of user design files."""
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = (Path(__file__).resolve().parents[1] /
          ".agents/skills/place-interface-group/scripts/passive_rows.py")
SPEC = importlib.util.spec_from_file_location("passive_rows", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def part(ref, a, b):
    return {"ref": ref, "id": ref + "-id",
            "pins": [dict(number=str(n), net=net, x=x, y=y)
                     for n, (net, x, y) in enumerate((a, b), 1)]}


def fixture():
    snap = {"unit": "mil", "axes": {"positiveX": "right", "positiveY": "up"},
            "boardId": "test", "components": [
                part("R1", ("V", 0, -75), ("A", 0, -25)),
                part("R2", ("V", 100, -75), ("B", 100, -25)),
                part("J", ("A", 0, 0), ("B", 100, 0))]}
    plan = {"boardId": "test", "rows": [{"name": "pull", "axis": "x", "pairs": [
        ["R2", "2", "J", "2", "B"], ["R1", "2", "J", "1", "A"]]}]}
    return snap, plan


class PassiveRows(unittest.TestCase):
    def test_pitch_target_order_and_units(self):
        row = MODULE.measure(*fixture())["rows"][0]
        self.assertEqual(row["members"][0]["pair"][0], "R1")
        self.assertEqual(row["steps"], [{"targetPitch": 2.54, "controlledPitch": 2.54,
                                        "pitchDifference": 0}])
        self.assertEqual(row["members"][1]["normalOffset"], -.635)
        self.assertEqual(row["members"][0]["oppositeMinusControlled"], 1.27)

    def test_flip_preserves_body_and_exchanges_endpoint(self):
        snap, plan = fixture()
        a, b = snap["components"][0]["pins"]
        a["y"], b["y"] = b["y"], a["y"]
        row = MODULE.measure(snap, plan)["rows"][0]
        self.assertEqual(row["controlledNormalSpan"], 1.27)
        self.assertEqual(row["maxAbsAlongOffset"], 0)
        self.assertLess(row["members"][0]["oppositeMinusControlled"], 0)

    def test_reversed_order_not_hidden_by_sorting(self):
        snap, plan = fixture()
        for component in snap["components"][:2]:
            for pin in component["pins"]:
                pin["x"] = 100 - pin["x"]
        result = MODULE.measure(snap, plan)["rows"][0]
        self.assertEqual(result["steps"][0]["controlledPitch"], -2.54)
        self.assertEqual(result["steps"][0]["pitchDifference"], -5.08)

    def test_vertical_row_and_non_uniform_spacing(self):
        snap, plan = fixture()
        for component in snap["components"]:
            for pin in component["pins"]:
                pin["x"], pin["y"] = pin["y"], pin["x"]
        snap["components"][1]["pins"][1]["y"] += 10
        plan["rows"][0]["axis"] = "y"
        row = MODULE.measure(snap, plan)["rows"][0]
        self.assertEqual(row["maxAbsAlongOffset"], .254)
        self.assertEqual(row["steps"][0]["pitchDifference"], .254)

    def test_bad_binding_units_net_and_ambiguous_inputs(self):
        s, p = fixture()
        for obj, key, invalid in [(s, "boardId", "other"), (s, "unit", "mm"),
                                  (s["axes"], "positiveY", "down"),
                                  (s["components"][0], "ref", "R2"),
                                  (s["components"][0], "id", "R2-id"),
                                  (s["components"][0]["pins"][1], "number", "1"),
                                  (s["components"][0]["pins"][1], "net", ""),
                                  (s["components"][0]["pins"][1], "net", "B"),
                                  (s["components"][0]["pins"][0], "net", "A"),
                                  (s["components"][0]["pins"][0], "x", True),
                                  (s["components"][0]["pins"][0], "x", float("nan")),
                                  (p["rows"][0], "axis", "y")]:
            with self.subTest(key=key, value=invalid):
                prior = obj[key]
                obj[key] = invalid
                with self.assertRaises(ValueError):
                    MODULE.measure(s, p)
                obj[key] = prior

    def test_duplicate_plan_input(self):
        s, p = fixture()
        p["rows"].append(copy.deepcopy(p["rows"][0]))
        with self.assertRaises(ValueError):
            MODULE.measure(s, p)
        p["rows"].pop()
        pairs = p["rows"][0]["pairs"]
        pairs[1] = pairs[0]
        with self.assertRaises(ValueError):
            MODULE.measure(s, p)

    def test_cli_does_not_treat_missing_pad_as_pass(self):
        snap, plan = fixture()
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "source.json", Path(tmp) / "plan.json"
            a.write_text(json.dumps(snap), encoding="utf-8-sig")
            for expected in (0, 2, 2):
                b.write_text(json.dumps(plan), encoding="utf-8")
                result = subprocess.run([sys.executable, SCRIPT, a, b], capture_output=True)
                self.assertEqual(result.returncode, expected)
                self.assertEqual(json.loads(result.stdout)["status"], "blocked" if expected else "measured")
                if expected:
                    a.write_text('{"unit":"mil","unit":"mm"}', encoding="utf-8")
                plan["rows"][0]["pairs"][0][1] = "99"
