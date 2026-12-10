"""Calibrate four-layer Track lower/upper bounds on an isolated native Key-Gle copy."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import tempfile

from holdout import ROOT, digest
from import_live import hidden, invoke
from native_source_preflight import CASE
from probe_keygle import convert
from probe_poured import copy_native_project, directory_digest, focus_import


LAYERS=(1,2,15,16)
# min, nominal, max in mil. Witness widths are 10 on layers 1/15/16, 5 on layer 2.
BASE=(5,10,100)
HIGH_MIN=(12,15,100)
LOW_MAX=(2,3,4)
SAMPLES = [
    ("single-baseline",{1:BASE}), ("single-high-min",{1:HIGH_MIN}), ("single-low-max",{1:LOW_MAX}),
    ("bottom-high-min",{1:BASE,2:HIGH_MIN}), ("inner15-high-min",{1:BASE,15:HIGH_MIN}),
    ("inner16-low-max",{1:BASE,16:LOW_MAX}), ("single-high-with-bottom-exception",{1:HIGH_MIN,2:BASE}),
    ("full-distinct-rows",{1:HIGH_MIN,2:BASE,15:LOW_MAX,16:BASE}), ("restored",{1:BASE})]


def call(work, session, board_id, script, args):
    return invoke(work,session,"const args="+json.dumps(args)+"; if((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!=="
                  +json.dumps(board_id)+")throw Error('wrong calibration board');"+script)


INITIAL="""
const cfg=(await eda.pcb_Drc.getCurrentRuleConfiguration()).config;
const key='copperThickness1oz', rule=cfg.Physics.Track[key];
const layers=(await eda.pcb_Layer.getAllLayers()).filter(l=>l.type==='SIGNAL'&&l.layerStatus!==0).map(l=>l.id).sort((a,b)=>a-b);
const regions=(await eda.pcb_PrimitiveRegion.getAll()).map(r=>r.getState_PrimitiveId());
const assignments=(await eda.pcb_Drc.getNetRules()).filter(r=>['KEY1','KEY2','VUSB'].includes(r.name));
if(!rule?.isSetDefault||rule.unit!=='mm'||rule.form.status!==1||Object.keys(rule.form.data).join()!=='1'||
  layers.join()!=='1,2,15,16'||regions.length||assignments.length!==3||assignments.some(r=>r.type!=='net'||r.Track!=='default'))
  throw Error('unexpected rules or assignments');
const target={1:'KEY1',2:'KEY1',15:'KEY2',16:'VUSB'};
const witnesses=(await eda.pcb_PrimitiveLine.getAll()).filter(l=>l.getState_Net()===target[l.getState_Layer()]).map(l=>
  ({id:l.getState_PrimitiveId(),net:l.getState_Net(),layer:l.getState_Layer(),widthMil:l.getState_LineWidth()}));
return {host:eda.sys_Environment.getEditorCurrentVersion(),rule,layers,regions,assignments,witnesses};
"""


SAMPLE="""
const cfg=(await eda.pcb_Drc.getCurrentRuleConfiguration()).config;
const template=args.original;
const form={...template,data:Object.fromEntries(Object.entries(args.byLayer).map(([k,v])=>[k,
  {minValue:v[0]*0.0254,defaultValue:v[1]*0.0254,maxValue:v[2]*0.0254}]))};
cfg.Physics.Track.copperThickness1oz.form=args.restore?template:form;
if(!await eda.pcb_Drc.overwriteCurrentRuleConfiguration(cfg))throw Error('native rule write rejected');
const formRead=(await eda.pcb_Drc.getCurrentRuleConfiguration()).config.Physics.Track.copperThickness1oz.form;
const drc=await eda.pcb_Drc.checkDetailed();
if(drc.failedItems!==0||!['passed','failed'].includes(drc.state)||drc.violations.length!==drc.totalCount)throw Error('incomplete DRC');
const included=new Set(args.witnesses);
const actual=drc.violations.filter(v=>v.errorType==='Track Error'&&(included.has(v.obj1)||included.has(v.obj2))).map(v=>
  ({rule:v.ruleName,kind:v.errorType,layers:v.layerIds,obj1:v.obj1,obj2:v.obj2}));
