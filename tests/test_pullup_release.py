"""Reference problems for the two-node high-impedance release estimate."""
from contextlib import redirect_stdout
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import json
import math
from pathlib import Path
import unittest


PATH = Path(__file__).resolve().parents[1] / ".agents/skills/place-interface-group/scripts/pullup_release.py"
SPEC = spec_from_file_location("pullup_release", PATH)
rc = module_from_spec(SPEC)
SPEC.loader.exec_module(rc)
POINT = dict(supply_v=3, low_v=.8, high_v=2, pull_ohm=47000, input_pf=4,
             series_ohm=220, remote_pf=12)


class ReleaseTest(unittest.TestCase):
    def test_exact_single_pole_and_units(self):
        for series, remote, tau in [(0, 0, 188), (220, 0, 188), (0, 12, 752)]:
            out = rc.estimate(**{**POINT, "series_ohm": series, "remote_pf": remote})
            self.assertAlmostEqual(out["rise_10_90_ns"], tau * math.log(9))
            self.assertAlmostEqual(out["high_crossing_ns"], tau * math.log(3))

    def test_two_poles_against_independent_matrix_exponential(self):
        # scipy.linalg.expm of the nodal capacitance equation and a bracketed root.
        for pf, far, high, rise in [(3.5, 12, 800.536228, 1605.172616),
                                    (4, 12, 826.347519, 1656.667198),
                                    (4, 62, 3409.129363, 6843.951884)]:
            out = rc.estimate(**{**POINT, "input_pf": pf, "remote_pf": far})
            self.assertAlmostEqual(out["high_crossing_ns"], high, places=5)
            self.assertAlmostEqual(out["rise_10_90_ns"], rise, places=5)
            self.assertAlmostEqual(out["mean_ns_per_v"],
                                   (out["high_crossing_ns"] - out["low_crossing_ns"]) / 1.2)

    def test_equal_time_constant_scaling(self):
        out = rc.estimate(**POINT)
        for scale in (.001, .01, 8, 100):
            changed = {**POINT, "pull_ohm": 47000 * scale, "series_ohm": 220 * scale}
            self.assertAlmostEqual(rc.estimate(**changed)["high_crossing_ns"] / scale,
                                   out["high_crossing_ns"])

    def test_boundaries_and_nonfinite_input(self):
        for key, bad in [("input_pf", 0), ("remote_pf", -1), ("series_ohm", -1),
                         ("pull_ohm", 0), ("high_v", 3), ("low_v", 0), ("high_v", .8),
                         ("input_pf", True), ("supply_v", 0)]:
            with self.assertRaises(ValueError):
                rc.estimate(**{**POINT, key: bad})
        for key in POINT:
            for bad in (math.inf, math.nan):
                with self.assertRaises(ValueError):
                    rc.estimate(**{**POINT, key: bad})

    def test_cli_reports_only_estimate_or_review(self):
        for pull, code in [(47000, 0), (0, 2), ("nan", 2), ("1e-320", 2)]:
            args = []
            for key, value in {**POINT, "pull_ohm": pull}.items():
                args.extend(["--" + key.replace("_", "-"), str(value)])
            buf = StringIO()
            with redirect_stdout(buf):
                self.assertEqual(rc.main(args), code)
            msg = json.loads(buf.getvalue())
            self.assertEqual(msg["status"], "review" if code else "estimate")
            self.assertIn("reason" if code else "inputs", msg)


if __name__ == "__main__":
    unittest.main()
