"""Run the normal user-facing pour-clearance CLI on a fresh, reopened BMP280 research copy."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from holdout import MANIFEST, ROOT, digest, get_board, inspect_eagle
from import_live import hidden, import_project
from probe_bmp280_rebuild import compare_fresh, launch
from probe_poured import copy_native_project, directory_digest
from run_native import eagle_import_rules


def trial(work, output, receipt):
    board=next(b for b in MANIFEST["boards"] if b["id"]=="bmp280")
    original=get_board(board,Path(os.environ["LOCALAPPDATA"])/"ChatElectra"/"holdout-v1",False)
    payload=inspect_eagle(original,"CS")[2].encode()
    frozen=next(b for b in json.loads((ROOT/"holdout-native-import.json").read_bytes())["boards"] if b["id"]=="bmp280")
    if digest(payload)!=frozen["maskedSha256"]:raise ValueError("Unexpected source mask")
    receipt["maskedSha256"]=digest(payload)
    seed=json.loads(subprocess.check_output(["node",str(ROOT.parent/"extension/scripts/routing-benchmark.mjs"),
                                            "--export",str(work/"seed")],encoding="utf8"))
    with hidden(Path(seed["projectPath"])) as converter:
        project=import_project(work,converter,work/"mask",payload,".brd")
    clone,before=copy_native_project(work/"mask",project,work/"copy")
    receipt["sourceDirectorySha256"]=before
    try:
        settings={"net":"CS","layer":2,"sourceAnnulus":eagle_import_rules(payload,"CS"),"mode":"R&D-user-entry"}
        first=launch(work,clone,{**settings,"controlArm":"masked"})
        pcb=first["sourceBoardId"]; trace=first["created"]["id"]
        receipt.update(boardId=pcb,traceId=trace,bridge=first["bridge"])
        # Start a new, independent session. Load the release extension exactly as for other
        # hidden fixtures; keep that same, reopened board active throughout the real user CLI.
        with hidden(clone) as session:
            receipt.update(sessionId=session,sessionClosed=False,phase="verify-fresh-project")
            config=work/"reopen.json"
            config.write_text(json.dumps({**settings,"directory":str(work),"session":session,"controlReopen":pcb}),encoding="utf8")
            process=subprocess.run(["node",str(ROOT/"native_baseline.mjs"),str(config)],capture_output=True,
                                   encoding="utf8",errors="replace",timeout=150,check=True)
            reopened=json.loads(process.stdout)
            if reopened["status"]!="diagnostic":raise ValueError("Failed to reopen saved control: "+str(reopened))
            receipt.update(compare_fresh(first["observed"]["reopened"],reopened["read"]))
            if not receipt["freshReadVerified"]:raise ValueError("Saved project readback disagrees")
            receipt["savedDesignSha256"]=reopened["read"]["normalizedRecordSha256"]
            receipt["phase"]="normal-cli"
            common=["--trace-id",trace,"--trace-net","CS","--pour-net","GND"]
            process=subprocess.run(["python",str(ROOT/"capture_pour_clearance.py"),"capture","--session",session,
                                    "--board-id",pcb,*common],cwd=output,capture_output=True,encoding="utf8",errors="replace",timeout=360)
            live=receipt["live"]=json.loads(process.stdout)
            receipt["captureExitCode"]=process.returncode
            if "captureDir" in live:
                if Path(live["captureDir"]).resolve()!=(output/"capture").resolve():raise ValueError("Wrong evidence output directory")
                live["captureDir"]="capture"
        receipt["sessionClosed"]=True  # hidden() verifies the native close acknowledgement.
        if receipt["captureExitCode"]!=0:raise ValueError("User capture returned "+str(live.get("reason",live.get("status"))))
        receipt["phase"]="offline-cli"
        process=subprocess.run(["python",str(ROOT/"review_pour_distance.py"),"capture",*common],cwd=output,
                               capture_output=True,encoding="utf8",errors="replace",timeout=120)
        replay=json.loads(process.stdout)
        receipt["offlineExitCode"]=process.returncode
        receipt["offlineReportMatches"]=replay=={k:v for k,v in live.items() if k!="captureDir"}
        receipt["captureMatchesReopenedDesign"]=receipt["savedDesignSha256"]==live.get("designSha256")
        if process.returncode!=0 or replay["status"]!="bounded" or not receipt["offlineReportMatches"] or not receipt["captureMatchesReopenedDesign"]:
            raise ValueError("Capture does not reproduce on an independently invoked offline CLI")
        receipt["phase"]="completed"
    finally:
        receipt["sourceDirectoryAfterSha256"]=directory_digest(work/"mask")[0]
        if receipt["sourceDirectoryAfterSha256"]!=before:raise ValueError("Source project changed")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new_output_directory",type=Path)
    args=parser.parse_args()
    output=args.new_output_directory.resolve()
    output.mkdir(parents=True,exist_ok=False)
    receipt={"runnerRevision":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),"phase":"prepare-scratch-copy"}
    try:
        with tempfile.TemporaryDirectory(prefix="ce-holdout-native-") as temp:
            trial(Path(temp),output,receipt)
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as exc:
        receipt["error"]=str(exc)
    with (output/"live-entry-1.json").open("x",encoding="utf8",newline="\n") as f:
        json.dump(receipt,f,indent=2,ensure_ascii=False);f.write("\n")
    print(json.dumps({"phase":receipt["phase"],"error":receipt.get("error")}))
    return int("error" in receipt)


if __name__=="__main__":
    raise SystemExit(main())
