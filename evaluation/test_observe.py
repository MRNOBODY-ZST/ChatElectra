import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from finish_series import PINS, ledger
from holdout import ROOT
from observe_native import describe, run_frozen
from trial_phases import furthest


class FrozenObserver(unittest.TestCase):
    def test_cold_tree_and_solver_are_reported_separately(self):
        tree=[{"phase":"first-board-tree-read"}]
        self.assertEqual(describe({"reason":"native-attempt-error"},tree),"initial-board-tree-request-ended-with-error")
        self.assertEqual(describe({"job":{"jobId":"j"}},tree),"native-job-acknowledged")
        self.assertEqual(describe({"reason":"model-call-timeout"},tree),"harness-process-timeout")
        error={"status":"timeout","reason":"native-attempt-error"}
        self.assertEqual(furthest(error,None),"stage-unknown")
        self.assertEqual(furthest(error,{"classification":"initial-board-tree-request-ended-with-error"}),
                         "initial-board-tree-request-ended-with-error")
        self.assertEqual(furthest({"reopenedRats":0,"copyBoardId":"copy","job":{"jobId":"j"}},None),
                         "saved-copy-reopened")
        self.assertEqual(furthest({"plannerStatus":"unsupported"},None),"planner-returned")

    def test_unchanged_child_and_recorded_setup_retry_offline(self):
        with TemporaryDirectory() as t:
            root=Path(t)
            src=root/"evaluation"
            src.mkdir()
            output=root/"out"
            mock=src/"native_baseline.mjs"
            mock.write_text("""import {writeFileSync} from 'node:fs';
            import path from 'node:path';const dir=path.dirname(process.argv[2]);
            writeFileSync(path.join(dir,'readback.js'),'return await eda.dmt_Pcb.getAllPcbsInfo()');
            await new Promise(r=>setTimeout(r,650));
            console.log(JSON.stringify({status:'timeout',reason:'native-attempt-error'}));""",encoding="utf8")
            cfg=root/"args.json"
            cfg.write_text(json.dumps({"mode":"R0-native","directory":str(root)}))
            runner=src/"run_native.py"
            runner.write_text("import json, subprocess, sys\nfrom pathlib import Path\n"
                f"w=Path({str(root/'setup')!r})\nif not w.exists():\n w.touch()\n raise RuntimeError('setup timeout')\n"
                f"subprocess.run(['node',{str(mock)!r},{str(cfg)!r}],capture_output=True,text=True,check=True)\n"
                "if w.with_suffix('.close').exists():\n out=Path(sys.argv[sys.argv.index('--out')+1])\n"
                " (out/'mock-R0-native-1.json').write_text(json.dumps(dict(board='mock',mode='R0-native',trial=1)))\n"
                " raise PermissionError('directory cleanup failed')\n",encoding="utf8")
            for options in (["init","-q"],["add","evaluation/run_native.py"],
                            ["-c","user.email=fixture@example.invalid","-c","user.name=fixture","commit","-qm","fixture"]):
                subprocess.run(["git",*options],cwd=root,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            # Prove the observer executes the committed bytes.
            runner.write_text("raise RuntimeError('modified checkout')\n")
            run_frozen(root,["--board","mock","--mode","R0-native","--out",str(output),"--trials","1","--resume"])
            side=json.loads((output/"stages/mock-R0-native-1.json").read_text())
            self.assertEqual(side["classification"],"initial-board-tree-request-ended-with-error")
            self.assertEqual(len(list((output/"stages").glob("setup-*.json"))),1)
            self.assertEqual(side["nativeStatus"],"timeout")
            raw=output/"stages/mock-R0-native-1.raw"
            self.assertEqual(json.loads(raw.read_bytes()),{"status":"timeout","reason":"native-attempt-error"})
            (root/"setup.close").touch()
            second=root/"second"
            with self.assertRaises(PermissionError):
                run_frozen(root,["--board","mock","--mode","R0-native","--out",str(second),"--trials","1","--resume"])
            trace=json.loads((second/"stages/mock-R0-native-1.json").read_bytes())
            self.assertEqual(trace["afterReceiptError"]["type"],"PermissionError")
            self.assertFalse(list((second/"stages").glob("setup-*.json")))

    def test_ledger_verifies_existing_receipts_before_adding_more(self):
        boards=json.loads((ROOT/"holdout-preflight.json").read_bytes())["boards"]
        board=boards[0]
        with TemporaryDirectory() as t:
            output=Path(t)
            group=output/f"{board['id']}-r0"
            (group/"stages").mkdir(parents=True)
            (group/"stages"/"observation.json").write_text("{}")
            self.assertEqual(sum(s["observed"] for s in ledger(output,boards)),0)
            data={"board":board["id"],"mode":"R0-native","trial":1,"runnerRevision":PINS[0],
                  "maskedSha256":board["maskedSha256"],"status":"timeout","wallSeconds":120.1}
            receipt=group/f"{board['id']}-R0-native-1.json"
            receipt.write_text(json.dumps(data))
            self.assertEqual(ledger(output,boards)[0]["timeout"],1)
            before=(output/"runs.json").read_bytes()
            receipt.write_text(json.dumps({**data,"reason":"changed"}))
            with self.assertRaisesRegex(ValueError,"hash"):
                ledger(output,boards)
            self.assertEqual((output/"runs.json").read_bytes(),before)
