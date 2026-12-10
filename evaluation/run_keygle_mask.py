"""Qualify a frozen independently masked Key-Gle archive, then run one official-bridge R1 trial."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import tempfile
import time
from uuid import uuid4

from holdout import ROOT, digest
from import_live import hidden
from probe_keygle import convert, snapshot, source_comparison
from probe_whole_board_copy import owner, read_pages
from probe_poured import copy_native_project, directory_digest
from capture_pour_clearance import capture_and_review

CASE = ROOT / "native-holdout"
TIME_LIMIT = 120


def record_delta(before, after):
    a,b = before["recordHashes"],after["recordHashes"]
    return {"added":[json.loads(k) for k in sorted(b.keys()-a.keys())],
            "removed":[json.loads(k) for k in sorted(a.keys()-b.keys())],
            "changed":[json.loads(k) for k in sorted(a.keys()&b.keys()) if a[k]!=b[k]]}


def same_ends(a,b):
    return len(a)==len(b)==2 and all(abs(x-y)<=0.001 for p,q in zip(sorted(a),sorted(b)) for x,y in zip(p,q))


def endpoints(line):
    return [line["a"],line["b"]]


def touches_anchor(anchor, point):
    return any(abs(x-point["x"])<=0.001 and abs(y-point["y"])<=0.001 for x,y in endpoints(anchor))


def qualify(original, masked, net, layer):
    missing=set(r["id"] for r in original["lines"])-set(r["id"] for r in masked["lines"])
    reference=next((r for r in original["lines"] if r["id"] in missing),None) if len(missing)==1 else None
    rats=[r for r in masked["rats"] if r["net"]==net]
    rat=rats[0] if len(rats)==1 else {}
    tip=lambda p:[p["x"],p["y"]]
    nodes={r["id"]:r for r in masked["lines"]}
    anchors=[nodes.get(rat.get(k)) for k in ("startId","endId")]
    diff=record_delta(original,masked)
    checks={"sameBoardId":original["boardId"]==masked["boardId"],
            "sameRules":original["ruleHash"]==masked["ruleHash"],
            "onlyRemovedOneLine":bool(reference) and diff=={"added":[],"changed":[],"removed":[{"id":reference["id"],"type":"LINE"}]},
            "originalConnected":not original["rats"], "oneCurrentGap":len(rats)==len(masked["rats"])==1,
            "sameLayerNetAndWidth":bool(reference) and reference["net"]==net and reference["layer"]==layer and not reference["locked"] and
              all(a and a["net"]==net and a["layer"]==layer and abs(a["width"]-reference["width"])<=0.001 for a in anchors),
            "gapAtMissingEndpoints":bool(rat and reference) and same_ends(endpoints(reference),[tip(rat["start"]),tip(rat["end"])]),
            "gapAtTwoDistinctAnchors":bool(rat and all(anchors) and anchors[0]["id"]!=anchors[1]["id"]) and
              all(touches_anchor(anchor,rat[k]) for k,anchor in zip(("start","end"),anchors))}
    return checks,diff,reference


def solver(work,clone,board_id,net,layer,mode):
    with hidden(clone) as session:
        cfg=work/"solver.json"
        cfg.write_text(json.dumps({"work":str(work),"session":session,"boardId":board_id,"net":net,"layer":layer,
                                   "mode":mode,"requestId":"native-keygle-"+uuid4().hex}),encoding="utf8")
        result=subprocess.run(["node",str(ROOT/"keygle-route.mjs"),str(cfg)],capture_output=True,encoding="utf8",errors="replace",timeout=TIME_LIMIT)
        if result.returncode:raise RuntimeError(result.stderr.replace(str(work),"<masked-project>")[-1100:])
        return json.loads(result.stdout)


def drc_new(before, after):
    keys=lambda rows:Counter(json.dumps(row,sort_keys=True) for row in rows)
    return [json.loads(k) for k in (keys(after)-keys(before)).elements()]


def trial(work, raw, original, meta, net, layer, report, capture_dir=None):
    project=convert(work,raw)
    clone,source_hash=copy_native_project(work/"converted",project,work/"independent")
    report["maskedConvertedDirectorySha256"]=source_hash
    try:
        report["phase"]="qualify-masked-native-readback"
        masked=report["maskedHost"]=snapshot(work,clone,[net])
        paired=report["mode"]=="R&D-direct-gap-paired-board"
        if paired:
            report["sourcePagesBefore"]=read_pages(work,clone,owner(masked["projectLinks"]))
        comparisons=report["maskToHost"]=source_comparison(meta,raw,masked)
        checks,diff,reference=qualify(original,masked,net,layer)
        checks["maskLineInventoryMatches"]=comparisons["sourceLineCount"]==comparisons["hostLineCount"]==comparisons["matchesByRawIdAndMilGeometry"]["preserveY"]
        report.update(preflight=checks,inputRecordDiff=diff)
        if not all(checks.values()):
            report.update(phase="completed",status="ineligible")
            return
        # Verification-only reference stays outside the model/solver process.
        report["phase"]="plan-and-if-supported-save"
        clock=time.monotonic()
        try:
            attempt=report["attempt"]=solver(work,clone,masked["boardId"],net,layer,report["mode"])
            report["candidates"]=int(attempt["plan"]["status"]=="planned")
            if attempt["plan"]["status"]!="planned":
                report["status"]=attempt["plan"]["status"]
                return
            write=attempt.get("write",{})
            report["replans"]=int(report["mode"]=="R1-deterministic")  # applySelectedNet reruns planning.
            copy=write.get("copyId")
            if not copy or copy==masked["boardId"] or write.get("saved") is not True:
                report["status"]="copy-not-saved"
                return
            report["phase"]="verify-new-session"
            budget=lambda:max(0.001,TIME_LIMIT-(time.monotonic()-clock))
            read=snapshot(work,clone,[net],copy,budget())
            source=snapshot(work,clone,[net],masked["boardId"],budget())
            delta=record_delta(masked,read)
            copper=[r for r in read["lines"] if any(idrow["type"]=="LINE" and idrow["id"]==r["id"] for idrow in delta["added"])]
            new=drc_new(masked["drc"],read["drc"])
            gates={"targetConnected":not any(r["net"]==net for r in read["rats"]),
                   "onlyOneNewLine":not delta["removed"] and not delta["changed"] and len(delta["added"])==len(copper)==1,
                   "referenceCopperRestored":len(copper)==1 and copper[0]["net"]==net and copper[0]["layer"]==layer and
                        abs(copper[0]["width"]-reference["width"])<=0.001 and same_ends(endpoints(copper[0]),endpoints(reference)),
                   "noAdditionalDrc":not new,"sameRules":masked["ruleHash"]==read["ruleHash"],
                   "sourceRecordsUnchanged":masked["recordHashes"]==source["recordHashes"],
                   "sourceDrcUnchanged":not drc_new(masked["drc"],source["drc"]) and not drc_new(source["drc"],masked["drc"])}
            fields=("boardId","recordHashes","ruleHash","drc","rats","ratlineCalculation","lines")
            if capture_dir or paired:fields+=("projectLinks","normalizedRecordSha256")
            report.update(verification={"boardId":copy,"gates":gates,"copper":copper,"newDrc":new,"recordDelta":delta,
                          "copyHost":{key:read[key] for key in fields},"sourceHost":{key:source[key] for key in fields}},
                          status="passed" if all(gates.values()) else "failed-acceptance")
        except (subprocess.SubprocessError, RuntimeError) as err:
            report["failedAt"]=report["phase"]
            raise
        finally:
            report["wallSeconds"]=round(time.monotonic()-clock,3)
            if report["wallSeconds"]>TIME_LIMIT:report["status"]="timeout"
            report["phase"]="completed"
        if paired and report.get("status")=="passed":
            write=report["attempt"]["write"]
            sb,cb=owner(source["projectLinks"]),owner(read["projectLinks"])
            def receipt_pair(binding):
                return {"projectId":binding["project"],"boardName":binding["boardName"],"pcbId":binding["pcb"],
                        "schematicId":binding["schematic"],"pageIds":binding["pages"]}
            source_pages=read_pages(work,clone,sb)
            copy_pages=read_pages(work,clone,cb)
            def electrical_pages(pages):
                return sorted((p["name"],p["drawingSha256"],p["electrical"].get("canonicalNetlistSha256")) for p in pages)
            specific={"sourceBoardUnchanged":owner(masked["projectLinks"])==sb,
                      "receiptMatchesBothPairs":write.get("sourcePair")==receipt_pair(sb) and write.get("copyPair")==receipt_pair(cb),
                      "independentDocuments":sb["project"]==cb["project"] and
                          all(sb[k]!=cb[k] for k in ("boardName","pcb","schematic")) and not(set(sb["pages"])&set(cb["pages"])),
                      "schematicPreserved":report["sourcePagesBefore"]==source_pages and
                          all(p["electrical"]["status"]=="observed" for p in source_pages+copy_pages) and
                          electrical_pages(source_pages)==electrical_pages(copy_pages),
                      "sameDrcAsCompleteOriginal":not drc_new(original["drc"],read["drc"]) and not drc_new(read["drc"],original["drc"]),
                      "scopedReplay":write.get("copyScope")=="board-with-schematic" and report["attempt"].get("replayMatches") is True}
            report["pairedVerification"]={"checks":specific,"sourcePages":source_pages,"copyPages":copy_pages}
            if not all(specific.values()):report["status"]="failed-paired-acceptance"
        if capture_dir and len(report.get("verification",{}).get("copper",[]))==1:
            copy=report["verification"]["boardId"]
            trace=report["verification"]["copper"][0]["id"]
            with hidden(clone) as session:
                cfg=work/"plot-bind.json"
                cfg.write_text(json.dumps({"work":str(work),"session":session,"wantedBoardId":copy,"nets":[net]}),encoding="utf8")
                shot=subprocess.run(["node",str(ROOT/"keygle-snapshot.mjs"),str(cfg)],capture_output=True,encoding="utf8",timeout=150,check=True)
                fresh=json.loads(shot.stdout)
                before=report["verification"]["copyHost"]
                if (any(fresh[key]!=previous for key,previous in before.items() if key not in ("rats","drc","lines"))
                        or any(drc_new(fresh[key],before[key]) or drc_new(before[key],fresh[key]) for key in ("rats","drc","lines"))):
                    raise ValueError("Plot capture session diverges from independently reopened candidate")
                try:
                    measurement=capture_and_review(capture_dir,session=session,board_id=copy,trace_id=trace,trace_net=net,pour_net="GND",additional_pour_nets=("VUSB",))
                    measurement["captureDir"]=capture_dir.name
                    if measurement.get("designSha256",fresh["normalizedRecordSha256"])!=fresh["normalizedRecordSha256"]:
                        raise ValueError("Gerber design signature differs from reopened project")
                except (OSError,RuntimeError,ValueError,subprocess.SubprocessError) as exc:
                    measurement={"status":"unknown","reason":str(exc)}
                report["manufacturingReview"]=measurement
    finally:
        report["maskedConvertedAfterSha256"]=directory_digest(work/"converted")[0]
        if report["maskedConvertedAfterSha256"]!=source_hash:raise ValueError("Masked source converted project changed")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--masked",type=Path,required=True)
    parser.add_argument("--sha256",required=True)
    parser.add_argument("--net",choices=["KEY1","KEY2","KEY3"],required=True)
    parser.add_argument("--layer",type=int,required=True)
    parser.add_argument("--report",type=Path,required=True)
    parser.add_argument("--direct-gap-capture",type=Path,metavar="NEW_DIRECTORY",help="Run a separate research-only straight bridge and export its reopened bottom copper")
    parser.add_argument("--paired-direct-gap",action="store_true",help="Run the independent candidate on a copyBoard copy including its schematic")
    opts=parser.parse_args()
    if opts.report.exists():raise FileExistsError(opts.report)
    if opts.direct_gap_capture and opts.direct_gap_capture.exists():raise FileExistsError(opts.direct_gap_capture)
    raw=opts.masked.read_bytes()
    if digest(raw)!=opts.sha256:raise ValueError("Mask does not match the independent verifier's SHA-256")
    original=json.loads((CASE/"original-host-1.json").read_bytes())
    meta=json.loads((CASE/"key-gle.json").read_bytes())
    mode="R&D-direct-gap-paired-board" if opts.paired_direct_gap else ("R&D-direct-gap-copy" if opts.direct_gap_capture else "R1-deterministic")
    report={"board":meta["id"],"mode":mode,"net":opts.net,"layer":opts.layer,"maskedSha256":digest(raw),
            "sourceSha256":original["sourceSha256"],"originalEvidenceSha256":digest((CASE/"original-host-1.json").read_bytes()),
            "runnerRevision":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
            "phase":"convert-masked-archive","wallLimitSeconds":TIME_LIMIT,"candidates":0,"replans":0}
    try:
        with tempfile.TemporaryDirectory(prefix="ce-keygle-") as tmp:
            trial(Path(tmp),raw,original["host"],meta,opts.net,opts.layer,report,opts.direct_gap_capture)
    except (OSError,RuntimeError,ValueError,subprocess.SubprocessError) as err:
        report["error"]=str(err)
        report["status"]="timeout" if isinstance(err,subprocess.TimeoutExpired) else "failed"
    report["maskedAfterSha256"]=digest(opts.masked.read_bytes())
    if report["maskedAfterSha256"]!=report["maskedSha256"]:report["status"]="failed-source-hash"
    with opts.report.open("x",encoding="utf8",newline="\n") as f:
        json.dump(report,f,separators=(",",":"),ensure_ascii=False);f.write("\n")
    print(json.dumps({"status":report["status"],"phase":report["phase"],"error":report.get("error")}))
    return int(report["status"]=="failed")


if __name__=="__main__":
    raise SystemExit(main())
