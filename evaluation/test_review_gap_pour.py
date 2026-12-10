"""Gap projection with independently hashed native and Gerber fixtures. Never opens EDA."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from review_gap_pour import KIND, review_gap_capture
from review_pour_distance import inventory_digest


def stamp(native):
    digest = inventory_digest(native["frames"], native["gap"])
    native["observedFillInventorySha256"] = digest
    for key in ("captureStart", "captureEnd"):
        native[key]["fillInventorySha256"] = digest


class GapReview(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.query = dict(board_id="source", design_sha256="f"*64, net="KEY", start_id="left", end_id="right", pour_net="GND")
        witness = {"boardId": "source", "designSha256": "f"*64, "projectId": "trial", "sessionId": "isolated",
                   "tabId": "source-tab", "ratlineId": "flight-LR"}
        self.native = {"kind": KIND, "boardId": "source", "projectId": "trial", "sessionId": "isolated",
                       "unit": "mil", "normalizedRecordSha256": "f"*64, "captureStart": dict(witness),
                       "captureEnd": dict(witness), "pourNet": "GND", "ratlineCount": 1,
                       "ratlineCalculation": "active", "ratlineId": "flight-LR"}
        self.gap = {"net": "KEY", "layer": 2, "start": [0.0001, 0], "end": [40, 0], "startId": "left", "endId": "right",
                    "widthMil": 4, "anchors": [
                        {"id":"right","net":"KEY","layer":2,"a":[40,0],"b":[50,10],"widthMil":4},
                        {"id":"left","net":"KEY","layer":2,"a":[0.0001,0],"b":[-10,10],"widthMil":4}]}
        self.native["gap"] = self.gap
        self.native["frames"] = [{"id":"frame","layer":2,"net":"GND","linked":{"id":"fill","parent":"frame","layer":2,
                                  "fills":[{"id":"sub","fill":False,"width":1,"paths":[[0,2,"L",4,2]]}]}}]
        self.native["globalBottomPoured"] = [{"parent":"frame","id":"fill","layer":2,"net":"GND","fillCount":1}]
        stamp(self.native)
        self.header = ("G04 Layer: BottomLayer*\nG04 Scale: 100 percent, Rotated: No, Reflected: No*\n"
                       "G04 Layer Configs: 2*\nG04 Object Configs: FILTER*\n%FSLAX45Y45*%\n%MOMM*%\n"
                       "%ADD10C,0.10000*%\n%ADD11C,0.10160*%\nG75*\n")
        self.block = "G04 Copper Start*\nG54D10*\nG01X0Y50800D02*\nG01X101600Y50800D01*\nG04 Copper End*\n"
        self.left = "G01X-25400Y25400D02*\nG01X0Y0D01*\n"
        self.right = "G01X127000Y25400D02*\nG01X101600Y0D01*\n"
        self.strokes = self.left + self.right

    def review(self, *, full_block=None, **query):
        full = (self.header.replace("FILTER","Track,CopperFilled") + (full_block or self.block) +
                "G04 Track Start*\nG54D11*\n" + self.strokes + "G04 Track End*\nM02*\n")
        filtered = self.header.replace("FILTER","CopperFilled") + self.block + "M02*\n"
        self.native["gerber"] = {}
        for name, text, objects in (("bottom-full.gbl",full,None), ("bottom-copperfilled.gbl",filtered,["CopperFilled"])):
            raw = text.encode("ascii")
            (self.directory/name).write_bytes(raw)
            self.native["gerber"][name] = {"bytes": len(raw), "sha256": sha256(raw).hexdigest(),
                "options": {"unit":"mm","layers":[{"layerId":2,"isMirror":False}],
                            "digitalFormat":{"integerNumber":4,"decimalNumber":5},"objects":objects}}
        (self.directory/"native.json").write_text(json.dumps(self.native), encoding="utf8")
        return review_gap_capture(self.directory, **{**self.query, **query})

    def unknown(self, reason, **query):
        result = self.review(**query)
        self.assertEqual(result["status"], "unknown", result)
        self.assertIn(reason, result["reason"])
        self.assertNotIn("lowerNm", result)

    def test_unique_reversed_strokes_register_unplotted_capsule_to_bare_netless_gerber(self):
        data = self.review()
        self.assertEqual(data["status"], "bounded", data)
        self.assertEqual((data["lowerNm"], data["upperNm"]), (407200, 407200))
        self.assertEqual(data["projectedCandidate"], {"startNm": (0,0), "endNm": (1016000,0), "diameterNm": 101600})
        self.assertEqual(data["endpointAbsErrorPerAxisNm"], [[2.54,0],[0,0]])
        self.assertEqual((data["ratlineId"], data["tabId"]), ("flight-LR","source-tab"))
        self.assertEqual(data["identicalPlottedStraightStrokeCount"], 0)
        self.assertEqual([a["id"] for a in data["anchors"]], ["left","right"])

    def test_top_level_or_either_window_cannot_replace_the_target_ratline_tab_project_or_session(self):
        for key in ("sessionId", "projectId", "ratlineId", "tabId"):
            for stage in ("captureStart", "captureEnd"):
                with self.subTest(field=key, stage=stage):
                    witness = self.native[stage]
                    original = witness[key]
                    witness[key] = "elsewhere"
                    self.unknown("mismatch" if key != "sessionId" else "changed")
                    del witness[key]
                    self.unknown("missing-gap-field")
                    witness[key] = original
        self.native["ratlineId"] = "different-rat"
        self.unknown("mismatch")

    def test_projection_does_not_turn_back_across_an_inward_facing_anchor(self):
        self.gap["anchors"][1]["b"] = [10,10]
        self.strokes = self.left.replace("X-25400", "X25400") + self.right
        stamp(self.native)
        self.unknown("backtracks-over-anchor")

    def test_stale_board_ids_end_order_saved_trace_and_inactive_rats_are_rejected(self):
        for args in ({"board_id":"copy"}, {"design_sha256":"c"*64}, {"start_id":"right","end_id":"left"}):
            self.unknown("mismatch", **args)
        self.native["ratlineCount"] = True
        self.unknown("single-active")
        self.native["ratlineCount"] = 1
        self.native["ratlineCalculation"] = "inactive"
        self.unknown("single-active")
        del self.native["kind"]
        self.native["trace"] = self.gap["anchors"][0]
        self.unknown("expected-an-unrouted")

    def test_collinear_anchors_in_both_frames_prove_no_two_dimensional_alignment(self):
        self.gap["anchors"][0]["b"] = [50,0]
        self.gap["anchors"][1]["b"] = [-10,0]
        self.strokes = (self.left+self.right).replace("Y25400","Y0")
        stamp(self.native)
        self.unknown("noncollinear")

    def test_anchor_geometry_ids_existing_and_duplicated_gerber_strokes(self):
        self.strokes += self.left
        self.unknown("uniquely-register")
        self.strokes = self.left + self.right.replace("101600Y0", "101602Y0")
        self.unknown("uniquely-register")
        self.strokes = self.left + self.right + "G01X101600Y0D02*\nG01X0Y0D01*\n"
        self.unknown("identical-plotted")
        self.gap["anchors"][0]["id"] = "left"
        stamp(self.native)
        self.unknown("two-distinct")

    def test_frame_net_coverage_and_plot_attr_conflicts(self):
        other = deepcopy(self.native["frames"][0])
        other.update(id="frame2",net="VUSB")
        other["linked"].update(id="fill2",parent="frame2")
        self.native["frames"].append(other)
        self.native["globalBottomPoured"].append({"parent":"frame2","id":"fill2","layer":2,"net":"VUSB","fillCount":1})
        stamp(self.native)
        self.unknown("multiple-or-unknown")
        self.native["additionalPourNets"] = ["VUSB"]
        query = {"additional_pour_nets": ["VUSB"]}
        self.assertEqual(self.review(**query)["pourNets"], ["GND","VUSB"])
        self.strokes = "%TO.N,WRONG*%\n" + self.strokes
        self.unknown("track-net-attribute", **query)
        self.strokes = self.left + self.right
        self.block = self.block.replace("G54D10*", "%TO.N,KEY*%\nG54D10*")
        self.unknown("pour-net-outside", **query)

    def test_drift_partial_fills_and_different_plots_never_yield_bounds(self):
        self.unknown("full-vs-filtered", full_block=self.block.replace("X101600", "X101700"))
        self.native["frames"].append({"id":"orphan","net":"OTHER","layer":2,"linked":None})
        stamp(self.native)
        self.unknown("incomplete-source-bottom-pour")
        self.gap["anchors"][1]["a"] = [0,0]
        self.unknown("inventory-differs")
