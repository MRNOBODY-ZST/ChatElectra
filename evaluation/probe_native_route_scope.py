"""Exercise the workbench pre-save audit on two signal nets and on the frozen Qwiic mask."""
import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4

from holdout import MANIFEST, ROOT, digest, get_board, inspect_eagle
from import_live import hidden, import_project, invoke
from probe_tinyfpga_paired_workbench import mcp, node
from run_native import eagle_import_rules


def stage(work, session, nets, pcb=None):
    result=node(work,"keygle-snapshot.mjs",{"work":str(work),"session":session,"nets":nets,"wantedBoardId":pcb})
    return {k:result[k] for k in ("boardId","bridge","normalizedRecordSha256","recordHashes","rats","lines")}


def call(work,session,name,args):
    return invoke(work,session,"return await external.chatElectra."+name+"("+json.dumps(args)+");")


def independent_delta(first, observed):
    a,b=first["recordHashes"],observed["recordHashes"]
    ids=lambda keys: [json.loads(k) for k in sorted(keys)]
    added=ids(b.keys()-a.keys())
    target_ids={h["id"] for h in added if h["type"]=="LINE"}
    return {"added":added,"removed":ids(a.keys()-b.keys()),"modified":ids(k for k in a.keys()&b.keys() if a[k]!=b[k]),
            "sdkAddedLines":[l for l in observed["lines"] if l["id"] in target_ids]}


def trial(work,project,nets,payload=None):
    with hidden(project) as session:
        if payload:
            prep=node(work,"native_baseline.mjs",{"directory":str(work),"session":session,"net":nets[0],"layer":1,
                "mode":"R0-native","preparedHierarchyOnly":True,"sourceAnnulus":eagle_import_rules(payload,nets[0])})
            if prep.get("status")!="prepared": raise ValueError(f"import preflight: {prep}")
        first=stage(work,session,nets)
        source=first["boardId"]
        req={"boardId":source,"nets":nets,"layers":[1],"requestId":uuid4().hex,"priority":"completion","cornerDegrees":45}
        seconds={}
        clock=monotonic()
        baseline=mcp(work,"capture_native_route_baseline",{"session":session,"boardId":source,"routeRequestId":req["requestId"],
                                                          "nets":nets,"layers":[1]})
        seconds["capture"]=round(monotonic()-clock,3)
        if baseline["status"]!="captured": raise ValueError(f"capture: {baseline}")
        started=call(work,session,"routeCopy",req)
        job=started
        deadline=monotonic()+100
        while job.get("jobId") and job["state"] in ("submitted","queued","running") and monotonic()<deadline:
            sleep(0.2)
            job=call(work,session,"routeStatus",{"jobId":job["jobId"]})
        if job.get("state")!="completed": raise ValueError(f"Native solver: {job}")
        if call(work,session,"routeCopy",req)["jobId"]!=job["jobId"]: raise ValueError("Retry changed the job ID")
        args={"session":session,"boardId":job["copyId"],"jobId":job["jobId"],"baselineId":baseline["baselineId"]}
        clock=monotonic()
        query={**args,"limit":100}
        if payload: query["inspectTargetLine"]=True
        review=mcp(work,"review_native_route_copy",query)
        seconds["review"]=round(monotonic()-clock,3)
        if "reviewId" not in review: raise ValueError(f"Review returned no identity: {review}")
        items=list(review["audit"]["items"])
        page=review
        while page["audit"]["hasMore"]:
            page=mcp(work,"review_native_route_copy",{**args,"offset":len(items),"limit":100})
            if page.get("reviewId")!=review["reviewId"] or not page["audit"]["items"]: raise ValueError("Unstable review pagination")
            items.extend(page["audit"]["items"])
        save_args={**args,"reviewId":review["reviewId"],"requestId":uuid4().hex}
        clock=monotonic()
        saved=mcp(work,"save_reviewed_native_route_copy",save_args)
        seconds["saveOrRefuse"]=round(monotonic()-clock,3)
        repeat=mcp(work,"save_reviewed_native_route_copy",save_args)
        after=call(work,session,"routeStatus",{"jobId":job["jobId"]})
        observed=stage(work,session,nets,job["copyId"])
        source_after=stage(work,session,nets,source)
    receipt=mcp(work,"route_copy_receipt",{"boardId":source,"requestId":save_args["requestId"]})
    result={"expectedNets":nets,"bridge":first["bridge"],"baseline":baseline,"job":job,"review":review,"save":saved,
            "hostAfter":after,"seconds":seconds,"replayAndOfflineReceipt":saved==repeat==receipt,
            "sourceUnchanged":first["normalizedRecordSha256"]==source_after["normalizedRecordSha256"],
            "sourceDigestBefore":first["normalizedRecordSha256"],"sourceDigestAfter":source_after["normalizedRecordSha256"],
            "nativeDelta":independent_delta(first,observed),"reviewItems":items,
            "beforeRats":len(first["rats"]),"observedCopyRats":len(observed["rats"])}
    if payload:
        rats=[r for r in first["rats"] if r["net"]==nets[0]]
        anchor_ids={r[k] for r in rats for k in ("startId","endId")}
        result["sourceGapObservations"]={"rats":rats,"anchors":[line for line in first["lines"] if line["id"] in anchor_ids]}
    if saved.get("saved"):
        with hidden(project) as session:
            cold=stage(work,session,nets,job["copyId"])
        result["coldDigestMatches"]=cold["normalizedRecordSha256"]==observed["normalizedRecordSha256"]
        result["coldRats"]=len(cold["rats"])
    return result


