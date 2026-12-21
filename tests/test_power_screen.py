import importlib.util
import math
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / ".agents/skills/design-power-supply/scripts/buck_screen.py"
spec = importlib.util.spec_from_file_location("buck_screen", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class PowerScreen(unittest.TestCase):
    def run_corner(self, **changes):
        inputs = dict(port_v=5, limit_a=5, aux_a=0.1, series_mohm=0, efficiency=0.9, out_v=3.3,
                      load_w=15, output_mohm=0, l_uh=2.2, f_khz=600)
        return module.screen(**(inputs | changes))

    def test_both_series_losses_and_aux_branch(self):
        r = self.run_corner(series_mohm=32, output_mohm=5, limit_a=3)
        self.assertAlmostEqual(r["loadV"] * r["loadA"], 15)
        self.assertGreater(r["loadA"], 15 / 3.3)
        self.assertLess(r["portHeadroomA"], 0)
        self.assertAlmostEqual(5 * r["portTotalA"], 15 + r["inputSeriesLossW"]
                               + r["outputSeriesLossW"] + r["auxW"] + r["buckLossW"])
        self.assertAlmostEqual(r["buckInputA"] * r["buckInputV"], (15 + r["outputSeriesLossW"]) / 0.9)

    def test_zero_loss_path_and_inductor(self):
        r = self.run_corner()
        self.assertAlmostEqual(r["portTotalA"], 15 / 4.5 + 0.1)
        self.assertAlmostEqual(r["ripplePpA"], 1.7 * 0.66 / 1.32)
        self.assertAlmostEqual(r["inductorPeakA"], 15 / 3.3 + 0.425)
        self.assertAlmostEqual(r["inductorRmsA"] ** 2, (15 / 3.3) ** 2 + 0.85 ** 2 / 12)

    def test_invalid_or_inapplicable_cases(self):
        for change in [dict(port_v=3), dict(load_w=0.01), dict(series_mohm=500),
                       dict(output_mohm=200), dict(aux_a=-1), dict(port_v=math.inf),
                       dict(efficiency=90), dict(efficiency=0), dict(l_uh=0), dict(f_khz=math.nan)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.run_corner(**change)
