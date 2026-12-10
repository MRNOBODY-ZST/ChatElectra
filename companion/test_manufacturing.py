import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile
from manufacturing import audit, drill_holes


class FabricationReview(unittest.TestCase):
    def setUp(self):
        directory=TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder=Path(directory.name)
        self.expected=self.folder/"approved.csv"
        self.expected.write_text("Designator,Manufacturer part,Footprint\nU1,TestPart,TQFP\n")
        (self.folder/"eda-bom.csv").write_text("Quantity\tDesignator\tManufacturer Part\tFootprint\n1\tU1\tTestPart\tTQFP\n",encoding="utf-16")
        (self.folder/"pick-and-place.csv").write_text("Designator\tLayer\tRotation\tRef X\tRef Y\tFootprint\nU1\tB\t270\t2.54mm\t5.08mm\tTQFP\n",encoding="utf-16")
        with zipfile.ZipFile(self.folder/"gerber.zip","w") as z:
            for suffix in ("GTL","GBL","GKO"):
                z.writestr("layer."+suffix,"%MOMM*%\nX100Y200D01*\nM02*\n")
            self.drill=";TYPE=NON_PLATED\nM48\nMETRIC,LZ\nT01C1.0\n%\nG90\nT01\nX2.54Y5.08\nM30"
            z.writestr("NPTH.DRL",self.drill)
        self.board={"boardId":"board","unit":"mil","copperLayerIds":[1,2],
                    "components":[{"designator":"U1","layer":2,"rotation":-90,"x":100,"y":200}],
                    "nonPlatedRoundHolesMil":[[100,200,1/0.0254]]}

    def test_metric_reopen_and_side(self):
        result=audit(self.folder,self.expected,self.board)
        self.assertEqual(result["status"],"passed")
        self.assertEqual(result["npthMm"],[(2.54,5.08,1)])

    def test_position_rotation_side_and_mechanical_regressions(self):
        for key,value in [("layer",1),("rotation",0),("x",0),("designator","U2")]:
            changed=json.loads(json.dumps(self.board))
            changed["components"][0][key]=value
            with self.subTest(key=key), self.assertRaises(ValueError):
                audit(self.folder,self.expected,changed)
        self.board["nonPlatedRoundHolesMil"][0][2]+=10
        with self.assertRaisesRegex(ValueError,"NPTH"):
            audit(self.folder,self.expected,self.board)

    def test_implicit_drill_units_and_slots_need_another_reader(self):
        for record in ("X2540Y5080","X2.54Y5.08G85X3.0Y6.0"):
            with self.assertRaisesRegex(ValueError,"Unsupported drill record"):
                drill_holes(self.drill.replace("X2.54Y5.08",record))