return {formRead,state:drc.state,totalCount:drc.totalCount,failedItems:drc.failedItems,actual};
"""


def run(work, payload, report):
    project=convert(work,payload)
    clone,previous=copy_native_project(work/"converted",project,work/"calibrate")
    report["sourceProjectBeforeSha256"]=previous
    try:
        with hidden(clone) as session:
            board=focus_import(work,session)["source"]
            initial=call(work,session,board,INITIAL,{})
            witness=initial["witnesses"]
            if not all(any(r["layer"]==layer and r["widthMil"]==(5 if layer==2 else 10) for r in witness) for layer in LAYERS):
                raise ValueError("Missing native calibration witnesses on an active signal layer")
            report.update(boardId=board,initial=initial,samples=[])
            for label, by_layer in SAMPLES:
                data=call(work,session,board,SAMPLE,{"original":initial["rule"]["form"],"byLayer":by_layer,
                      "restore":label=="restored","witnesses":[r["id"] for r in witness]})
                expected={r["id"] for r in witness if not by_layer.get(r["layer"],by_layer[1])[0]<=
                           r["widthMil"]<=by_layer.get(r["layer"],by_layer[1])[2]}
                ids={i for v in data["actual"] for i in (v["obj1"],v.get("obj2")) if any(r["id"]==i for r in witness)}
                form=data["formRead"]; read_ok=form["status"]==1 and set(form["data"])==set(map(str,by_layer))
                for k,v in by_layer.items():
                    read_ok=read_ok and all(abs(form["data"][str(k)][field]-num*0.0254)<=1e-8 for field,num in zip(("minValue","defaultValue","maxValue"),v))
                report["samples"].append({"label":label,"requestedMil":by_layer,**data,"ruleReadbackMatches":read_ok,
                    "expectedViolatingIds":sorted(expected),"observedViolatingIds":sorted(ids),"interpretationMatches":expected==ids,
                    "observedCountsByLayer":dict(Counter(r["layer"] for r in witness if r["id"] in ids))})
    finally:
        report["sourceProjectAfterSha256"]=directory_digest(work/"converted")[0]
        if report["sourceProjectAfterSha256"]!=previous:raise ValueError("Closed source project changed")


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--masked",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True);opts=parser.parse_args()
    if opts.out.exists():raise FileExistsError(opts.out)
    payload=opts.masked.read_bytes()
    expected=json.loads((CASE/"mask-preflight.json").read_bytes())["maskedSha256"]
    if digest(payload)!=expected:raise ValueError("Input differs from frozen mask")
    report={"board":"key-gle","maskedSha256":expected,"runnerRevision":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()}
    try:
        with tempfile.TemporaryDirectory(prefix="ce-keygle-") as tmp:run(Path(tmp),payload,report)
    except (RuntimeError,OSError,ValueError,subprocess.SubprocessError) as exc:report["error"]=str(exc)
    report["inputAfterSha256"]=digest(opts.masked.read_bytes())
    report["allObservedBoundsMatch"]=bool(report.get("samples")) and len(report["samples"])==len(SAMPLES) and all(
        s["ruleReadbackMatches"] and s["interpretationMatches"] for s in report["samples"])
    with opts.out.open("x",encoding="utf8",newline="\n") as f:json.dump(report,f,ensure_ascii=False,indent=2);f.write("\n")
    print(json.dumps({"allObservedBoundsMatch":report["allObservedBoundsMatch"],"error":report.get("error")}))
    return int(report.get("error") is not None or not report["allObservedBoundsMatch"] or report["inputAfterSha256"]!=expected)


if __name__=="__main__":raise SystemExit(main())
