import math
from pathlib import Path
import unittest

from gerber_pour import Unsupported, parse_bottom_pour
from gerber_pour_distance import arc_quadrants, audit, measure, region_sq, sector_box
from test_gerber_pour import HEADER, layer


class Distance(unittest.TestCase):
    def test_capture_matches_whole_round_trace_and_ordered_copper_block(self):
        directory = Path(__file__).parent / "rule-regression/bmp280-copper-capture"
        result = audit(directory)
        self.assertTrue(result["copperBlockIdentical"])
        self.assertEqual(result["registeredFullTrackLine"], 884)
        self.assertEqual(result["sourceGroundFrame"], "ie1")
        self.assertEqual(result["objectCounts"], {"region":1, "round-line":43, "round-arc":61})
        self.assertEqual(result["upperWitness"]["sourceLine"],745)
        self.assertGreater(result["lowerNm"], 8 * 25400)
        self.assertLessEqual(result["lowerNm"], result["upperNm"])
        self.assertEqual(result["upperNm"], 205740)
        self.assertLessEqual(result["upperNm"] - result["lowerNm"], 20)
        geometry = parse_bottom_pour((directory / "bottom-copperfilled.gbl").read_bytes())
        self.assertEqual(len(geometry["objects"][0]["holesNm"]), 4)

    def test_cut_in_void_and_its_boundary(self):
        # One horizontal bridge from the left border to the rectangular hole.
        ring = [(0,0),(60,0),(60,60),(0,60),(0,20),(20,20),
                (20,40),(40,40),(40,20),(20,20),(0,20),(0,0)]
        cmds=["G36*","G01X0Y0D02*","G01X0Y0D01*"]
        cmds += [f"G01X{x}Y{y}D01*" for x,y in ring[1:]]
        geometry=layer("\n".join([*cmds,"G37*"]))
        self.assertEqual(geometry["status"],"parsed",geometry)
        shape=geometry["objects"][0]
        self.assertEqual(len(shape["holesNm"]),1)
        for a,b,expected in [((250,300),(350,300),2500), ((50,300),(150,300),0),
                             ((300,300),(500,300),0)]:
            n,d=region_sq(a,b,shape["boundaryNm"],shape["holesNm"])
            self.assertEqual(n/d,expected)

    def test_reverse_major_arc_wrap_and_full_circle(self):
        for cw,count in ((False,1),(True,3)):
            obj={"startNm":(1000,0),"endNm":(0,1000),"centerNm":(0,0),"clockwise":cw,"fullCircle":False}
            self.assertEqual(len(arc_quadrants(obj)),count)
        obj.update(endNm=(1000,0),fullCircle=True)
        self.assertEqual(len(arc_quadrants(obj)),4)

    def test_sector_contains_the_whole_monotone_annulus(self):
        a,b=(3,4),(1,5)
        box=sector_box((0,0),a,b,(1000**2,1003**2))
        for t in range(1001):
            angle=math.atan2(a[1],a[0]) + t/1000*(math.atan2(b[1],b[0])-math.atan2(a[1],a[0]))
            for radius in (1000,1003):
                x,y=radius*math.cos(angle),radius*math.sin(angle)
                self.assertLessEqual(box[0],x+1e-9)
                self.assertLessEqual(box[1],y+1e-9)
                self.assertGreaterEqual(box[2],x-1e-9)
                self.assertGreaterEqual(box[3],y-1e-9)

    def test_unknown_for_clear_operations_while_trace_caps_are_counted(self):
        geom = layer("G01X0Y0D02*\nG01X0Y100000D01*")
        res = measure(geom, (-200000,-300000),(-200000,-200000), 100000)
        expected=math.hypot(200000,200000)-177000
        self.assertLessEqual(res["lowerNm"],expected)
        self.assertGreaterEqual(res["upperNm"],expected)
        clear = layer("%LPC*%\nG01X0Y0D03*")
        with self.assertRaisesRegex(Unsupported,"mixed-polarity"):
            measure(clear,(0,0),(500,0),10)


if __name__=="__main__":
    unittest.main()
