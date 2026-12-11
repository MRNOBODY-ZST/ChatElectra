"""Tests use LCEDA-style syntax; generated shapes are synthetic, never a BMP280 measurement."""
import unittest

from gerber_pour import parse_bottom_pour, parse_outer_pour


HEADER = """G04 Layer: BottomLayer*
G04 EasyEDA Pro v4.1.128, 2026-12-10 21:28:46*
G04 Scale: 100 percent, Rotated: No, Reflected: No*
G04 Object Configs: CopperFilled*
G04 Layer Configs: 2*
%FSLAX45Y45*%
%MOMM*%
%ADD10C,0.254*%
G75*
G54D10*
"""


def layer(body, header=HEADER):
    return parse_bottom_pour((header + body + "\nM02*\n").encode("ascii"))


def rect(a, b):
    return "\n".join([f"G01X{a}Y{a}D02*", f"G01X{b}Y{a}D01*", f"G01X{b}Y{b}D01*",
                      f"G01X{a}Y{b}D01*", f"G01X{a}Y{a}D01*"])


class GerberPour(unittest.TestCase):
    def test_top_requires_consistent_side_in_headers_selection_and_filefunction(self):
        top = HEADER.replace("BottomLayer", "TopLayer").replace("Layer Configs: 2", "Layer Configs: 1")
        end = "G01X2Y3D03*\nM02*\n"
        attribute = "%TF.FileFunction,Copper,L1,Top,Signal*%\n"
        self.assertEqual(parse_outer_pour((top + attribute + end).encode(), 1)["layer"], "TopLayer")
        for contradictory in (top.replace("TopLayer", "BottomLayer") + end,
                              top.replace("Layer Configs: 1", "Layer Configs: 2") + end,
                              top + attribute.replace("L1,Top", "L2,Bot") + end):
            self.assertEqual(parse_outer_pour(contradictory.encode(), 1)["status"], "unknown")
        self.assertEqual(parse_bottom_pour((top + attribute + end).encode())["status"], "unknown")

    def test_grid_round_draw_full_circle_and_flash(self):
        cap = layer("G01X100000Y-50000D02*\nG01X200000D01*\n"
                    "G03X100000Y50000I-100000J0D01*\nG02I100000J0D01*\nG01X0Y0D03*")
        self.assertEqual(cap["status"], "parsed", cap)
        line, arc, circle, flash = cap["objects"]
        self.assertEqual(line["startNm"], (1_000_000, -500_000))
        self.assertEqual(line["diameterNm"], 254_000)
        self.assertEqual(arc["centerNm"], (1_000_000, -500_000))
        self.assertFalse(arc["clockwise"])
        self.assertTrue(circle["clockwise"] and circle["fullCircle"])
        self.assertEqual(flash["centerNm"], (0, 0))
        self.assertIsNone(line["net"])

    def test_clear_hole_and_refill_follow_order(self):
        result = layer("G36*\n" + rect(0, 50000) + "\nG37*\n%LPC*%\nG36*\n" + rect(10000, 40000) +
                       "\nG37*\n%LPD*%\nG01X20000Y20000D03*")
        self.assertEqual(result["status"], "parsed", result)
        self.assertEqual([(x["shape"], x["polarity"]) for x in result["objects"]],
                         [("region","dark"), ("region","clear"), ("circle-flash","dark")])

    def test_multiple_contours_fill_independently_and_attributes_expire(self):
        result = layer("G04 #@! TO.N,GND*\nG36*\n" + rect(0, 50000) + "\n" + rect(10000, 40000) +
                       "\nG37*\n%TD.N*%\nG01X0Y0D03*")
        self.assertEqual(result["status"], "parsed", result)
        self.assertEqual([(v["shape"],v["polarity"],v["net"]) for v in result["objects"]],
                         [("region","dark","GND"),("region","dark","GND"),("circle-flash","dark",None)])

    def test_unsupported_geometry_never_yields_partial_solids(self):
        for invalid in ["%IPNEG*%", "%AMfoo*%", "G74*", "G54D11*", "%MOIN*%",
                        "G36*\nG01X0Y0D02*\nG01X1Y2D01*\nG37*",
                        "G36*\nG01X0Y0D02*\nG02X1000Y1000I1000J0D01*\nG37*",
                        "G01X100Y0D02*\nG03X205Y100I0J100D01*",
                        "%TF.FileFunction,Copper,L1,Top*%", "%TO.N,GND,CS*%"]:
            with self.subTest(invalid=invalid):
                report = layer("G01X20Y10D03*\n" + invalid)
                self.assertEqual(report["status"], "unknown")
                self.assertNotIn("objects", report)

    def test_header_must_bind_export_to_bottom_pour_only(self):
        for replace, value in [("BottomLayer", "TopLayer"), ("CopperFilled", "Pad,Via,Track,CopperFilled"),
                               ("Reflected: No", "Reflected: Yes"), ("FSLAX45Y45", "FSLIX45Y45"),
                               ("Layer Configs: 2", "Layer Configs: 1")]:
            with self.subTest(replace=replace):
                self.assertEqual(layer("G01X0Y0D03*", HEADER.replace(replace,value))["status"], "unknown")

    def test_bad_region_crossing_and_repeated_vertex_rejected(self):
        for points in [(0,0,20,30,40,0,0,20,0,0), (0,0,20,0,20,20,20,0,0,20,0,0)]:
            commands = ["G36*", "G01X0Y0D02*"] + [f"G01X{a}Y{b}D01*" for a,b in zip(points[2::2],points[3::2])] + ["G37*"]
            self.assertEqual(layer("\n".join(commands))["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
