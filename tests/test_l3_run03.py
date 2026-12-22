"""Exercise Run03 with the same schematic, land and route checks as Run02."""

import hashlib
import json
import unittest

import test_l3_run02 as prior


class Run03(prior.Run02):
    name = "L3-STM32F411-Run03"
    folder = prior.RESULTS / name
    project = folder / (name + ".epro")
    previous, revisions = prior.FOLDER, ("Run02", "Run03")
    changed_positions = 0
    side_counts = {"Top": 51, "Bottom": 18}
    sink_side = "Top"
    land_count = 290

    def report(self, key):
        return json.loads((self.folder / f"{key}.json").read_text(encoding="utf-8"))

    def test_application_and_edge_headers(self):
        for ref in ("R7", "R8", "R9", "R10", "R11"):
            self.assertEqual(self.bom[ref]["Side"], "Bottom")
        for ref, value, net in (
            ("C18", "330pF", "CC1"), ("C19", "330pF", "CC2"),
            ("C20", "4.7uF", "VBUS"), ("C21", "22uF", "PD_5V"),
            ("C37", "22uF", "PD_5V"), ("C38", "10uF", "PD_5V"),
            *((f"C{i}", "10nF", "VBUS") for i in range(33, 37)),
        ):
            self.assertEqual(self.bom[ref]["Value"], value)
            self.assertEqual(self.pads[ref + ".1"]["Net"], net)
            self.assertEqual(self.pads[ref + ".2"]["Net"], "GND")
        for ref in ("C18", "C19", "C20", "C21", "C37"):
            self.assertEqual(self.bom[ref]["Side"], "Top")
        self.assertEqual(self.bom["C38"]["Side"], "Bottom")
        for ref, part in (("Y1", "C889706"), ("Y2", "C5136974")):
            self.assertEqual(self.bom[ref]["LCSC"], part)
        for ref in ("J3", "J4"):
            self.assertEqual(float(self.bom[ref]["X_mm"]), 47.879)

    def test_readback_and_power_arrays(self):
        check = self.report("check")
        self.assertTrue(check["online"]["reopenedSameGeometry"])
        self.assertEqual(check["drc"]["state"], "passed")
        self.assertEqual(check["drc"]["totalCount"], 0)
        nets = check["nets"]
        self.assertEqual(set(nets), {r[1] for r in self.pcb if r[0] == "NET"})
        for net, row in nets.items():
            self.assertEqual(row["ratlineCalculation"], "active", net)
            self.assertEqual(row["ratlinesRead"], row["ratlinesTotal"])
            self.assertEqual(row["ratlinesTotal"], 0, net)
            self.assertEqual(row["geometryRead"], row["geometryTotal"])
        audit = self.report("Copper")
        self.assertEqual(audit["board"]["sha256"], hashlib.sha256(self.project.read_bytes()).hexdigest())
        vias = audit["viaCheck"]
        gerber = self.folder / "Gerber.zip"
        self.assertEqual(vias["gerberSha256"], hashlib.sha256(gerber.read_bytes()).hexdigest())
        self.assertFalse(vias["reviewIds"])
        for net, xs, ys in (
            ("VBUS", (497, 522), (808, 833, 858)),
            ("VBUS", range(692, 797, 26), (790, 816, 842)),
            ("PD_5V", range(663, 760, 24), (566, 590, 614)),
        ):
            attached = {
                tuple(v["centerMil"]) for v in vias["vias"]
                if v["net"] == net and min(v["topPercent"], v["bottomPercent"]) > 0
            }
            self.assertTrue({(x, y) for x in xs for y in ys} <= attached)
        for status in ("exposed-cap", "covered"):
            self.assertFalse(audit["lineCounts"].get(status))

    @unittest.skipUnless(prior.HAS_GEOMETRY, "requires shapely for pin paths")
    def test_cc_and_clock_reference(self):
        pairs = [("U3.28", "C18.1"), ("U3.29", "C19.1")]
        paths = self.report("PinPaths")["projectedPairs"]
        self.assertEqual({p["net"] for p in paths},
                         {"USB_DP", "USB_DM", "LSE_IN", "LSE_OUT", "HSE_IN", "HSE_OUT"})
        actual = prior.audit(self.project, pairs=pairs, projects=[p["pins"] for p in paths])
        for p in actual["pairs"]:
            self.assertEqual(p["status"], "measured")
            self.assertLess(p["lineMm"], 1.7)
            self.assertFalse(p["vias"])
        for p in actual["projectedPairs"]:
            self.assertEqual(p["projection"]["status"], "inside")

    def test_bypass_return_and_readback(self):
        board = self.report("Copper")["board"]
        for key in ("GroundPaths", "RouteAudit", "PinPaths"):
            self.assertEqual(self.report(key)["board"], board, key)
        paths = {tuple(p["pins"]): p for p in self.report("GroundPaths")["paths"]}
        for i in range(33, 37):
            path = paths[f"C{i}.2", "U3.39"]
            self.assertEqual(path["status"], "estimated")
            self.assertLess(path["estimateMm"], 10)
        check = self.report("check")
        markers = {f"{ref}.{pin}" for ref, pin, *_ in check["schematic"]["nativeNoConnect"]}
        self.assertEqual(markers, {k for k, p in self.pads.items() if not p["Net"]})
        self.assertEqual(check["readback"]["linkedPours"], board["counts"]["pours"])
        self.assertEqual(check["readback"]["checkedPads"], len(self.pads))
        self.assertTrue(check["package"]["nativePcbBytesUnchanged"])
        for field in ("opens", "shorts", "unmatched"):
            self.assertFalse(check["metal"][field])
