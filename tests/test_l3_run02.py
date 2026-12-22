"""Check the Run02 pairing from schematic wires to physical lands and header migration."""

import csv
import json
import math
import unittest
from collections import Counter, defaultdict
from zipfile import ZipFile

from test_pcb_geometry import HAS_GEOMETRY, L3, RESULTS

if HAS_GEOMETRY:
    from pcb_geometry import read_layout
    from pin_paths import audit

NAME = "L3-STM32F411-Run02"
FOLDER = RESULTS / NAME
PROJECT = FOLDER / (NAME + ".epro")
LAYER = {0: "Through", 1: "Top", 2: "Bottom"}


def table(file, folder=FOLDER):
    with (folder / file).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def records(archive, path):
    return [json.loads(line) for line in archive.read(path).splitlines() if line.strip()]


def attrs(rows):
    fields = defaultdict(dict)
    for r in rows:
        if r[0] == "ATTR":
            fields[r[2]][r[3]] = r[4]
    return fields


class Run02(unittest.TestCase):
    name, folder, project = NAME, FOLDER, PROJECT
    previous, revisions = L3.parent, ("Run01", "Run02")
    changed_positions = 29
    side_counts = {"Top": 47, "Bottom": 16}
    sink_side = "Bottom"
    land_count = 278

    @classmethod
    def setUpClass(cls):
        z = ZipFile(cls.project)
        cls.addClassCleanup(z.close)
        cls.archive = z
        cls.manifest = json.loads(z.read("project.json"))
        cls.board = cls.manifest["boards"][cls.name]
        cls.pcb = records(z, f"PCB/{cls.board['pcb']}.epcb")
        cls.bom = {r["Ref"]: r for r in table("BOM.csv", cls.folder)}
        cls.pads = {r["Ref"] + "." + r["Pin"]: r for r in table("Pins.csv", cls.folder)}

    def schematic(self):
        sch = self.board["schematic"]
        pages = self.manifest["schematics"][sch]["sheets"]
        self.assertEqual([(p["id"], p["name"]) for p in pages], [(1, "P1"), (2, "P2")])
        parts, pins = {}, {}
        for page in pages:
            index = page["id"]
            sheet = records(self.archive, f"SHEET/{sch}/{index}.esch")
            fields = attrs(sheet)
            # Every connected pin in these sheets lands on a WIRE vertex.
            # LCEDA names unlabeled wires by page and local wire number.
            nets = {}
            for wire in sheet:
                if wire[0] != "WIRE":
                    continue
                name = fields[wire[1]].get("NET", "$" + f"{index}N{wire[1][1:]}")
                for path in wire[2]:
                    for point in zip(path[::2], path[1::2]):
                        self.assertEqual(nets.setdefault(point, name), name, point)
            for part in sheet:
                if part[0] != "COMPONENT":
                    continue
                ident = part[1]
                data = fields[ident]
                ref = data.get("Designator")
                if not ref:
                    continue
                self.assertNotIn(ref, parts)
                b = self.bom[ref]
                self.assertEqual((page["name"], data["Unique ID"]), (b["Page"], b["UID"]))
                parts[ref] = ("$" + f"{index}{ident}", data["Device"])
                dev = self.manifest["devices"][data["Device"]]["attributes"]
                for key in ("Symbol", "Manufacturer Part", "Supplier Part", "Value"):
                    self.assertEqual(data.get(key), dev.get(key), (ref, key))
                self.assertEqual(data.get("Footprint") or dev["Footprint"], dev["Footprint"])
                symbol = records(self.archive, f"SYMBOL/{dev['Symbol']}.esym")
                names = attrs(symbol)
                for pin in symbol:
                    if pin[0] != "PIN":
                        continue
                    x, y = pin[4:6]
                    if part[6]:
                        x = -x
                    self.assertEqual(part[5] % 90, 0)
                    for _ in range(part[5] // 90):
                        x, y = -y, x
                    point = part[3] + x, part[4] + y
                    key = ref, names[pin[1]]["NUMBER"]
                    self.assertNotIn(key, pins)
                    nc = fields[ident + pin[1]].get("NO_CONNECT") == "yes"
                    self.assertEqual(nc, point not in nets, key)
                    pins[key] = nets.get(point, ""), names[pin[1]]["NAME"]
        self.assertEqual(parts.keys(), self.bom.keys())
        return parts, pins

    def test_channels_and_all_schematic_nets(self):
        self.assertIsNone(self.archive.testzip())
        self.assertEqual(len(table("BOM.csv", self.folder)), len(self.bom))
        self.assertEqual(len(table("Pins.csv", self.folder)), len(self.pads))
        self.assertEqual(len(self.bom), sum(self.side_counts.values()))
        self.assertEqual(len({b["UID"] for b in self.bom.values()}), len(self.bom))
        self.assertFalse({"Q1", "Q2"} & self.bom.keys())
        self.assertEqual(self.bom["U3"]["MPN"], "TPS25730ADREFR")
        self.assertEqual(self.bom["U6"]["MPN"], "TPS566231RQFR")
        self.assertEqual(self.bom["U1"]["Rotation_deg"], "45")
        self.assertEqual(self.bom["U3"]["Side"], self.sink_side)
        self.assertEqual(Counter(b["Side"] for b in self.bom.values()), self.side_counts)
        parts, pins = self.schematic()
        attr = {(r[3], r[7]): r[8] for r in self.pcb if r[0] == "ATTR"}
        lands = set()
        for row in self.pcb:
            if row[0] != "COMPONENT":
                continue
            ref = attr[row[1], "Designator"]
            b = self.bom[ref]
            channel, device = parts.pop(ref)
            self.assertEqual((row[7]["Channel ID"], row[7]["Unique ID"]), (channel, b["UID"]))
            self.assertEqual(attr[row[1], "Device"], device)
            dev = self.manifest["devices"][device]["attributes"]
            foot = dev["Footprint"]
            self.assertEqual(attr[row[1], "Footprint"], foot)
            self.assertEqual(self.manifest["footprints"][foot]["title"], b["Footprint"])
            self.assertEqual((dev["Manufacturer Part"], dev["Supplier Part"]), (b["MPN"], b["LCSC"]))
            self.assertEqual(dev.get("Value") or "", b["Value"])
            self.assertEqual((LAYER[row[3]], row[6]), (b["Side"], float(b["Rotation_deg"])))
            for i, key in enumerate(("X_mm", "Y_mm")):
                self.assertAlmostEqual(row[i + 4] * 0.0254, float(b[key]), delta=0.000006)
            for pad in records(self.archive, f"FOOTPRINT/{foot}.efoo"):
                if pad[0] == "PAD":
                    lands.add((ref, pad[5], pad[1]))
        self.assertFalse(parts)
        counts = Counter((ref, pin) for ref, pin, _ in lands)
        self.assertEqual(counts.keys(), pins.keys())
        expected = {}
        for r in self.pcb:
            if r[0] != "PAD_NET":
                continue
            _, owner, number, net, pid, *_ = r
            ref = attr[owner, "Designator"]
            lands.remove((ref, number, pid))
            pin_net, name = pins[ref, number]
            self.assertEqual(net, pin_net, (ref, number))
            label = number + ("@" + pid if counts[ref, number] > 1 else "")
            expected[ref + "." + label] = number, net, name
        self.assertFalse(lands)
        actual = {k: (r["PinNumber"], r["Net"], r["PinName"]) for k, r in self.pads.items()}
        self.assertEqual(expected, actual)
        self.assertEqual(len(expected), self.land_count)
        self.assertEqual(sum(net == "" for net, _ in pins.values()), 9)

    def test_power_path_and_protection_polarity(self):
        self.assertEqual(self.bom["D2"]["MPN"], "1N5819HW-7-F")
        self.assertEqual((self.pads["D2.1"]["PinName"], self.pads["D2.2"]["PinName"]), ("K", "A"))
        for net, refs in {
            "VBUS": "USB1.A4B9 USB1.B4A9 D2.1 U3.23 U3.24 U5.1",
            "PD_5V": "U3.20 U3.21 U6.5 U6.6",
            "GND": "D2.2 U3.2 U3.3 U3.39 J5.2",
            "3V3_HP": "L1.2 R13.2 J5.1",
            "+3V3": "U5.5 J1.1 U1.24",
            "PD_3V3": "U3.1 U3.27",
        }.items():
            for ref in refs.split():
                self.assertEqual(self.pads[ref]["Net"], net, ref)
        drain = {k for k, p in self.pads.items() if p["Net"] == "DRAIN"}
        self.assertEqual(drain, {"U3.15", "U3.30", "U3.40"})

    def test_header_migration(self):
        src, dst = self.revisions
        old = {r["Ref"] + "." + r["Pin"]: r["Net"] for r in table("Pins.csv", self.previous)}
        previous = {k: v for k, v in old.items() if k.startswith("J")}
        current = {k: v["Net"] for k, v in self.pads.items() if k.startswith("J")}
        header = table("Pinout.csv", self.folder)
        self.assertEqual(len(header), 42)
        self.assertEqual(Counter(current.values()), Counter(previous.values()))
        self.assertEqual(sum(previous[p] != current[p] for p in current), self.changed_positions)
        self.assertEqual({r["Ref"] + "." + r["Pin"] for r in header}, current.keys())
        for row in header:
            key = row["Ref"] + "." + row["Pin"]
            self.assertEqual((row[f"{src}_Net"], row[f"{dst}_Net"]), (previous[key], current[key]))
            for field, pins, target in (
                (f"{src}_Pins_for_{dst}_Net", previous, current[key]),
                (f"{dst}_Pins_for_{src}_Net", current, previous[key]),
            ):
                self.assertEqual(set(row[field].split()), {k for k, v in pins.items() if v == target})
            for axis in ("X_mil", "Y_mil"):
                self.assertEqual(row[axis], self.pads[key][axis])
            if row["MCU_Pin"]:
                self.assertEqual(self.pads["U1." + row["MCU_Pin"]]["Net"], current[key])

    def test_net_totals(self):
        nets = {r["Net"]: r for r in table("Nets.csv", self.folder)}
        self.assertEqual(nets.keys(), {r[1] for r in self.pcb if r[0] == "NET"})
        for net, summary in nets.items():
            ids = {k for k, r in self.pads.items() if r["Net"] == net}
            self.assertEqual(ids, set(summary["Pads"].split()))
            self.assertEqual(len(ids), int(summary["Pad_count"]))
            tracks = [r for r in self.pcb if r[0] == "LINE" and r[3] == net]
            vias = [r for r in self.pcb if r[0] == "VIA" and r[3] == net]
            counts = int(summary["Line_count"]), int(summary["Via_count"])
            self.assertEqual((len(tracks), len(vias)), counts)
            length = sum(math.dist(r[5:7], r[7:9]) for r in tracks) * 0.0254
            self.assertAlmostEqual(length, float(summary["Track_mm"]), delta=0.00000051)

    @unittest.skipUnless(HAS_GEOMETRY, "install shapely==2.1.2 for physical pad checks")
    def test_both_faces_and_split_lands(self):
        board = read_layout(self.project)
        self.assertFalse(board.issues)
        for key, row in self.pads.items():
            pad = board.by_id[key]
            self.assertEqual((pad.net, LAYER[pad.layer]), (row["Net"], row["Layer"]))
            center = pad.geom.centroid
            self.assertAlmostEqual(center.x, float(row["X_mil"]), delta=0.000006)
            self.assertAlmostEqual(center.y, float(row["Y_mil"]), delta=0.000006)

    @unittest.skipUnless(HAS_GEOMETRY, "install shapely==2.1.2 for path checks")
    def test_header_gpio_paths_exclude_eeprom_taps(self):
        pairs = [
            [r["Ref"] + "." + r["Pin"], "U1." + r["MCU_Pin"]]
            for r in table("Pinout.csv", self.folder)
            if r[f"{self.revisions[1]}_Net"].startswith(("PA", "PB", "PC"))
        ]
        measured = audit(self.project, pairs=pairs)["pairs"]
        self.assertEqual(len(measured), 28)
        for path in measured:
            self.assertEqual(path["status"], "measured", path)
            self.assertEqual(path["layerChanges"], 0, path)
            self.assertEqual(path["vias"], [], path)
