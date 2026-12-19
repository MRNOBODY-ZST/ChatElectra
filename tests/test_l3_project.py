"""Check the saved L3 two-sheet design, the paired PCB and the review data."""

import csv
import hashlib
import json
import unittest
from collections import Counter, defaultdict
from zipfile import ZipFile

from test_pcb_geometry import HAS_GEOMETRY, L3
from trace_style import report

if HAS_GEOMETRY:
    from pin_paths import audit


def read(name):
    return (L3.parent / name).read_text(encoding="utf-8-sig")


def records(archive, path):
    return [json.loads(line) for line in archive.read(path).splitlines() if line.strip()]


class L3Project(unittest.TestCase):
    def test_sheet_channels_and_footprints(self):
        bom = {r["Ref"]: r for r in csv.DictReader(read("BOM.csv").splitlines())}
        self.assertEqual(len(bom), 66)
        self.assertEqual(sum(bool(r["SourceMPN"]) for r in bom.values()), 30)
        self.assertEqual(len({r["UID"] for r in bom.values()}), 66)
        with ZipFile(L3) as z:
            self.assertIsNone(z.testzip())
            manifest = json.loads(z.read("project.json"))
            board, = manifest["boards"].values()
            sch = board["schematic"]
            sheets = manifest["schematics"][sch]["sheets"]
            self.assertEqual([s["name"] for s in sheets], ["P1", "P2"])
            channels = {}
            for sheet in sheets:
                index = sheet["id"]
                attrs = defaultdict(dict)
                for row in records(z, f"SHEET/{sch}/{index}.esch"):
                    if row[0] == "ATTR":
                        attrs[row[2]][row[3]] = row[4]
                for ident, fields in attrs.items():
                    ref = fields.get("Designator")
                    if not ref:
                        continue
                    self.assertNotIn(ref, channels)
                    self.assertEqual(bom[ref]["Page"], sheet["name"])
                    self.assertEqual(bom[ref]["UID"], fields["Unique ID"])
                    channels[ref] = (f"${index}{ident}", fields["Device"])
            self.assertEqual(channels.keys(), bom.keys())
            self.assertIn(board["pcb"], manifest["pcbs"])
            pcb = records(z, f"PCB/{board['pcb']}.epcb")
            attrs = {(r[3], r[7]): r[8] for r in pcb if r[0] == "ATTR"}
            for row in pcb:
                if row[0] != "COMPONENT":
                    continue
                ref = attrs[row[1], "Designator"]
                channel, device = channels.pop(ref)
                self.assertEqual(row[3], 1)
                self.assertEqual(row[7]["Unique ID"], bom[ref]["UID"])
                self.assertEqual(row[7]["Channel ID"], channel)
                self.assertEqual(attrs[row[1], "Device"], device)
                lib = manifest["devices"][device]["attributes"]
                self.assertEqual(attrs[row[1], "Footprint"], lib["Footprint"])
                self.assertIn(f"FOOTPRINT/{lib['Footprint']}.efoo", z.namelist())
                self.assertIn(f"SYMBOL/{lib['Symbol']}.esym", z.namelist())
                self.assertEqual(lib["Manufacturer Part"], bom[ref]["MPN"])
                self.assertEqual(lib["Supplier Part"], bom[ref]["LCSC"])
            self.assertFalse(channels)

    def test_review_data_and_artifacts(self):
        check = json.loads(read("check.json"))
        for file, digest in check["checksums"].items():
            data = (L3.parent / file).read_bytes()
            if file.endswith((".csv", ".json")):
                data = data.replace(b"\r\n", b"\n")
            self.assertEqual(hashlib.sha256(data).hexdigest(), digest, file)
        pins = list(csv.DictReader(read("Pins.csv").splitlines()))
        nets = list(csv.DictReader(read("Nets.csv").splitlines()))
        counts = Counter(r["Net"] for r in pins)
        self.assertEqual(counts.pop(""), 12)
        self.assertEqual(counts, {r["Net"]: int(r["Pad_count"]) for r in nets})
        self.assertEqual(len(counts), 60)
        html = read("Review.html")
        data = json.loads(html.split('id="model">', 1)[1].split("</script>", 1)[0])
        self.assertEqual(data["nets"].keys(), counts.keys())
        self.assertEqual(len(data["parts"]), 66)
        self.assertEqual(len(data["pads"]), 279)
        self.assertEqual(len(data["tracks"]), 859)
        self.assertEqual(len(data["vias"]), 108)
        self.assertEqual({(r[0], r[1], r[2]) for r in data["pads"]},
                         {(r["Ref"], r["Pin"], r["Net"]) for r in pins})
        style = json.loads(read("Style.json"))
        computed = report(L3, special=style["specialNets"])
        computed["file"] = L3.name
        self.assertEqual(computed, style)
        for group in ("general", "special"):
            self.assertEqual(computed[group]["directions"]["other"], 0)

    @unittest.skipUnless(HAS_GEOMETRY, "install shapely==2.1.2 for pin path checks")
    def test_supply_paths_and_reference_copper(self):
        saved = json.loads(read("PinPaths.json"))
        result = audit(
            L3,
            pairs=[p["pins"] for p in saved["pairs"]],
            projects=[p["pins"] for p in saved["projectedPairs"]],
            bypasses=[b["supply"]["pins"] + [p["pad"] for p in b["returns"]] for b in saved["bypasses"]],
        )
        self.assertEqual(result, saved)
        paths = {p["net"]: p for p in result["projectedPairs"]}
        self.assertEqual(set(paths), {"USB_DM", "USB_DP", "HSE_IN", "HSE_OUT", "LSE_IN", "LSE_OUT"})
        self.assertEqual(paths["USB_DP"]["lineMm"], paths["USB_DM"]["lineMm"])
        for pair in paths.values():
            self.assertEqual(pair["projection"]["status"], "inside")
            self.assertEqual(pair["vias"], [])
        bypasses = result["bypasses"]
        self.assertEqual(len(bypasses), 15)
        for b in bypasses:
            self.assertTrue(b["powerEndNearer"])
            self.assertEqual(b["supply"]["layerChanges"], 0)
            self.assertFalse(b["supply"]["contactReview"])
        by_pin = {tuple(b["supply"]["pins"]): b for b in bypasses}
        for key in [("U1.24", "C1.2"), ("U1.36", "C2.2"), ("U1.48", "C3.2"), ("U6.5", "C25.2")]:
            self.assertLess(by_pin[key]["supply"]["lineMm"], 1.4)
            self.assertEqual(by_pin[key]["returnProjection"]["status"], "inside")
