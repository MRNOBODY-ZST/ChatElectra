from copy import deepcopy
import unittest

from tinyfpga_electrical import compare_graph, compare_parts, compare_pins, read_board


class TinyFpgaElectrical(unittest.TestCase):
    def test_repeated_physical_pad_can_disagree_under_one_pin_number(self):
        numbered = {("SW1", "1"): [{"net": "GND"}, {"net": "GND"}], ("U1", "K9"): [{"net": None}]}
        exported = {("SW1", "1"): "GND", ("U1", "B3"): "LED"}
        states = lambda: {r["pin"]: r["status"] for r in compare_pins(numbered, exported)}
        self.assertEqual(states(), {"1": "match", "B3": "missing-board-pad", "K9": "missing-export-node"})
        numbered["SW1", "1"][1]["net"] = "Gnd"
        self.assertEqual(states()["1"], "net-mismatch")

    def test_graph_compares_whole_net_and_explicit_label(self):
        pins = [["D2", "2"], ["U1", "B3"], ["J5", "3"]]
        exported = {tuple(pin): "LED" for pin in pins}
        graph = {"status": "observed", "groups": [{"labels": ["LED"], "pins": pins}]}
        self.assertEqual(compare_graph(deepcopy(graph), exported)["matchCount"], 1)
        for edit in ({"pins": pins[:2]}, {"labels": ["led"]}, {"pins": pins + [pins[0]]}):
            partial = deepcopy(graph)
            partial["groups"][0].update(edit)
            checked = compare_graph(partial, exported)
            self.assertEqual((checked["matchCount"], checked["unmatchedExportNets"]), (0, ["LED"]))

    def test_identical_reference_and_net_does_not_hide_footprint_or_path_change(self):
        comp = {"tstamp": "123", "value": "USB", "footprint": "MicroB"}
        parts = compare_parts(
            {"J3": {"value": "USB", "footprint": "MicroB-other", "paths": ["/456"]}},
            {"J3": comp},
            {"J3": [{"stamp": "123", "value": "USB", "footprint": "MicroB"}]},
        )
        self.assertEqual(parts[0]["issues"], ["schematic-path", "footprint"])

    def test_pad_without_number_and_inconsistent_net_code(self):
        raw = b'(kicad_pcb(version 4)(net 1 LED)(module box(fp_text reference J)(fp_text value box)(pad "" np_thru_hole circle(at 0 0)(layers *.Cu))(pad 2 smd rect(at 2 0)(layers F.Cu)(net 1 LED))))'
        _, pads, unnumbered = read_board(raw)
        self.assertEqual((len(pads), unnumbered[0]["type"]), (1, "np_thru_hole"))
        with self.assertRaises(ValueError):
            read_board(raw.replace(b"(net 1 LED))))", b"(net 1 WRONG))))"))
