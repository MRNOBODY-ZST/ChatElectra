"""Check the two-layer Run05 archive against the Run04 circuit and the saved copper."""

import hashlib
import unittest
from zipfile import ZipFile

import test_l3_run02 as base
import test_l3_run04 as prior


class Run05(prior.Run04):
    name = "L3-STM32F411-Run05"
    folder = base.RESULTS / name
    project = folder / (name + ".epro")
    previous, revisions = prior.Run04.folder, ("Run04", "Run05")

    def test_header_migration(self):
        src, dst = self.revisions
        # Pin includes the physical pad suffix for split lands. PinNumber alone does not.
        old = {r["Ref"] + "." + r["Pin"]: r for r in base.table("Pins.csv", self.previous)}
        self.assertEqual(old.keys(), self.pads.keys())
        for key, pad in self.pads.items():
            for field in ("PinNumber", "PinName", "Net", "Layer"):
                self.assertEqual(pad[field], old[key][field], (key, field))
        header = base.table("Pinout.csv", self.folder)
        self.assertEqual(len(header), 43)
        self.assertEqual({r["Ref"] + "." + r["Pin"] for r in header},
                         {k for k in old if k.startswith("J")})
        for row in header:
            key = row["Ref"] + "." + row["Pin"]
            for rev in (src, dst):
                self.assertEqual(row[f"{rev}_Net"], old[key]["Net"], key)
            for axis in ("X_mil", "Y_mil"):
                self.assertEqual(row[axis], self.pads[key][axis], key)
                self.assertEqual(row[axis], old[key][axis], key)

    def test_unchanged_parts(self):
        old = {r["Ref"]: r for r in base.table("BOM.csv", self.previous)}
        self.assertEqual(old.keys(), self.bom.keys())
        for ref, part in self.bom.items():
            self.assertEqual(part["Run04_MPN"], old[ref]["MPN"], ref)
            for field in ("MPN", "LCSC", "Footprint", "Value", "Side"):
                self.assertEqual(part[field], old[ref][field], (ref, field))

    def test_active_rules_and_solid_pours(self):
        # LCEDA PCB 1.8 stores dimensions in mil even in mm display mode.
        rules = {(r[1], r[2]): r[4] for r in self.pcb if r[0] == "RULE" and r[3] == 1}
        self.assertEqual(rules["3", "copperThickness1oz"][1:3], [4, 10])
        spacing = rules["1", "copperThickness1oz"][1]
        self.assertEqual([spacing[i][0] for i in range(4)], [4] * 4)
        copper = rules["7", "copperRegion"]
        self.assertEqual((copper[3], copper[8]), (1, 1))  # single and multilayer pads
        self.assertEqual(rules["6", "innerPlane"][7], 1)
        pours = [r for r in self.pcb if r[0] == "POUR"]
        self.assertEqual({r[4] for r in pours}, {1, 2})
        self.assertTrue(all(r[9][0] == "SOLID" for r in pours))
        self.assertFalse(any(r[0] in ("VIA", "POUR") and r[3] == "DRAIN" for r in self.pcb))

    def test_reopened_configuration(self):
        data = self.report("Rules")
        self.assertEqual(data["sha256"], hashlib.sha256(self.project.read_bytes()).hexdigest())
        self.assertEqual(data["targetBoard"], self.report("check")["online"]["saved"]["boardId"])
        self.assertTrue(data["savedAndReopened"])
        self.assertFalse(data["pcbDrc"]["regions"])
        self.assertFalse(any(data["pcbDrc"]["netPairs"].values()))
        rules = data["inspectNetRules"]
        self.assertEqual(rules["sharedByAllNets"], sorted(self.report("check")["nets"]))
        new = rules["reopened"]
        self.assertEqual(rules["before"]["track"]["rows"][0]["minMil"], 5)
        self.assertEqual(new["track"]["rows"][0]["minMil"], 4)
        cells = new["spacing"]["tables"][0]["trackClearances"]
        self.assertEqual({r["other"]: r["clearanceMil"] for r in cells},
                         {"Track": 4, "SMD Pad": 4, "TH Pad": 4, "Via": 4, "Board Outline": 8})
        self.assertGreaterEqual(new["via"]["holeMinMil"] * 0.0254, 0.30)
        self.assertGreaterEqual(new["via"]["outerMinMil"] * 0.0254, 0.45)
        for group in data["copperReopened"].values():
            for layers in group.values():
                self.assertEqual({layer["mode"] for layer in layers}, {"DIRECT"})

    def test_review_package_is_separate_from_fabrication_copper(self):
        check = self.report("check")
        for name, digest in check["sha256"].items():
            self.assertEqual(hashlib.sha256((self.folder / name).read_bytes()).hexdigest(), digest)
        with ZipFile(self.folder / "DFM-review.zip") as patch, ZipFile(self.folder / "Gerber.zip") as raw:
            self.assertEqual(sorted(n.split(".")[-1] for n in patch.namelist()), ["GBO", "GTO", "GTP"])
            for name in patch.namelist():
                self.assertNotEqual(patch.read(name), raw.read(name))
        for record in check["dfm"].values():
            self.assertEqual(record["reviewMm2"], 0)
        windows = check["dfm"]["GTP"]["epReview"]
        for pin, count, lower, upper in (("U1.49", 9, .60, .65), ("U3.39", 4, .78, .80),
                                         ("U3.40", 2, .80, .81)):
            self.assertEqual(windows[pin]["windowCount"], count)
            self.assertLessEqual(lower, windows[pin]["areaRatio"])
            self.assertLessEqual(windows[pin]["areaRatio"], upper)
            self.assertGreater(windows[pin]["insetMm"], 0)

    @unittest.skipUnless(base.HAS_GEOMETRY, "requires shapely for via and pad clearances")
    def test_no_via_in_any_land(self):
        board = base.read_layout(self.project)
        self.assertFalse(board.issues)
        vias = [item for item in board.items if item.kind == "via"]
        self.assertEqual(len(vias), 100)
        self.assertEqual({(v.drill, 2 * v.radius) for v in vias}, {(12, 20)})
        # Test the entire annulus against both faces, including same-net pads.
        for via in vias:
            for pad in board.nearby(via.geom, via.radius):
                if pad.kind == "pad":
                    self.assertFalse(via.touches(pad), (via.id, pad.id))

    def test_mask_and_paste_clear_drills(self):
        fab = self.report("FabGerber")
        self.assertEqual(fab["gerberSha256"], self.report("check")["sha256"]["Gerber.zip"])
        self.assertEqual(fab["viaDrillCount"], sum(r[0] == "VIA" for r in self.pcb))
        self.assertGreaterEqual(fab["viaDrillToDrillMinMm"], 0.20)
        for side in ("GT", "GB"):
            face = fab[side]
            self.assertEqual((face["drillsAtMask"], face["drillsAtPaste"]), (0, 0), side)
            self.assertGreater(face["viaDrillToMaskOpeningMinMm"], 0, side)
            self.assertGreaterEqual(face["measuredGapMm"], 4 * 0.0254, side)
            self.assertGreaterEqual(face["edgeCopperMm"], 8 * 0.0254, side)
