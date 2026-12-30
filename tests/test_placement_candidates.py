"""Replay the four-layer ECO fixture without moving anything in the editor."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".agents/skills/place-interface-group/scripts/placement_candidates.py"
FIXTURE = ROOT / "tests/cases/eco-4l/bank/claude/output/model-south-east.json"


class Placement(unittest.TestCase):
    def setUp(self):
        raw = json.loads(FIXTURE.read_bytes())
        self.snapshot = raw["reads"][0]["observation"]
        self.expected = [{k:v for k,v in row.items() if k != "ref"} for row in raw["answer"]["moves"]]
        # Synthetic envelopes for this offline comparison, not measured assembly allowances.
        self.plan = dict(boardId=self.snapshot["boardId"], bounds=[0,0,1600,600], obstacles=[[100,250,350,500]],
                         moving={"J2":[1070,290,1250,470],"R1":[640,300,740,360],"R2":[640,400,740,460]},
                         dx=[40,40,1], dy=[-110,-110,1],
                         pairs=[["R1","1","J1","1","UART_TX_DUT"],["R2","1","J1","2","UART_RX_DUT"]])

    def solve(self, code=0):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [Path(tmp)/name for name in ("snapshot.json","plan.json")]
            for path, data in zip(paths, (self.snapshot,self.plan)):
                path.write_text(json.dumps(data))
            proc = subprocess.run([sys.executable, str(SCRIPT), *paths], capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, code, proc.stderr or proc.stdout)
            return json.loads(proc.stdout)

    def test_historical_signed_offset_and_group_identity(self):
        result = self.solve()
        self.assertEqual(result["best"][0]["moves"], self.expected)
        self.assertEqual(result["best"][0]["deltaMil"], [40,-110])
        self.assertEqual(result["grid"]["eligible"], 1)
        self.assertEqual(result["baseline"]["straightMil"], [497.8,382.8])

    def test_boundary_contact_and_no_grid_candidate(self):
        self.plan.update(dx=[-30,30,10], dy=[0,0,1], obstacles=[*self.plan["obstacles"],[590,300,620,335]])
        result = self.solve()
        self.assertEqual(result["best"][0]["deltaMil"], [-20,0])
        self.assertEqual(result["grid"], {"blocked":1,"eligible":6,"outside":0})
        self.plan["bounds"] = [0,0,850,500]
        self.assertEqual(self.solve(1)["status"], "no-grid-candidate")

    def test_moved_anchor_cannot_hide_behind_stale_keepaway(self):
        part = self.snapshot["components"][0]
        for point in [part,*part["pins"]]:
            point["x"] += 537.8
            point["y"] -= 110
        self.assertIn("fixed pad",self.solve(2)["reason"])

    def test_invalid_inputs_are_not_authority_to_move(self):
        for changes in ({"boardId":"stale"}, {"pairs":[["R1","2","J1","1","UART_TX_DUT"]]},
                        {"dx":[0,100,0]}, {"dy":[0,1000000,.001]}, {"moving":{"J1":[0,0,400,500]}},
                        {"obstacles":None}, {"dx":[True,0,1]}, {"moving":{"R1":[0,0,10,10]}}):
            with self.subTest(changes=changes):
                original = self.plan
                self.plan = {**original, **changes}
                self.assertEqual(self.solve(2)["status"], "invalid")
                self.plan = original
