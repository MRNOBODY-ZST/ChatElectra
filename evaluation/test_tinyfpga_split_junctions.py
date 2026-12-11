import gzip
import json
from collections import Counter
from fractions import Fraction
import unittest
from xml.etree import ElementTree

from holdout import digest
from kicad_outline_fidelity import sexpr_tree
from probe_tinyfpga_project_import import compare, electrical_rows
from probe_whole_board_copy import draw_signature
from review_rescued_tinyfpga import CASE, SCHEMATIC, crossings, reference
from tinyfpga_split_junctions import split_wires


RESULT = CASE / "split-junctions"


def geometry(raw):
    tree = sexpr_tree(raw, "kicad_sch")
    other, endpoints, ids = [], Counter(), set()
    for element in tree:
        if not isinstance(element, list) or element[0] != "wire":
            other.append(element)
            continue
        fields = {child[0]: child[1:] for child in element[1:]}
        uid, = fields.pop("uuid")
        if uid in ids:
            raise ValueError("Repeated KiCad wire UUID")
        ids.add(uid)
        a, b = fields.pop("pts")
        x, y, xx, yy = map(Fraction, [*a[1:], *b[1:]])
        # Counts between endpoints retain both coverage and overlapping stroke multiplicity.
        if x == xx:
            line, lo, hi = ("vertical", x), min(y, yy), max(y, yy)
        else:
            slope = (yy - y) / (xx - x)
            line, lo, hi = (slope, y - slope * x), min(x, xx), max(x, xx)
        style = json.dumps(fields, sort_keys=True)
        endpoints[line, style, lo] += 1
        endpoints[line, style, hi] -= 1
    return other, {k: v for k, v in endpoints.items() if v}, ids


def xml_pins(path):
    doc = ElementTree.fromstring(gzip.decompress(path.read_bytes()))
    return sorted((pin.attrib["ref"], pin.attrib["pin"], net.attrib["name"])
                  for net in doc.findall("./nets/net") for pin in net.findall("node"))


class SplitGroundJunctions(unittest.TestCase):
    def test_every_wire_shape_and_all_other_objects_are_preserved(self):
        source = (CASE / SCHEMATIC).read_bytes()
        new, changes = split_wires(source)
        before, coverage, ids = geometry(source)
        after, new_coverage, new_ids = geometry(new)
        self.assertEqual(before, after)
        self.assertEqual(coverage, new_coverage)
        self.assertTrue(ids < new_ids)
        self.assertEqual(len(new_ids) - len(ids), 4)
        record = json.loads((RESULT / "report.json").read_bytes())
        self.assertEqual((record["changes"], record["splitSha256"]), (changes, digest(new)))
        self.assertEqual(record["import"]["sha256"], digest(new))
        self.assertEqual(xml_pins(RESULT / "kicad-netlist.xml.gz"), xml_pins(CASE / "kicad-netlist.xml.gz"))

    def test_saved_native_page_reconnects_only_the_ground_group(self):
        _, expected = reference()
        record = json.loads((RESULT / "report.json").read_bytes())
        read = electrical_rows(gzip.decompress((RESULT / "native-netlist.json.gz").read_bytes()).decode())
        raw = gzip.decompress((RESULT / "native-page.txt.gz").read_bytes()).decode()
        old_page = json.loads((CASE / "upgraded-sheet.json").read_bytes())["projects"][0]["pages"][0]
        self.assertIs(record["saved"], True)
        self.assertNotEqual(record["session"], record["coldSession"])
        self.assertEqual(draw_signature(raw), record["cold"]["drawing"])
        self.assertEqual(record["beforeSave"]["drawing"]["drawingSha256"], record["cold"]["drawing"]["drawingSha256"])
        self.assertEqual(record["beforeSave"]["netlistSha256"], read["rawSha256"])
        self.assertEqual(read, record["cold"]["electrical"])
        check = compare(read, expected)
        self.assertEqual(check, record["beforeSave"]["comparison"])
        self.assertEqual(check, record["cold"]["comparison"])
        self.assertEqual((check["componentRecords"], check["commonPins"], check["expectedGroups"],
                          check["namedNativeGroups"], check["matchingEndpointGroups"]), (44, 224, 70, 60, 60))
        self.assertEqual(len([p for p in read["pins"] if p[2] == "GND"]), 35)
        self.assertEqual({(r,p) for r,p,n in read["pins"] if n == "GND"}, {p for p,n in expected.items() if n == "GND"})
        old = {(r,p): n for r,p,n in old_page["electrical"]["pins"]}
        blank = {(r,p) for r,p,n in read["pins"] if not n}
        self.assertEqual(blank, {p for p, n in old.items() if not n})
        self.assertEqual(len(blank), 10)
        self.assertTrue(all(sum(n == expected[p] for n in expected.values()) == 1 for p in blank))
        self.assertEqual({r for r,p,n in read["pins"] if n == "GND" and old[r,p] != n}, {"C1","C2","C3","C4"})
        auto = [(old[r,p],n) for r,p,n in read["pins"] if n != "GND" and n != old[r,p]]
        self.assertEqual(Counter(auto), Counter({("$1N124","$1N122"):4, ("$1N86","$1N85"):2, ("$1N91","$1N90"):2}))
        for junction in crossings(split_wires((CASE / SCHEMATIC).read_bytes())[0], raw):
            self.assertTrue(junction["kicadJunctionPresent"])
            self.assertEqual({end["wire"] for end in junction["nativeLineEnds"]}, {"ie1360"})
            self.assertEqual(len(junction["nativeLineEnds"]), 4)
