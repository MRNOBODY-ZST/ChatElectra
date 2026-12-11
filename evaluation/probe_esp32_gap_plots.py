"""Inspect the ESP32-PoE masked gap through the separate two-Gerber measurement entry point."""
import argparse
import json
import os
from pathlib import Path

from capture_pour_clearance import read_active, publish_capture
from gap_pour_rules import matrices
from holdout import digest
from import_live import invoke
from preview_gap_pour import preview_gap
from probe_esp32_track_layers import prepared_mask


SCOPE = r"""
const doc=await eda.dmt_SelectControl.getCurrentDocumentInfo();
if(doc?.uuid!==boardId||doc.documentType!==3)throw Error('wrong gap PCB');
const ratlines=await eda.pcb_Document.getRatlines({net:'/ESP_EN',limit:100});
if(ratlines.hasMore||ratlines.items.length!==1)throw Error('need one native target gap');
const frames=[];
for(const p of await eda.pcb_PrimitivePour.getAll()){
  if(p.getState_Layer()!==2)continue;
  const link=await p.getCopperRegion();
  frames.push({id:p.getState_PrimitiveId(),net:p.getState_Net(),layer:p.getState_Layer(),
    priority:p.getState_PourPriority(),method:p.getState_PourFillMethod(),fillCount:link?.getState_PourFills().length});
}
const [cfg,assignment,pairs,regionRules]=await Promise.all([eda.pcb_Drc.getCurrentRuleConfiguration(),
  eda.pcb_Drc.getNetRules(),eda.pcb_Drc.getNetByNetRules(),eda.pcb_Drc.getRegionRules()]);
const names=new Set(['/ESP_EN',...frames.map(f=>f.net)]);
const folded=new Set([...names].map(n=>n.toUpperCase()));
const ids=new Set([ratlines.items[0].startId,ratlines.items[0].endId]);
const anchors=[],sourceAnchors=[];
for(const id of ids) {
  const line=await eda.pcb_PrimitiveLine.get(id);
  if(line?.getState_PrimitiveId()!==id) throw Error('missing SDK anchor');
  anchors.push({id,net:line.getState_Net(),layer:line.getState_Layer(),widthMil:line.getState_LineWidth(),
    a:[line.getState_StartX(),line.getState_StartY()],b:[line.getState_EndX(),line.getState_EndY()]});
}
for(const row of (await eda.sys_FileManager.getDocumentSource()).split(/\r?\n/)){
  if(!row.trim())continue;
  const pos=row.indexOf('||'),head=JSON.parse(row.slice(0,pos));
  if(head.type==='LINE'&&ids.has(head.id))sourceAnchors.push({head,data:JSON.parse(row.slice(pos+2,row.endsWith('|')?-1:undefined))});
}
if(sourceAnchors.length!==2)throw Error('missing source anchors');
const spacing=cfg.config.Spacing['Safe Spacing'];
return {boardId,projectId:doc.parentProjectUuid,tabId:doc.tabId,rat:ratlines.items[0],anchors,sourceAnchors,frames,pairs,regionRules,
  spacing,assignments:assignment.filter(r=>names.has(r.name)||r.sub?.some(m=>names.has(m.name))),
  differentlyCasedDirectNames:assignment.filter(r=>r.type==='net' && typeof r.name==='string' &&
    !names.has(r.name) && folded.has(r.name.toUpperCase())).map(r=>r.name)};
"""


def capture(output, cache):
    output.mkdir()
    with prepared_mask(cache) as (work, session, board, raw, masked, prep):
        scope = invoke(work, session, "const boardId=" + json.dumps(prep["sourceBoardId"]) + ";\n" + SCOPE)
        rat, frames = scope["rat"], scope["frames"]
        names = sorted({p["net"] for p in frames})
        if "GND" not in names or rat["net"] != board["targetNet"] or any(not p["fillCount"] for p in frames):
            raise ValueError("Expected the masked target gap and complete bottom poured nets")
        additional = [name for name in names if name != "GND"]
        request = {"boardId":scope["boardId"],"net":rat["net"],"startId":rat["startId"],"endId":rat["endId"],
                   "pourNet":"GND","additionalPourNets":additional}
        try:
            observed = read_active({"session":session,**request}, "capture-gap-pour.mjs")
            if (observed["captureStart"]["tabId"] != scope["tabId"] or observed["gap"]["net"] != rat["net"] or
                    observed["ratlineId"] != rat["primitiveId"]):
                raise ValueError("The target gap changed across exports")
            gap_failure = None
        except ValueError as exc:
            # Keep a separate, explicitly trace-scoped pair of manufacturing
            # plots if the sampler cannot bind the proposed gap to both anchors.
            gap_failure = str(exc)
            observed = read_active({"session":session,"boardId":scope["boardId"],"traceId":rat["startId"],
                                    "traceNet":rat["net"],"pourNet":"GND","additionalPourNets":additional})
        if (observed["captureStart"] != observed["captureEnd"] or observed["boardId"] != scope["boardId"] or
                observed["projectId"] != scope["projectId"]):
            raise ValueError("The native input changed across the two exports")
        publish_capture(output / "plots",observed)
    if gap_failure:
        result = {"status":"unknown","reason":gap_failure,"plotScope":"existing-start-trace"}
    else:
        result = preview_gap(output / "plots",board_id=request["boardId"],net=request["net"],start_id=request["startId"],
                             end_id=request["endId"],pour_net=request["pourNet"],additional_pour_nets=additional,
                             design_sha256=observed["normalizedRecordSha256"])
    try:
        snapshot={"rules":{"config":{"Spacing":{"Safe Spacing":scope["spacing"]}}},"assignments":scope["assignments"]}
        resolution = {"rows":matrices(snapshot,[rat["net"],*names])}
    except (ValueError,KeyError) as exc:
        resolution = {"reason":str(exc)}
    report = {"board":board["id"],"revision":board["revision"],"sourceSha256":digest(raw),"maskedSha256":digest(masked),
              "bridge":prep["bridge"],"scope":scope,"individualRuleReferences":resolution,"measurement":result}
    (output / "report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n", encoding="utf8",newline="\n")
    return result


if __name__ == "__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out",required=True,type=Path)
    cli.add_argument("--cache-dir",type=Path,default=Path(os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or
                     Path.home()/".cache") / "ChatElectra/holdout-v1")
    args=cli.parse_args()
    result=capture(args.out,args.cache_dir)
    print(json.dumps({k:result.get(k) for k in ("status","reason","nativeCandidateClearance","nominalRuleReview")},ensure_ascii=True))
