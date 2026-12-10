"""Read and replay the projected KEY1 gap on the unchanged masked source PCB."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import tempfile

from holdout import ROOT, digest
from import_live import hidden
from probe_keygle import convert, snapshot
from probe_poured import copy_native_project, directory_digest
from probe_user_pour_entry import workbench


def run(work, output, raw, report):
    proof = json.loads((ROOT/"native-holdout"/"mask-preflight.json").read_bytes())
    if digest(raw) != proof["maskedSha256"]:
        raise ValueError("Input archive differs from frozen masked Key-Gle")
    report.update(maskedSha256=digest(raw), phase="convert-source")
    project = convert(work,raw)
    clone, baseline = copy_native_project(work/"converted",project,work/"independent")
    report["sourceConvertedSha256"] = baseline
    pcb = json.loads((ROOT/"native-holdout"/"preflight.json").read_bytes())["project"]["pcbUuid"]
    try:
        with hidden(clone) as session:
            report["phase"] = "read-masked-pcb"
            config = work/"snapshot.json"
            config.write_text(json.dumps({"work":str(work),"session":session,"nets":["KEY1"],"wantedBoardId":pcb}))
            proc = subprocess.run(["node",str(ROOT/"keygle-snapshot.mjs"),str(config)],capture_output=True,
                                  encoding="utf8",errors="replace",timeout=180)
            if proc.returncode:
                raise ValueError(proc.stderr[-1200:].replace(str(work),"<isolated-project>"))
            src = json.loads(proc.stdout)
            if src["ratlineCalculation"] != "active" or len(src["rats"]) != 1 or src["rats"][0]["net"] != "KEY1":
                raise ValueError("The masked source must exhibit precisely one active KEY1 ratline")
            gap = src["rats"][0]
            report.update(bridge=src["bridge"], sourcePcb=src["boardId"], sourceDesignSha256=src["normalizedRecordSha256"],
                          sourceRat=gap, sourcePcbRecordCount=src["normalizedRecordCount"], sourceDrc=len(src["drc"]))
            query = {"boardId":pcb, "designSha256":src["normalizedRecordSha256"], "net":"KEY1", "startId":gap["startId"],
                     "endId":gap["endId"], "pourNet":"GND", "additionalPourNets":["VUSB"]}
            report["phase"] = "preview-gap-with-official-mcp"
            live, report["liveMcp"] = workbench(output,{"session":session,**query},"preview_gap_pour_clearance")
            report["live"] = live
        report["sessionClosed"] = True
        report["phase"] = "reopen-same-source"
        after = snapshot(work,clone,["KEY1"],pcb)
        def rows(items):
            return Counter(json.dumps(item,sort_keys=True) for item in items)
        report["sourceChecks"] = {"sameBoardId":src["boardId"] == after["boardId"] == pcb,
            "sameDesign":src["normalizedRecordSha256"] == after["normalizedRecordSha256"],
            "sameRecords":src["recordHashes"] == after["recordHashes"],
            "sameCopper":rows(src["lines"]) == rows(after["lines"]),
            "sameDrc":rows(src["drc"]) == rows(after["drc"]),
            "sameActiveRats":after["ratlineCalculation"] == "active" and rows(src["rats"]) == rows(after["rats"])}
        if not all(report["sourceChecks"].values()):
            raise ValueError("Source board changed during preview")
        if live.get("status") != "bounded":
            raise ValueError(live.get("reason","unknown"))
        report["phase"] = "replay-with-host-closed"
        replay, report["offlineMcp"] = workbench(output,{"captureId":live["captureId"],**query},"preview_gap_pour_clearance")
        report["identicalOfflineReplay"] = replay == live
        if replay.get("status") != "bounded" or replay != live:
            raise ValueError("Offline and online gap previews differ")
        report.update(phase="completed",status="bounded")
    finally:
        report["sourceConvertedAfterSha256"] = directory_digest(work/"converted")[0]
        if report["sourceConvertedAfterSha256"] != baseline:
            raise ValueError("Isolated conversion baseline changed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--masked", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True,exist_ok=False)
    report = {"status":"incomplete", "runnerRevision":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()}
    try:
        with tempfile.TemporaryDirectory(prefix="ce-keygle-") as temp:
            run(Path(temp),output,args.masked.read_bytes(),report)
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        report["reason"] = str(error)
    report["archiveAfterSha256"] = digest(args.masked.read_bytes())
    if report["archiveAfterSha256"] != report.get("maskedSha256"):
        report.update(status="incomplete",reason="source archive changed")
    (output/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(json.dumps({k:report[k] for k in ("status","phase","reason") if k in report},ensure_ascii=True))
    raise SystemExit(report["status"] != "bounded")
