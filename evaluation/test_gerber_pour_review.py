import copy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from review_pour_distance import inventory_digest, review_capture


class BoardReview(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        head = """G04 Layer: BottomLayer*
G04 Scale: 100 percent, Rotated: No, Reflected: No*
G04 Layer Configs: 2*
G04 Object Configs: OBJECTS*
%FSLAX45Y45*%
%MOMM*%
%ADD10C,0.100*%
%ADD11C,0.200*%
G75*
"""
        block = """G04 Copper Start*
G54D10*
G01X50000Y0D02*
G01X50000Y100000D01*
G04 Copper End*
"""
        self.filtered = head.replace("OBJECTS","CopperFilled")+block+"M02*\n"
        self.full = head.replace("OBJECTS","Track,CopperFilled")+block+"""G04 Track Start*
G54D11*
G01X0Y0D02*
G01X0Y100000D01*
G04 Track End*
M02*
"""
        revision = "1234"*16
        net = "PWR_NEG"
        witness = {"boardId":"PCB-one","designSha256":revision}
        self.obs = {"boardId":"PCB-one","sessionId":"isolated-fixture","normalizedRecordSha256":revision,
                    "captureStart":dict(witness),"captureEnd":dict(witness),"unit":"mil","pourNet":net,
                    "trace":{"id":"MY_LINE","net":"LED_SENSE","layer":2,"a":[0,0],"b":[0,39.37007874],
                             "widthMil":7.874015748}}
        fills = [{"id":"sub","fill":True,"width":0,"paths":[[0,0,"L",0,1,1,0,0,0]]}]
        self.obs["frames"] = [{"id":"frame","net":net,"layer":2,
                              "linked":{"parent":"frame","id":"result","layer":2,"fills":fills}}]
        self.obs["globalBottomPoured"] = [{"parent":"frame","id":"result","layer":2,"net":net,"fillCount":1}]
        self.stamp(self.obs)

    @staticmethod
    def stamp(observation):
        digest = inventory_digest(observation["frames"], observation["trace"])
        observation["observedFillInventorySha256"] = digest
        for label in ("captureStart", "captureEnd"):
            observation[label]["fillInventorySha256"] = digest

    def review(self, observation=None, filtered=None, full=None, **query):
        # The bytes and identities are recomputed even for deliberately conflicting captures.
        obj = copy.deepcopy(observation if observation is not None else self.obs)
        obj["gerber"] = {}
        for name, text in [("bottom-full.gbl",full or self.full),("bottom-copperfilled.gbl",filtered or self.filtered)]:
            raw = text.encode("ascii")
            (self.directory/name).write_bytes(raw)
            obj["gerber"][name] = {"sha256":sha256(raw).hexdigest(),"bytes":len(raw),"archiveMember":"Bottom.GBL",
                                   "options":{"unit":"mm","layers":[{"layerId":2,"isMirror":False}],
                                              "digitalFormat":{"integerNumber":4,"decimalNumber":5},
                                              "objects":None if name=="bottom-full.gbl" else ["CopperFilled"]}}
        (self.directory/"native.json").write_text(json.dumps(obj),encoding="utf8")
        args={"trace_id":"MY_LINE","trace_net":"LED_SENSE","pour_net":"PWR_NEG",**query}
        return review_capture(self.directory, **args)

    def test_generic_nets_and_decimal_native_to_plotted_registration(self):
        result=self.review()
        self.assertEqual(result["status"],"bounded",result)
        self.assertEqual((result["lowerNm"],result["upperNm"]),(350000,350000))
        self.assertEqual(result["plottedTrace"]["diameterNm"],200000)
        self.assertEqual(result["plottedTrace"]["endNm"],(0,1000000))
        self.assertEqual(result["pourFrames"][0]["parent"],"frame")

    def test_named_union_requires_exact_frame_and_global_net_associations(self):
        state=copy.deepcopy(self.obs)
        frame=copy.deepcopy(state["frames"][0])
        frame.update(id="B",net="VUSB")
        frame["linked"]["parent"]="B"
        state["frames"].append(frame)
        state["globalBottomPoured"].append({**state["globalBottomPoured"][0],"parent":"B","net":"VUSB"})
        state["additionalPourNets"]=["VUSB"]
        self.stamp(state)
        result=self.review(state,additional_pour_nets=["VUSB"])
        self.assertEqual(result["status"],"bounded",result)
        self.assertEqual(result["pourNets"],["PWR_NEG","VUSB"])
        self.assertNotIn("pourNet",result)
        self.assertEqual(self.review(state)["status"],"unknown")
        state["globalBottomPoured"][1]["net"]="PWR_NEG"
        self.assertEqual(self.review(state,additional_pour_nets=["VUSB"])["status"],"unknown")

    def test_arc_interior_witness_via_engineering_entry(self):
        old_copper = "G01X50000Y0D02*\nG01X50000Y100000D01*"
        new_copper = "G01X100000Y0D02*\nG03X0Y100000I-100000J0D01*"
        filtered = self.filtered.replace(old_copper, new_copper).replace("%ADD10C,0.100", "%ADD10C,0.020")
        full = self.full.replace(old_copper, new_copper).replace("%ADD10C,0.100", "%ADD10C,0.020")
        full = full.replace("%ADD11C,0.200", "%ADD11C,0.020").replace(
            "G01X0Y0D02*\nG01X0Y100000D01*", "G01X66000Y88000D02*\nG01X66600Y88800D01*")
        observation = copy.deepcopy(self.obs)
        observation["trace"].update(a=[660_000/25_400, 880_000/25_400], b=[666_000/25_400, 888_000/25_400],
                                    widthMil=20_000/25_400)
        fill = observation["frames"][0]["linked"]["fills"][0]
        radius = 1_000_000/254_000
        fill.update(fill=False, width=20_000/254_000, paths=[[radius, 0, "ARC", 90, 0, radius]])
        self.stamp(observation)
        result = self.review(observation, filtered, full)
        self.assertEqual(result["status"], "bounded", result)
        self.assertLessEqual(result["lowerNm"], 80_000)
        self.assertGreaterEqual(result["upperNm"], 80_000)
        self.assertLessEqual(result["upperNm"] - result["lowerNm"], 21)
        self.assertEqual(result["upperWitness"]["witness"], "bounded-point-on-arc")

    def test_reference_can_have_multiple_bound_frames_but_no_unlinked_or_foreign_region(self):
        more=copy.deepcopy(self.obs)
        extra=copy.deepcopy(more["frames"][0])
        extra.update(id="frame2")
        extra["linked"].update(parent="frame2")
        more["frames"].append(extra)
        more["globalBottomPoured"].append({**more["globalBottomPoured"][0], "parent":"frame2"})
        self.stamp(more)
        self.assertEqual(self.review(more)["status"],"bounded")
        for op in ("unlinked","foreign","missing-global","no-fills","foreign-parent"):
            with self.subTest(op=op):
                bad=copy.deepcopy(more)
                if op=="unlinked": bad["frames"][1]["linked"]=None
                elif op=="foreign": bad["frames"][1]["net"]="ABOVE"
                elif op=="missing-global": bad["globalBottomPoured"].pop()
                elif op=="no-fills": bad["globalBottomPoured"]=[]
                else: bad["frames"][1]["linked"]["parent"]="frame"
                self.assertEqual(self.review(bad)["status"],"unknown")

    def test_drift_identity_missing_old_receipt_and_crossed_trace_fail_closed(self):
        for op in ("board","hash","session","missing-end","actual-net","actual-id","same-net"):
            with self.subTest(op=op):
                bad=copy.deepcopy(self.obs)
                if op=="board":bad["captureEnd"]["boardId"]="wrong"
                elif op=="hash":bad["captureStart"]["designSha256"]="a"*64
                elif op=="session":bad["captureEnd"]["sessionId"]="different"
                elif op=="missing-end":bad.pop("captureEnd")
                elif op=="actual-net":bad["trace"]["net"]="OTHER"
                elif op=="actual-id":bad["trace"]["id"]="another-line"
                else:bad["trace"]["net"]="PWR_NEG"
                self.assertEqual(self.review(bad,trace_net="PWR_NEG" if op=="same-net" else "LED_SENSE")["status"],"unknown")

    def test_recorded_geometry_is_rehashed_against_both_capture_endpoints(self):
        for change in ("vertex", "trace", "end", "missing", "invalid"):
            with self.subTest(change=change):
                bad = copy.deepcopy(self.obs)
                if change == "vertex":
                    bad["frames"][0]["linked"]["fills"][0]["paths"][0][1] = 99
                elif change == "trace":
                    bad["trace"]["a"][0] = 0.000001
                elif change == "end":
                    bad["captureEnd"]["fillInventorySha256"] = "a"*64
                elif change == "missing":
                    del bad["captureStart"]["fillInventorySha256"]
                else:
                    bad["observedFillInventorySha256"] = "abcd"
                result = self.review(bad)
                self.assertEqual(result["status"], "unknown")
                self.assertNotIn("lowerNm", result)
                if change in ("vertex", "trace"):
                    self.assertEqual(result["reason"], "saved-trace-or-fill-inventory-differs")

    def test_no_filtered_drawing_outside_the_verified_block(self):
        added=self.filtered.replace("M02*", "G01X10Y10D03*\nM02*")
        result=self.review(filtered=added)
        self.assertEqual(result["status"],"unknown")
        self.assertEqual(result["reason"],"filtered-geometry-outside-copper-block")

    def test_final_defined_aperture_selection_does_not_change_plotted_copper(self):
        selected = "G54D10*"
        expected = self.review()
        actual = self.review(filtered=self.filtered.replace("M02*",selected+"\nM02*"))
        self.assertEqual((actual["status"],actual["lowerNm"],actual["upperNm"]),
                         (expected["status"],expected["lowerNm"],expected["upperNm"]))
        for bad in (self.filtered.replace("M02*","G54D9999*\nM02*"),
                    self.filtered.replace("G04 Copper Start*",selected+"\nG04 Copper Start*"),
                    self.filtered.replace("M02*","%LPC*%\nM02*")):
            self.assertEqual(self.review(filtered=bad)["status"],"unknown")

    def test_supported_plot_net_attributes_must_agree_with_sdk_identities(self):
        def pour_attribute(plot, net):
            return plot.replace("G04 Copper Start*", "G04 Copper Start*\n%TO.N," + net + "*%").replace(
                "G04 Copper End*", "%TD.N*%\nG04 Copper End*")

        for fill_net, track_net, status in (("PWR_NEG", "LED_SENSE", "bounded"), ("OTHER", "LED_SENSE", "unknown"),
                                             ("PWR_NEG", "OTHER", "unknown")):
            with self.subTest(fill=fill_net, track=track_net):
                full = pour_attribute(self.full, fill_net).replace("G04 Track Start*",
                                                                   "G04 Track Start*\nG04 #@! TO.N," + track_net + "*")
                result = self.review(filtered=pour_attribute(self.filtered, fill_net), full=full)
                self.assertEqual(result["status"], status, result)

    def test_conflicting_plots_apertures_duplicate_target_and_graphics_state(self):
        for a,b in [("G01X50000Y100000D01*","G01X40000Y100000D01*"),
                    ("%ADD10C,0.100*", "%ADD10C,0.200*"), ("G04 Track Start*","G91*\nG04 Track Start*"),
                    ("G04 Track Start*","G70*\nG04 Track Start*"), ("G04 Track Start*","G36*\nG04 Track Start*"),
                    ("G04 Track Start*","unexpected*\nG04 Track Start*"),
                    ("G01X0Y0D02*", "G01X0Y0D01*"),
                    ("G04 Track End*","G01X0Y0D02*\nG01X0Y100000D01*\nG04 Track End*"),
                    ("G04 Layer: BottomLayer*","G04 Layer: TopLayer*")]:
            with self.subTest(a=a):
                self.assertEqual(self.review(full=self.full.replace(a,b))["status"],"unknown")


if __name__=="__main__":
    unittest.main()
