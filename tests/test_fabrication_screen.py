"""Physical edge cases and the actual paired L3 board, without editing the EDA."""

import importlib.util
import json
import subprocess
import sys
import unittest
from collections import Counter
from pathlib import Path

from test_pcb_geometry import HAS_GEOMETRY, RESULTS, ROOT

SCRIPT = ROOT / ".agents/skills/plan-pcb-fabrication/scripts/screen.py"

if HAS_GEOMETRY:
    from pcb_geometry import Board, Item, Point, box

    spec = importlib.util.spec_from_file_location("fabrication_screen", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)


def report(items, width=100, height=10):
    outline = box(0, 0, width / module.MM, height / module.MM)
    return module.screen(Board("test.epcb", "", items, outline, None, set(), [], {}, {}))


@unittest.skipUnless(HAS_GEOMETRY, "requires shapely 2")
class FabricationScreen(unittest.TestCase):
    def test_smd_drill_edge_vs_annulus_on_both_faces(self):
        data = report([
            Item("v", "via", "GND", 0, Point(20, 20), 10, drill=12),
            Item("top", "pad", "GND", 1, box(26, 15, 40, 25)),
            Item("bottom", "pad", "GND", 2, Point(32, 20), 5),
            Item("other", "pad", "VCC", 2, Point(20, 20), 12),
            Item("pth", "pad", "GND", 0, Point(20, 20), 12),
            Item("outside", "pad", "GND", 1, Point(36, 20), 5),
        ])
        hits = {hit["pad"]: hit for hit in data["drillTouchesSmd"]}
        self.assertEqual(set(hits), {"top", "other"})
        self.assertFalse(hits["top"]["centerOnPad"])
        self.assertTrue(hits["other"]["centerOnPad"])
        ring, = data["annulusOnlyTouchesSmd"]
        self.assertEqual(ring["pad"], "bottom")
        self.assertAlmostEqual(ring["drillClearanceMm"], 0.0254)

    def test_boundaries_and_pair_count(self):
        def via(name, x, hole, outer):
            return Item(name, "via", "GND", 0, Point(x / module.MM, 20),
                        outer / (2 * module.MM), drill=hole / module.MM)

        data = report([via("a", 1, 0.30, 0.40), via("b", 1.45, 0.20, 0.35),
                       via("c", 1.84, 0.20, 0.29)])
        self.assertFalse(data["shortSideBelow10OrLongSideAbove100"])
        self.assertTrue(report([], height=9.99)["shortSideBelow10OrLongSideAbove100"])
        self.assertTrue(report([], width=100.01)["shortSideBelow10OrLongSideAbove100"])
        self.assertEqual(data["checkSmallHolePrice"], ["b", "c"])
        self.assertEqual(data["viaDiameterDifferenceBelow0_10mm"], ["c"])
        self.assertEqual(data["viaEdgeGapBelow0_20mm"], [{"ids": ["b", "c"], "gapMm": 0.19}])

    def test_run04(self):
        name = "L3-STM32F411-Run04"
        project = RESULTS / name / (name + ".epro")
        data = json.loads(subprocess.check_output([sys.executable, str(SCRIPT), str(project)]))
        self.assertFalse(data["board"]["unmodeled"])
        self.assertEqual(data["outlineMm"], [49.53, 31.242])
        self.assertEqual(data["vias"], [
            {"count": 104, "drillMm": 0.3048, "outerMm": 0.508, "ringMm": 0.1016}
        ])
        self.assertFalse(data["checkSmallHolePrice"])
        self.assertEqual(Counter(h["pad"] for h in data["drillTouchesSmd"]),
                         {"U3.39": 5, "U3.40": 3})
