"""Run the normal scoped routing tools on Key-Gle and verify fresh bottom copper after a refill."""

import argparse
from decimal import Decimal
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from time import monotonic
from unittest.mock import patch
from uuid import uuid4

from holdout import ROOT, digest
from import_live import hidden, invoke
from native_trial_review import as_multiset, fingerprints, same_gap
from probe_keygle import convert, package_checks, snapshot
from probe_poured import copy_native_project, directory_digest
from probe_tinyfpga_paired_workbench import compact, mcp, node
from probe_user_pour_entry import workbench
from probe_whole_board_copy import owner, read_pages
from preview_gap_pour import preview_gap
from review_pour_distance import review_capture
from run_keygle_mask import drc_new, record_delta
from tinyfpga_pair_acceptance import receipt_matches


CASE = ROOT / "native-holdout"
TARGET = "KEY1"
LAYER = 2


def save(output, report):
    (output / "report.json").write_text(json.dumps(report, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf8")


def observe(work, session, pcb=None):
    return node(work, "keygle-snapshot.mjs",
                {"work":str(work), "session":session, "wantedBoardId":pcb, "nets":[TARGET]})


def query_from_gap(session, board_id, gap):
    a, b = gap["start"], gap["end"]
    return {"session":session, "boardId":board_id, "nets":[TARGET], "layer":LAYER,
            "copyScope":"board-with-schematic",
            "bounds":{"left":min(a["x"],b["x"])-50, "right":max(a["x"],b["x"])+50,
                      "bottom":min(a["y"],b["y"])-50, "top":max(a["y"],b["y"])+50}}


def refill(work, session, board_id, project_id):
    # Only the verified result Board of the independently duplicated local project is active.
    arguments = json.dumps({"pcb":board_id, "project":project_id})
    return invoke(work, session, "const args=" + arguments + ";\n" + """
      const guard=async()=>{const d=await eda.dmt_SelectControl.getCurrentDocumentInfo();
        if (d?.uuid!==args.pcb || d.documentType!==3 || d.parentProjectUuid!==args.project)
          throw Error('not the requested independent result PCB'); };
      const frames=async()=>(await eda.pcb_PrimitivePour.getAll()).filter(p=>p.getState_Layer()===2)
        .map(p=>({id:p.getState_PrimitiveId(),net:p.getState_Net(),layer:p.getState_Layer()}))
        .sort((a,b)=>a.id.localeCompare(b.id));
      await guard(); const before=await frames();
      if (!before.length) throw Error('no bottom copper frames');
      await guard();
      const regions=await eda.pcb_PrimitivePour.rebuildCopperRegionsByLayer(2);
      const rebuilt=regions.map(p=>({id:p.getState_PrimitiveId(),parent:p.getState_PourPrimitiveId(),
        layer:p.getState_Layer(),fills:p.getState_PourFills().length}));
      await guard(); const after=await frames();
      if(JSON.stringify(before)!==JSON.stringify(after))throw Error('refill changed bottom frame inventory');
      const saved=await eda.pcb_Document.save();
      await guard(); return {boardId:args.pcb,projectId:args.project,before,after,rebuilt,saved};
    """)


def signature(pages):
    return sorted((p["name"],p["drawingSha256"],p["electrical"]["canonicalNetlistSha256"],
                   p["electrical"]["componentAndPinSha256"]) for p in pages)


def complete_board_control(cache):
    manifest = json.loads((CASE/"key-gle.json").read_bytes())
    upstream, archive = package_checks(manifest,cache)
    with tempfile.TemporaryDirectory(prefix="ce-keygle-") as temp:
        work = Path(temp)
        converted = convert(work,archive)
        project, initial_hash = copy_native_project(work/"converted",converted,work/"comparison")
        with hidden(project) as session:
            initial = compact(observe(work,session))
            board_id = initial["boardId"]
            receipt = refill(work,session,board_id,owner(initial["projectLinks"])["project"])
        rebuilt = compact(snapshot(work,project,[TARGET],board_id))
        return {"inputSha256":digest(archive), "inputStillMatches":digest(upstream.read_bytes())==digest(archive),
                "convertedSourceKept":directory_digest(work/"converted")[0]==initial_hash,
                "before":initial,"after":rebuilt,"refill":receipt}


def verify(output, report):
    src, rec, post = (report[k] for k in ("before", "saved", "refilled"))
    src_again = report["source"]
    write, plan, refill = report["write"], report["preview"], report["refill"]
    gap = report["inspectedGap"]
    uid = write["segments"][0]["id"]
    frozen = json.loads((CASE/"original-host-1.json").read_bytes())
    original = frozen["host"]
    control = report["completeRefillControl"]
    full, full_refilled = control["before"], control["after"]
    source_records = fingerprints(src)
    original_records = fingerprints(original)
    missing = original_records.keys() - source_records.keys()
    removed_line = [r for r in original["lines"] if ("LINE",r["id"]) in missing]
    copied_records = fingerprints(rec)
    added = copied_records.keys() - source_records.keys()
    line = next(l for l in rec["lines"] if l["id"]==uid)
    actual = sorted([line["a"],line["b"]])
    wanted = sorted([[gap[k]["x"],gap[k]["y"]] for k in ("start","end")])
    rules = {h["ruleHash"] for h in (original,src,rec,post,src_again,full,full_refilled)}
    sites = {f["id"] for f in refill["before"]}
    before_pair, final_pair = owner(src["projectLinks"]), owner(post["projectLinks"])
    refilled_delta = record_delta(rec,post)
    control_delta = record_delta(full,full_refilled)
    allowed_records = {json.dumps(["POURED",frame],separators=(",",":")) for frame in sites}
    source_sha = report["maskedSha256"]
    checks = {
        "frozenArchive":source_sha==json.loads((CASE/"mask-preflight.json").read_bytes())["maskedSha256"]==report["maskedAfterSha256"],
        "independentMissingCopper":len(missing)==len(removed_line)==1 and all(original_records.get(k)==v for k,v in source_records.items())
                                   and removed_line[0]["net"]==TARGET and removed_line[0]["layer"]==LAYER
                                   and sorted((removed_line[0]["a"],removed_line[0]["b"]))==actual
                                   and removed_line[0]["width"]==line["width"],
        "frozenImportProtected":report["convertedBefore"]==report["convertedAfter"],
        "sourceKept":fingerprints(src)==fingerprints(src_again) and as_multiset(src["drc"])==as_multiset(src_again["drc"])
                     and as_multiset(src["lines"])==as_multiset(src_again["lines"]) and same_gap(gap,src_again["rats"][0])
                     and len(src["rats"])==len(src_again["rats"])==1 and owner(src_again["projectLinks"])==before_pair,
        "readFromActiveBoard":all(h["ratlineCalculation"]=="active" for h in (src,src_again,rec,post))
                              and report["active"]["boardId"]==src["boardId"]==src_again["boardId"]==write["sourceBoardId"]
                              and report["query"]==query_from_gap(report["query"]["session"],src["boardId"],gap),
        "currentRatlineAndAnchors":same_gap(src["rats"][0],gap) and set(plan["endpointIds"])=={gap["startId"],gap["endId"]}
                                  and sorted([[p["x"],p["y"]] for p in plan["points"]])==wanted==actual,
        "independentPair":write["copyId"]==rec["boardId"]==post["boardId"]!=src["boardId"]
                          and write["copyScope"]==plan["copyScope"]=="board-with-schematic"
                          and receipt_matches(write["sourcePair"],before_pair) and receipt_matches(write["copyPair"],final_pair)
                          and owner(rec["projectLinks"])==final_pair and not(set(before_pair["pages"])&set(final_pair["pages"]))
                          and before_pair["project"]==final_pair["project"] and before_pair["schematic"]!=final_pair["schematic"],
        "schematicDrawingAndNetlist":signature(report["beforePages"])==signature(report["copyPages"])==signature(report["sourcePages"]),
        "originalRefillControl":control["inputSha256"]==frozen["sourceSha256"] and control["inputStillMatches"]
                                and control["convertedSourceKept"] and control["refill"]["saved"] is True
                                and control["refill"]["after"]==refill["after"] and not full["rats"] and not full_refilled["rats"]
                                and not control_delta["added"] and not control_delta["removed"]
                                and all(r["type"]=="POURED" and r["id"] in allowed_records for r in control_delta["changed"])
                                and fingerprints(full)==fingerprints(original) and as_multiset(full["drc"])==as_multiset(original["drc"]),
        "writeReadbackAndRetry":write["saved"] is True and write["state"]=="completed" and write["geometryVerified"] is True
                                and write["protectedRecordsVerified"] is True and report["receiptAndRetryMatch"],
        "oneAddedLine":added=={("LINE",uid)} and len(write["segments"])==1 and len(rules)==1
                       and all(copied_records.get(k)==v for k,v in source_records.items())
                       and line["layer"]==LAYER and line["net"]==TARGET and line["width"]==plan["widthMil"]==write["widthMil"],
        "freshRefill":refill["boardId"]==write["copyId"] and refill["saved"] is True and refill["before"]==refill["after"]
                      and sites=={r["parent"] for r in refill["rebuilt"]} and len(refill["rebuilt"])==len(sites)>0
                      and all(r["layer"]==LAYER and r["fills"]>0 for r in refill["rebuilt"]),
        "protectedAfterRefill":not refilled_delta["added"] and not refilled_delta["removed"]
                               and all(r["type"]=="POURED" and r["id"] in allowed_records for r in refilled_delta["changed"])
                               and as_multiset(post["lines"])==as_multiset(rec["lines"]),
        "connectedAndDrcBeforeRefill":not rec["rats"] and as_multiset(rec["drc"])==as_multiset(original["drc"]),
        "connectedAndDrcAfterRefill":not post["rats"] and not drc_new(rec["drc"],post["drc"])
                                     and as_multiset(post["drc"])==as_multiset(full_refilled["drc"]),
    }
    proof = plan["bottomGapPour"]
    if "replayedWrite" in report or "localReceipt" in report:
        checks["writeReadbackAndRetry"] &= report["replayedWrite"]==write==report["localReceipt"]
    if tuple(int(n) for n in report["bridge"]["version"].split(".")) >= (0,6,1):
        preview = report["refillPreview"]
        checks["normalRefillScope"] = (preview["status"]=="preview" and preview["frames"]==refill["before"]
            and sorted(refill["frameIds"])==sorted(sites) and preview["boardId"]==rec["boardId"]
            and preview["baselineId"]==refill["baselineId"] and preview["projectId"]==final_pair["project"]
            and preview["receiptDesignBinding"]=="saved-digest" and preview["designSha256"]==write["savedDesignSha256"])
        checks["normalRefillReceipt"] = (refill==report["replayedRefill"]==report["refillReceipt"]
            and refill["sourceBoardId"]==src["boardId"] and refill["routeRequestId"]==write["requestId"]
            and refill["state"]=="completed" and refill["protectedRecordsVerified"] is True
            and all(c["authorized"] and c["type"]=="POURED" and c["change"]=="modified" for c in refill["recordChanges"])
            and {c["id"] for c in refill["recordChanges"]}=={r["id"] for r in refilled_delta["changed"]})
        checks["refillRejectedMissingFrame"] = (report["missingFrame"]["state"]=="failed"
            and report["missingFrame"]["saved"] is False and report["missingFrame"]["error"]["code"]=="POUR_SCOPE_MISMATCH")
    names = sorted({f["net"] for f in refill["before"]})
    evidence = preview_gap(output/"captures"/proof["captureId"],board_id=src["boardId"],net=TARGET,
                           start_id=proof["gap"]["startId"],end_id=proof["gap"]["endId"],pour_net=names[0],
                           additional_pour_nets=names[1:],design_sha256=src["normalizedRecordSha256"])
    checks["sourcePlotAndRules"] = (evidence["status"]=="bounded" and evidence["gap"]==proof["gap"]
        and evidence["nominalRuleReview"]["status"]=="meets-nominal-matrix"
        and evidence["nominalRuleReview"]["thresholdNm"]==proof["thresholdNm"]
        and evidence["nominalRuleReview"]["ruleSha256"]==proof["ruleSha256"]
        and evidence["nativeCandidateClearance"]["lowerNm"]==proof["lowerNm"]
        and evidence["nativeCandidateClearance"]["upperNm"]==proof["upperNm"])
    live = report["measured"]
    path = output / "captures" / live["captureId"]
    replay = review_capture(path,trace_id=uid,trace_net=TARGET,pour_net=names[0],additional_pour_nets=names[1:])
    checks["freshPlot"] = (live["status"]==replay["status"]=="bounded" and live["boardId"]==post["boardId"]
        and live["designSha256"]==post["normalizedRecordSha256"]==replay["designSha256"]
        and replay["trace"]==live["trace"] and replay["gerberSha256"]==live["gerberSha256"]
        and replay["lowerNm"]==live["lowerNm"] and replay["upperNm"]==live["upperNm"]
        and sorted(proof["pourNets"])==names and Decimal(str(replay["lowerNm"]))>=Decimal(proof["thresholdNm"]))
    plot_observation = ([replay["lowerNm"],replay["upperNm"]] if replay["status"]=="bounded" else None)
    return {"status":"passed" if all(checks.values()) else "failed-acceptance","checks":checks,
            "refillDelta":refilled_delta,"afterRefillNewDrc":drc_new(rec["drc"],post["drc"]),
            "afterRefillResolvedDrc":drc_new(post["drc"],rec["drc"]),"freshPlotNm":plot_observation,
            **({"freshPlotReason":replay.get("reason","unknown")} if plot_observation is None else {})}


def run(work, output, raw, report):
    if digest(raw)!=json.loads((CASE/"mask-preflight.json").read_bytes())["maskedSha256"]:
        raise ValueError("wrong frozen input")
    report["maskedSha256"] = digest(raw)
    descriptor = convert(work,raw)
    project, report["convertedBefore"] = copy_native_project(work/"converted",descriptor,work/"independent")
    try:
        src = snapshot(work, project, [TARGET])
        before = report["before"] = compact(src)
        pcb = before["boardId"]
        report["bridge"] = src["bridge"]
        report["beforePages"] = read_pages(work,project,owner(before["projectLinks"]))
        with hidden(project) as session:
            observe(work, session, pcb)
            active = report["active"] = mcp(work, "inspect_active_board", {"session":session})
            view = mcp(work,"inspect_route_net",{"session":session,"boardId":active["boardId"],"net":TARGET})
            if active["boardId"]!=pcb or view["ratlineCalculation"]!="active" or view["ratlines"]["hasMore"] or len(view["ratlines"]["items"])!=1:
                raise ValueError("expected one current gap on the selected source")
            gap = report["inspectedGap"] = view["ratlines"]["items"][0]
            query = report["query"] = query_from_gap(session,pcb,gap)
            report["phase"] = "normal-workbench-preview"
            elapsed = report["seconds"] = {}
            clock = monotonic()
            plan = report["preview"] = mcp(work,"preview_routes",query)
            elapsed["previewWorkbench"] = round(monotonic()-clock,3)
            if plan.get("status")!="planned":
                raise ValueError("Workbench preview: " + str(plan.get("reason",plan.get("status"))))
            req = {**query,"baselineId":plan["baselineId"],"requestId":uuid4().hex}
            report["phase"] = "normal-workbench-apply"
            clock = monotonic()
            write = report["write"] = mcp(work,"apply_route_copy",req)
            elapsed["applyWorkbenchIncludingReplanAndSave"] = round(monotonic()-clock,3)
            if write.get("state")!="completed" or not write.get("saved") or write.get("copyId")==pcb:
                raise ValueError("Workbench apply: "+str(write))
            report["replayedWrite"] = mcp(work,"apply_route_copy",req)
            report["localReceipt"] = mcp(work,"route_copy_receipt",{"boardId":pcb,"requestId":req["requestId"]})
            report["receiptAndRetryMatch"] = write==report["replayedWrite"]==report["localReceipt"]
        copied = write["copyId"]
        report["phase"] = "normal-workbench-refill"
        # Archive the closed project before refill. Use the original working path so LCEDA keeps the
        # same local project UUID bound in the write receipt across fresh sessions.
        _, report["savedProjectSha256"] = copy_native_project(work/"independent",project,work/"pre-refill-backup")
        with hidden(project) as session:
            rec = report["saved"] = compact(observe(work,session,copied))
            binding = owner(rec["projectLinks"])
            if not receipt_matches(write["copyPair"],binding) or binding["pcb"]==pcb:
                raise ValueError("wrong paired Board for refill")
            refill_query = {"session":session,"boardId":copied,"sourceBoardId":pcb,"routeRequestId":write["requestId"]}
            clock = monotonic()
            preview = report["refillPreview"] = mcp(work,"preview_route_copy_refill",refill_query)
            elapsed["refillPreviewWorkbench"] = round(monotonic()-clock,3)
            refill_args = {**refill_query,"baselineId":preview["baselineId"],"frameIds":[f["id"] for f in preview["frames"]],
                           "requestId":uuid4().hex}
            report["missingFrame"] = mcp(work,"apply_route_copy_refill",
                {**refill_args,"frameIds":refill_args["frameIds"][:-1],"requestId":uuid4().hex})
            clock = monotonic()
            report["refill"] = mcp(work,"apply_route_copy_refill",refill_args)
            elapsed["rebuildAndSave"] = round(monotonic()-clock,3)
            if report["refill"].get("state")!="completed":
                raise ValueError("refill workbench: "+str(report["refill"]))
            report["replayedRefill"] = mcp(work,"apply_route_copy_refill",refill_args)
        report["refillReceipt"] = mcp(work,"route_copy_receipt",{"boardId":pcb,"requestId":refill_args["requestId"]})
        report["phase"] = "reopen-refilled-copy"
        with hidden(project) as session:
            post = report["refilled"] = compact(observe(work,session,copied))
            names = sorted({f["net"] for f in report["refill"]["before"]})
            request = {"session":session,"boardId":copied,"traceId":write["segments"][0]["id"],
                       "traceNet":TARGET,"pourNet":names[0],"additionalPourNets":names[1:]}
            clock = monotonic()
            report["measured"], report["measureTool"] = workbench(output,request)
            elapsed["reviewReopenedManufacturingPlotsWorkbench"] = round(monotonic()-clock,3)
        report["copyPages"] = read_pages(work,project,owner(post["projectLinks"]))
        source = report["source"] = compact(snapshot(work,project,[TARGET],pcb))
        report["sourcePages"] = read_pages(work,project,owner(source["projectLinks"]))
        shutil.copytree(work/"independent",output/"project")
        if directory_digest(output/"project")!=directory_digest(work/"independent"):
            raise ValueError("independent project export differs")
        report["phase"] = "offline-verification"
    finally:
        report["convertedAfter"] = directory_digest(work/"converted")[0]


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    parser.add_argument("--masked",type=Path,help="Run on a frozen masked archive. Omit to verify evidence offline.")
    parser.add_argument("--upstream-cache",type=Path,
                        default=Path(os.environ.get("LOCALAPPDATA",Path.home()/".cache"))/"ChatElectra/native-holdout",
                        help="Pinned complete archive for the independent post-refill comparison")
    args=parser.parse_args()
    output=args.directory.resolve()
    if args.masked is None:
        result=verify(output,json.loads((output/"report.json").read_bytes()))
        print(json.dumps(result,indent=2))
        raise SystemExit(result["status"]!="passed")
    output.mkdir(parents=True,exist_ok=False)
    report={"runnerRevision":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
            "cleanCheckoutAtLaunch":not subprocess.check_output(["git","status","--porcelain"],cwd=ROOT),
            "status":"incomplete","phase":"convert-frozen-archive"}
    try:
        with tempfile.TemporaryDirectory(prefix="ce-keygle-") as tmp, patch.dict(os.environ,{"CHATELECTRA_POUR_CAPTURES":str(output/"captures")}):
            run(Path(tmp),output,args.masked.read_bytes(),report)
        report["phase"]="refill-frozen-complete-board-in-separate-project"
        report["completeRefillControl"]=complete_board_control(args.upstream_cache)
        report["maskedAfterSha256"]=digest(args.masked.read_bytes())
        result=report["acceptance"]=verify(output,report)
        report.update(status=result["status"],phase="completed")
    except (OSError,RuntimeError,ValueError,TypeError,IndexError,KeyError,subprocess.SubprocessError) as err:
        report["reason"]=str(err)
        report["maskedAfterSha256"]=digest(args.masked.read_bytes())
    save(output,report)
    print(json.dumps({k:report[k] for k in ("status","phase","reason") if k in report},ensure_ascii=True))
    raise SystemExit(report["status"]!="passed")