def verify(r):
    a,q=r["multi"],r["qwiic"]
    def require(condition,reason):
        if not condition: raise ValueError(reason)
    frozen=next(b for b in json.loads((ROOT/"holdout-native-import.json").read_bytes())["boards"] if b["id"]=="qwiic-twist")
    require(r["maskedSha256"]==frozen["maskedSha256"],"Qwiic mask differs from frozen input")
    for row in (a,q):
        job,review,save=row["job"],row["review"],row["save"]
        require(review["sourceUnchanged"] and row["sourceUnchanged"] and row["sourceDigestBefore"]==row["sourceDigestAfter"]
                and row["replayAndOfflineReceipt"],"source or replay differs")
        require(job["copyId"]==review["copyId"]==save["copyId"]!=job["sourceBoardId"] and job["saved"] is False
                and job["jobId"]==review["jobId"]==save["jobId"] and review["sourceDigest"]==row["baseline"]["sourceDigest"]
                and review["reviewId"]==save["reviewId"] and review["copyDigest"]==save["copyDigest"]
                and review["evidenceTiming"]=="before-host-save","job, design or evidence timing differs")
        delta=row["nativeDelta"]
        require(not delta["modified"] and not delta["removed"],"existing native record changed")
        actual={n["id"]:(n["net"],n["layer"]) for n in delta["sdkAddedLines"]}
        reported={i["id"]:(i["newNet"],i["newLayer"]) for i in row["reviewItems"] if i["type"]=="LINE" and i["change"]=="added"}
        require(len(actual)==len(delta["sdkAddedLines"])==len(delta["added"])==len(row["reviewItems"])==len(reported)==review["audit"]["counts"]["added"]
                and actual==reported and {(h["type"],h["id"]) for h in delta["added"]}=={("LINE",i) for i in reported},
                "native record and independent SDK copper inventories differ")
        expected=Counter(("allowed" if net in row["expectedNets"] and layer==1 else "outside",net) for net,layer in actual.values())
        groups=Counter()
        for g in review["audit"]["groups"]:
            require(g["change"]=="added" and g["type"]=="LINE" and g["previousNet"] is None,"unexpected edit classification")
            groups[g["scope"],g["newNet"]]+=g["count"]
        require(groups==expected and all(i["scope"]==("allowed" if i["newNet"] in row["expectedNets"] and i["newLayer"]==1 else "outside")
                for i in row["reviewItems"]),"write scope group or individual line misclassified")
        for disposition in ("allowed","outside","unknown"):
            require(review["audit"]["counts"][disposition]==sum(n for (scope,_),n in expected.items() if scope==disposition),
                    "summary does not match independent copper inventory")
    require(a["review"]["status"]=="in-scope" and a["save"]["saveDisposition"]=="saved-and-read-back"
            and a["hostAfter"]["saved"] and a["coldDigestMatches"] and a["coldRats"]==0,"multi-net save or cold readback failed")
    require(set(l["net"] for l in a["nativeDelta"]["sdkAddedLines"])==set(a["expectedNets"]),"missing authorized signal")
    require(q["review"]["status"]=="out-of-scope" and q["save"]["saveDisposition"]=="refused-scope"
            and q["save"]["state"]=="failed" and q["hostAfter"]["saved"] is False,"Qwiic result was not blocked")
    require(any(g["newNet"]=="GND" and g["type"]=="LINE" and g["scope"]=="outside" and g["count"]>0
                for g in q["review"]["audit"]["groups"]),"missing identified GND additions")
    if any(("inspectTargetLine" in r,"targetLine" in q["review"],"sourceGapObservations" in q)):
        require(r.get("inspectTargetLine") is True and "targetLine" in q["review"] and "sourceGapObservations" in q,
                "target-line evidence is incomplete")
        verify_target_line(q)


