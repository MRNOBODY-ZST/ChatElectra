"""Power-off screening boundaries, independent of vendor or board."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest


SCRIPT = (Path(__file__).resolve().parents[1] /
          ".agents/skills/design-power-supply/scripts/discharge_screen.py")
spec = importlib.util.spec_from_file_location("discharge_screen", SCRIPT)
screen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(screen)
DEFAULTS = dict(vin_v=5, vout_v=3, cin_uf=10, cout_uf=20,
                input_ma=20, output_ma=20, delta_v=0.25,
                input_floor_v=0, output_floor_v=0)


def run(**updates):
    return screen.discharge(**(DEFAULTS | updates))


class DischargeScreen(unittest.TestCase):
    def test_two_drains_match_charge_removed(self):
        result = run()
        self.assertEqual(result["result"], "within-window")
        self.assertEqual(result["event"], dict(time_us=2250, vin_v=0.5, vout_v=0.75))
        self.assertEqual(result["valid_until_us"], 2500)

    def test_input_load_expires_before_crossing(self):
        result = run(input_floor_v=4)
        self.assertEqual(result["valid_until_us"], 500)
        self.assertEqual(result["result"], "floor-first")
        self.assertIsNone(result["event"])

    def test_output_load_expires_first(self):
        r = run(output_floor_v=2.75)
        self.assertEqual(r["result"], "floor-first")
        self.assertEqual(r["valid_until_us"], 250)
        self.assertIsNone(r["event"])

    def test_exact_floor_not_dropped_or_extrapolated(self):
        for item in (dict(input_floor_v=0.5), dict(output_floor_v=0.75),
                     dict(input_floor_v=0.5, output_floor_v=0.75)):
            r = run(**item)
            self.assertEqual(r["result"], "at-floor")
            self.assertEqual(r["valid_until_us"], r["event"]["time_us"])

    def test_same_numeric_scale_near_miss(self):
        self.assertEqual(run(input_floor_v=0.5000000000001)["result"], "floor-first")
        self.assertEqual(run(input_floor_v=0.4999999999999)["result"], "within-window")
        self.assertEqual(run(vin_v=2.7, vout_v=2.999999999999995,
                             delta_v=0.3)["result"], "within-window")

    def test_crossing_at_start_has_priority(self):
        for start in (3, 3.2):
            r = run(vin_v=2.7, vout_v=start, delta_v=0.3, input_ma=0)
            self.assertEqual(r["result"], "at-or-above-at-start")
            self.assertEqual(r["event"]["time_us"], 0)

    def test_both_flat_or_gap_widens(self):
        for cin, cout in ((0, 0), (0, 100), (100, 200), (100, 201)):
            r = run(input_ma=cin, output_ma=cout)
            self.assertEqual(r["result"], "nonclosing")
            self.assertIsNone(r["event"])
            self.assertEqual(r["valid_until_us"] is None, not (cin or cout))

    def test_quiescent_output_and_zero_delta(self):
        r = run(output_ma=0, delta_v=0)
        self.assertEqual(r["event"], dict(time_us=1000, vin_v=3, vout_v=3))
        self.assertIsNone(r["floor_times_us"]["output"])

    def test_no_unphysical_negative_rail(self):
        for args in (dict(delta_v=1), dict(input_floor_v=5)):
            self.assertIsNone(run(**args)["event"])

    def test_reject_missing_physics(self):
        for key in DEFAULTS:
            for bad in (-1, True, float("inf"), float("nan"), "4", None):
                with self.assertRaises(ValueError):
                    run(**{key: bad})
        for item in (dict(cin_uf=0), dict(cout_uf=0), dict(vout_v=0),
                     dict(vin_v=0), dict(output_floor_v=4), dict(input_floor_v=6),
                     dict(cin_uf=1e-320)):
            with self.assertRaises(ValueError):
                run(**item)

    def test_cli_requires_floors(self):
        args = [sys.executable, "-B", str(SCRIPT)]
        for key, value in DEFAULTS.items():
            args += ["--" + key.replace("_", "-"), str(value)]
        out = subprocess.run(args, capture_output=True, check=True)
        self.assertEqual(json.loads(out.stdout), run())
        for wrong in (args[:-2], args[:-1]+["nan"], args[:-1]+["4"]):
            p = subprocess.run(wrong, capture_output=True)
            self.assertEqual(p.returncode, 2)
            self.assertEqual(p.stdout, b"")
            self.assertNotIn(b"Traceback", p.stderr)


if __name__ == "__main__":
    unittest.main()
