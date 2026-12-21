"""Keep the Run02 readback, exported copper, and physical return paths in sync."""

import hashlib
import json
import unittest
from importlib.util import find_spec
from zipfile import ZipFile

from test_l3_run02 import FOLDER, HAS_GEOMETRY, PROJECT, table


def report(name):
    return json.loads((FOLDER / f"{name}.json").read_text(encoding="utf-8"))


class Run02Review(unittest.TestCase):
    def test_readback_covers_the_paired_board(self):
        check = report("check")
        snap = check["readback"]
        self.assertTrue(check["online"]["reopenedSameGeometry"])
        self.assertEqual(check["drc"]["boardId"], check["online"]["saved"]["boardId"])
        self.assertEqual(check["drc"]["state"], "passed")
        self.assertFalse(check["drc"]["truncated"])
        self.assertEqual(check["drc"]["totalCount"], 0)
        self.assertEqual(snap["linkedPours"], check["package"]["board"]["counts"]["pours"])
        nets = {n["Net"]: n for n in table("Nets.csv")}
        self.assertEqual(nets.keys(), snap["nets"].keys())
        for name, n in snap["nets"].items():
            self.assertEqual(n["ratlineCalculation"], "active")
            self.assertEqual(n["ratlinesTotal"], 0)
            self.assertEqual(n["geometryRead"], n["geometryTotal"])
            self.assertEqual(n["traces"]["vias"], int(nets[name]["Via_count"]))
            self.assertEqual(n["traces"]["lines"], int(nets[name]["Line_count"]))
            self.assertAlmostEqual(n["nativeLength"] * 0.0254, float(nets[name]["Track_mm"]), delta=2e-6)
        for name, digest in check["checksums"].items():
            self.assertEqual(hashlib.sha256((FOLDER / name).read_bytes()).hexdigest(), digest, name)
        self.assertFalse(check["physicalValidation"]["continuous15WVerified"])

    def test_copper_and_artwork_are_separate(self):
        copper = report("Copper")
        self.assertEqual(copper["board"], report("check")["package"]["board"])
        for status in ("exposed-cap", "covered"):
            self.assertEqual(copper["lineCounts"].get(status, 0), 0)
        self.assertFalse(copper["viaCheck"]["reviewIds"])
        self.assertEqual(copper["viaCheck"]["viaCount"], copper["board"]["counts"]["via"])
        with ZipFile(FOLDER / "DFM-review.zip") as patch, ZipFile(FOLDER / "Gerber.zip") as original:
            self.assertEqual(len(patch.namelist()), 2)
            self.assertEqual({name.rsplit(".", 1)[-1] for name in patch.namelist()}, {"GTO", "GTP"})
            for name in patch.namelist():
                self.assertNotEqual(patch.read(name), original.read(name))
        for layer in report("check")["cam"]["originalAndReview"].values():
            self.assertGreater(layer["originalMm2"], 0)
            self.assertEqual(layer["reviewMm2"], 0)

    @unittest.skipUnless(HAS_GEOMETRY and find_spec("gerbonara"), "requires gerbonara and shapely")
    def test_registered_gerber(self):
        from copper_audit import audit

        self.assertEqual(audit(PROJECT, FOLDER / "Gerber.zip"), report("Copper"))

    @unittest.skipUnless(HAS_GEOMETRY and find_spec("scipy"), "requires scipy and shapely")
    def test_ground_paths_on_refilled_copper(self):
        from ground_return import audit

        recorded = report("GroundPaths")
        pairs = [p["pins"] for p in recorded["paths"]]
        rerun = audit(PROJECT, pairs, grid=recorded["gridMil"], vertical=recorded["verticalTransitionMil"])
        self.assertEqual(rerun["board"], recorded["board"])
        for actual, expected in zip(rerun["paths"], recorded["paths"], strict=True):
            self.assertEqual(actual["status"], "estimated")
            self.assertAlmostEqual(actual["estimateMm"], expected["estimateMm"], places=4)
            if actual["pins"][0] in ("C1.1", "C2.1", "C3.1", "C5.1", "C12.1"):
                self.assertFalse(actual["transitions"])
                self.assertLess(actual["estimateMm"], 3.1)