def verify_target_line(row):
    """Independently recover endpoint ordering and signed width error from both pre-solve and post-solve SDK lists."""
    def check(condition):
        if not condition: raise ValueError("Target-line geometry or source anchor evidence differs")
    target=row["review"]["targetLine"]
    check(target["status"]=="different-anchor-geometry" and target["unit"]=="mil")
    [net]=row["expectedNets"]
    [line]=[l for l in row["nativeDelta"]["sdkAddedLines"] if l["net"]==net]
    [rat]=row["sourceGapObservations"]["rats"]
    anchors=row["sourceGapObservations"]["anchors"]
    xy=lambda p:(p["x"],p["y"])
    def same(sdk,returned):
        d=returned["detail"]
        return (returned["id"],returned["net"],returned["layer"],returned["locked"],d["kind"],xy(d["start"]),xy(d["end"]),d["widthMil"])==(
            sdk["id"],net,sdk["layer"],sdk["locked"],"line",tuple(sdk["a"]),tuple(sdk["b"]),sdk["width"])
    check(same(line,target["line"]) and target["sourceRatline"]==rat and len(anchors)==len(target["sourceAnchors"])==2)
    tips=[]
    for side in ("start","end"):
        [anchor]=[a for a in anchors if a["id"]==rat[side+"Id"]]
        [returned]=[a for a in target["sourceAnchors"] if a["id"]==anchor["id"]]
        check(same(anchor,returned) and anchor["net"]==net and anchor["layer"]==line["layer"] and anchor["width"]==target["anchorWidthMil"])
        [tip]=[p for p in (anchor["a"],anchor["b"]) if tuple(p)==xy(rat[side])]
        tips.append(tip)
    check(tips==[list(xy(p)) for p in target["anchorTips"]])
    alignments=[[math.dist(tip,line[p]) for tip,p in zip(tips,order)] for order in (("a","b"),("b","a"))]
    best=min(alignments,key=max)
    check(target["candidateOrder"]==("start-to-end" if best==alignments[0] else "end-to-start")
          and len(target["endpointOffsetsMil"])==2 and all(math.isclose(x,y,rel_tol=1e-14) for x,y in zip(best,target["endpointOffsetsMil"]))
          and target["widthDeltaMil"]==line["width"]-target["anchorWidthMil"]
          and all(d>.001 for d in best) and target["widthDeltaMil"]<-.001
          and target["excludedForeignLines"]==len(row["nativeDelta"]["sdkAddedLines"])-1)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report",type=Path)
    parser.add_argument("--live",action="store_true")
    args=parser.parse_args()
    if not args.live:
        verify(json.loads(args.report.read_bytes()))
        print("passed")
        raise SystemExit()
    if args.report.exists(): raise FileExistsError(args.report)
    board=next(b for b in MANIFEST["boards"] if b["id"]=="qwiic-twist")
    data=get_board(board,Path(os.environ["LOCALAPPDATA"])/"ChatElectra/holdout-v1",False)
    masked=inspect_eagle(data,board["targetNet"])[2].encode()
    frozen=next(b for b in json.loads((ROOT/"holdout-native-import.json").read_bytes())["boards"] if b["id"]==board["id"])
    if digest(masked)!=frozen["maskedSha256"]: raise ValueError("Unexpected Qwiic input digest")
    result={"revision":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
            "clean":not subprocess.check_output(["git","status","--porcelain"],cwd=ROOT),"maskedSha256":digest(masked),
            "inspectTargetLine":True}
    try:
        with tempfile.TemporaryDirectory(prefix="ce-holdout-native-") as tmp, patch.dict(os.environ,{"CHATELECTRA_NATIVE_BASELINES":tmp+"/baselines"}):
            work=Path(tmp)
            seed=json.loads(subprocess.check_output(["node",str(ROOT/"native-scope-fixture.mjs"),str(work/"seed")],encoding="utf8"))
            project=Path(seed["projectPath"])
            result["multi"]=trial(work,project,["A","B"])
            print("multi",result["multi"]["review"]["status"],flush=True)
            with hidden(project) as session:
                qwiic=import_project(work,session,work/"mask",masked,".brd")
            result["qwiic"]=trial(work,qwiic,[board["targetNet"]],masked)
            verify(result)
            result["verified"]=True
    finally:
        args.report.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
