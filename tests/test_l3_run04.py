"""Pinout, supply isolation and saved copper for the GPIO-powered L3 revision."""

import hashlib
import json
import unittest
from zipfile import ZipFile

import test_l3_run02 as base
import test_l3_run03 as previous


class Run04(previous.Run03):
    name = "L3-STM32F411-Run04"
    folder = base.RESULTS / name
    project = folder / (name + ".epro")
    previous, revisions = previous.Run03.folder, ("Run03", "Run04")
    side_counts = {"Top": 50, "Bottom": 18}
    land_count = 291

    def test_power_path_and_protection_polarity(self):
        self.assertNotIn("J5", self.bom)
        self.assertEqual(self.bom["J2"]["LCSC"], "C2932706")
        self.assertEqual(self.bom["D2"]["MPN"], "1N5819HW-7-F")
        self.assertEqual([self.pads[f"D2.{i}"]["PinName"] for i in (1, 2)], ["K", "A"])
        for net, refs in {
            "VBUS": "USB1.A4B9 USB1.B4A9 D2.1 U3.23 U3.24 U5.1",
            "PD_5V": "U3.20 U3.21 U6.5 U6.6",
            "GND": "D2.2 U3.2 U3.3 U3.39 J2.1 J2.2",
            "3V3": "L1.2 R13.2 C29.2 C30.2 C31.2 C32.2 J2.3 J2.4",
            "VIO": "U5.5 J1.1 J3.1 J4.1 U1.24",
            "PD_3V3": "U3.1 U3.27",
            "DRAIN": "U3.15 U3.30 U3.40",
        }.items():
            actual = {key for key, pad in self.pads.items() if pad["Net"] == net}
            self.assertTrue(set(refs.split()) <= actual, net)
            if net in ("3V3", "DRAIN"):
                self.assertEqual(set(refs.split()), actual)

    def test_header_migration(self):
        old = {r["Ref"] + "." + r["Pin"]: r["Net"] for r in base.table("Pins.csv", self.previous)}
        expected = {k: "VIO" if v == "+3V3" else v for k, v in old.items()
                    if k.startswith(("J1.", "J3.", "J4."))}
        order = ["GND", "GND", "3V3", "3V3"] + [old[f"J2.{i}"] for i in range(1, 16)]
        expected.update({f"J2.{i}": net for i, net in enumerate(order, 1)})
        header = base.table("Pinout.csv", self.folder)
        self.assertEqual(len(header), 43)
        self.assertEqual({k: v["Net"] for k, v in self.pads.items() if k.startswith("J")}, expected)
        self.assertEqual({r["Ref"] + "." + r["Pin"] for r in header}, expected.keys())
        for row in header:
            key = row["Ref"] + "." + row["Pin"]
            self.assertEqual((row["Run03_Net"], row["Run04_Net"]), (old.get(key, ""), expected[key]))
            for axis in ("X_mil", "Y_mil"):
                self.assertEqual(row[axis], self.pads[key][axis])

    @unittest.skipUnless(base.HAS_GEOMETRY, "requires shapely for copper geometry")
    def test_header_and_capacitors_share_solid_copper(self):
        from copper_audit import read_fills
        from shapely import get_parts

        board = base.read_layout(self.project)
        fills, skipped = read_fills(self.project, board)
        self.assertEqual(skipped, 0)
        # Geometric screen on filled outlines only. This does not rate contacts or drills.
        for net, pins in (("3V3", "J2.3 J2.4 L1.2 C30.2 C31.2 C32.2"),
                          ("GND", "J2.1 J2.2 C30.1 C31.1 C32.1")):
            pieces = get_parts(fills[net, 1].buffer(-40))
            self.assertTrue(any(all(piece.intersects(board.by_id[p].geom) for p in pins.split())
                                for piece in pieces), net)
        self.assertEqual(sum(i.kind == "via" for i in board.by_net["3V3"]), 4)

    def test_template_header(self):
        folder = base.RESULTS.parent
        row = next(r for r in base.table("Boards.csv", folder) if r["Board"] == "L3-STM32F411")
        path = folder / row["Path"]
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), row["SHA256"])
        with ZipFile(path) as archive:
            manifest = json.loads(archive.read("project.json"))
            pages = [base.records(archive, f) for f in archive.namelist() if f.endswith(".esch")]
            self.assertEqual(len(pages), 2)
            j2 = {}
            for sheet in pages:
                fields = base.attrs(sheet)
                nets = {tuple(w[2][0][-2:]): fields[w[1]].get("NET") for w in sheet if w[0] == "WIRE"}
                for part in sheet:
                    if part[0] != "COMPONENT":
                        continue
                    data = fields[part[1]]
                    self.assertNotEqual(data.get("Designator"), "J5")
                    if data.get("Designator") != "J2":
                        continue
                    dev = manifest["devices"][data["Device"]]["attributes"]
                    self.assertEqual(dev["Supplier Part"], self.bom["J2"]["LCSC"])
                    self.assertIn(f"FOOTPRINT/{dev['Footprint']}.efoo", archive.namelist())
                    symbol = base.records(archive, f"SYMBOL/{dev['Symbol']}.esym")
                    labels = base.attrs(symbol)
                    self.assertEqual(part[5:7], [0, 0])
                    for pin in symbol:
                        if pin[0] == "PIN":
                            j2[int(labels[pin[1]]["NUMBER"])] = nets[part[3] + pin[4], part[4] + pin[5]]
            self.assertEqual(len(j2), 19)
            self.assertEqual([j2[i] for i in range(1, 5)], ["GND", "GND", "3V3", "3V3"])
            self.assertEqual([j2[i] for i in range(5, 20)],
                             "PB0 PB1 PB2_BOOT1 PB3 PB4 PB5 PB6_SCL PB7_SDA PB8 PB9 PB10 PB12 PB13 PB14 PB15".split())
