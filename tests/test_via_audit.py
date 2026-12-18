import unittest

from test_pcb_geometry import HAS_GEOMETRY, L2A, RESULTS
from test_route_audit import chain, layout, pad, via

if HAS_GEOMETRY:
    from pcb_geometry import read_layout
    from route_audit import analyze
    from route_search import Budget


def crossing(net="S", target=1):
    return [
        pad("A", 0, 0, net, target),
        pad("B", 180, 0, net, target),
        *chain("a", [(0, 0), (40, 0)], net=net, layer=target),
        via("v1", 40, 0, net),
        *chain("b", [(40, 0), (140, 0)], net=net, layer=3 - target),
        via("v2", 140, 0, net),
        *chain("c", [(140, 0), (180, 0)], net=net, layer=target),
    ]


def result(*rows, **options):
    return analyze(layout(*rows), signals=["S"], nets=["S"], **options)["networks"][0]


@unittest.skipUnless(HAS_GEOMETRY, "install shapely==2.1.2 for route audits")
class ViaTests(unittest.TestCase):
    def test_projection_both_directions(self):
        for layer in [1, 2]:
            n = result(*crossing(target=layer))
            self.assertEqual(len(n["vias"]), 2)
            (review,) = n["viaPairs"]
            self.assertEqual(review["targetLayer"], layer)
            self.assertTrue(review["projection"]["connectedAndClear"])
            (option,) = review["alternatives"]
            self.assertEqual(option["viaDelta"], -2)
            self.assertEqual(option["deltaMm"], 0)
            self.assertEqual(option["bottomDeltaMm"], 2.54 * (1 if layer == 2 else -1))
            self.assertEqual(set(option["changes"][0]["removeIds"]), {"v1", "b0", "v2"})

    def test_blocked_projection_may_still_have_longer_planar_route(self):
        (review,) = result(*crossing(), pad("Q", 90, 0, "OTHER", 1, 15, 40))["viaPairs"]
        self.assertFalse(review["projection"]["connectedAndClear"])
        self.assertEqual(review["projection"]["blockers"][0]["id"], "Q")
        (option,) = review["alternatives"]
        self.assertEqual(option["kind"], "reroute")
        self.assertGreater(option["deltaMm"], 0)
        self.assertEqual(option["changes"][0]["route"]["layer"], 1)
        self.assertEqual(set(option["changes"][0]["removeIds"]), {"a0", "b0", "c0", "v1", "v2"})

    def test_no_route_does_not_prove_necessary(self):
        wall = chain("wall", [(90, -100), (90, 150)], net="Q", lock=True)
        rows = crossing() + wall
        (budget,) = result(*rows, budget=Budget(states=1))["viaPairs"]
        self.assertEqual(budget["status"], "budget-exhausted")
        (review,) = result(*rows)["viaPairs"]
        self.assertEqual(review["status"], "no-single-layer-found")
        self.assertFalse(review["alternatives"])

    def test_locked_objects_single_via_and_fanout(self):
        for index in (2, 3, 4, 5, 6):
            rows = crossing()
            rows[index][2] = 1
            (review,) = result(*rows)["viaPairs"]
            self.assertEqual(review["status"], "locked")
            self.assertFalse(review["alternatives"])
        single = result(
            pad("A", 0, 0),
            pad("B", 180, 0, layer=2),
            via("x", 90, 0),
            *chain("a", [(0, 0), (90, 0)]),
            *chain("b", [(90, 0), (180, 0)], layer=2),
        )
        self.assertEqual(single["vias"][0]["status"], "unpaired-or-branched")
        fan = result(*crossing(), pad("C", 40, 60), *chain("d", [(40, 0), (40, 60)]))
        self.assertFalse(fan["viaPairs"])
        # A third pad on the middle of the opposite-layer span cannot be abandoned.
        mid = result(*crossing(), pad("C", 90, 0, layer=2))
        self.assertEqual(mid["viaPairs"][0]["status"], "ambiguous-cut")

    def test_ground_power_usb_and_unconfirmed_are_inventory_only(self):
        for name in ("GND", "AGND", "+3V3", "VBUS", "5V_OUT", "USB_P", "USB_N", "CLK", "RF", "CC1"):
            row = analyze(layout(*crossing(name)), signals=[name])["networks"][0]
            self.assertEqual(row["guard"], "protected-net", name)
            self.assertEqual([v["status"] for v in row["vias"]], ["protected-net"] * 2)
            self.assertFalse(row["viaPairs"])
        self.assertEqual(analyze(layout(*crossing()))["totals"]["viaStatus"], {"role-unconfirmed": 2})

    def test_saved_l2a_direct_short_and_all_holes_accounted_for(self):
        b = read_layout(L2A)
        j = analyze(b, signals=["RX_L", "TX_L", "TXD"])
        self.assertEqual(j["totals"]["viaPairs"], 3)
        self.assertEqual(j["totals"]["viaStatus"]["protected-net"], 21)
        self.assertEqual(len({v["id"] for n in j["networks"] for v in n["vias"]}), 27)
        n = next(n for n in j["networks"] if n["net"] == "RX_L")
        (review,) = n["viaPairs"]
        self.assertEqual(review["viaIds"], ["e70", "e72"])
        self.assertEqual(review["excursion"]["lengthMm"], 1.27)
        (hit,) = review["projection"]["blockers"]
        self.assertEqual((hit["id"], hit["net"], hit["gapMil"]), ("e317", "$1N41", -8.0))
        self.assertNotIn("project", [o["kind"] for o in review["alternatives"]])
        self.assertAlmostEqual(review["spanMm"], n["totalMm"])

    def test_all_l2b_vias_are_protected(self):
        b = read_layout(next(RESULTS.glob("L2B*Run03/*PCB.epro")))
        j = analyze(b, signals=["RX_L", "RXD", "TXD", "TX_L"])
        self.assertEqual(j["totals"]["viaStatus"], {"protected-net": 19})
        self.assertEqual(j["totals"]["viaPairs"], 0)
