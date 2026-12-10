import json,os,sys,tempfile,subprocess,argparse
from pathlib import Path
from holdout import MANIFEST,ROOT,get_board,inspect_eagle,digest
from import_live import hidden,import_project,invoke
from probe_poured import FOCUS

SCRIPT = FOCUS+"""
let boards;
for(let i=0;i<30&&!boards?.length;i++){
 boards=await eda.dmt_Pcb.getAllPcbsInfo();
 if(!boards?.length)await new Promise(r=>setTimeout(r,250));
}
if(boards?.length!==1)throw Error('unexpected disposable board count');
await focusProbeBoard(boards[0].uuid);
const original=(await eda.pcb_Drc.getCurrentRuleConfiguration()).config;
const rule=original.Physics.Track.trackWidth;
const copper=(await eda.pcb_Layer.getAllLayers()).filter(l=>l.type==='SIGNAL'&&l.layerStatus===1).map(l=>({id:l.id,name:l.name}));
if(rule.unit!=='mm'||rule.form.status!==1||Object.keys(rule.form.data).join()!=='1'||copper.map(l=>l.id).sort().join()!=='1,2')
 throw Error('expected the frozen two-layer import rule representation');
const lines=(await eda.pcb_PrimitiveLine.getAll('CS')).map(l=>({id:l.getState_PrimitiveId(),layer:l.getState_Layer(),widthMil:l.getState_LineWidth()}));
if(![1,2].every(i=>lines.some(l=>l.layer===i&&Math.abs(l.widthMil-10)<0.001)))throw Error('missing calibration copper');
const regs=await eda.pcb_PrimitiveRegion.getAll();
const assignments=(await eda.pcb_Drc.getNetRules()).filter(r=>r.name==='CS'||r.sub?.some(m=>m.name==='CS'));
const results=[];
for(const [topMin,bottomMin] of [[8,null],[12,null],[8,12],[12,8],[8,8]]){
 const cfg=JSON.parse(JSON.stringify(original));
 const row=min=>({minValue:min*0.0254,defaultValue:Math.max(10,min)*0.0254,maxValue:rule.form.data['1'].maxValue});
 cfg.Physics.Track.trackWidth.form.data={'1':row(topMin)};
 if(bottomMin!==null)cfg.Physics.Track.trackWidth.form.data['2']=row(bottomMin);
 if(!await eda.pcb_Drc.overwriteCurrentRuleConfiguration(cfg))throw Error('calibration rule rejected');
 const read=(await eda.pcb_Drc.getCurrentRuleConfiguration()).config.Physics.Track.trackWidth.form;
 const drc=await eda.pcb_Drc.checkDetailed();
 if(drc.failedItems||!['passed','failed'].includes(drc.state)||drc.violations.length!==drc.totalCount)throw Error('incomplete calibration DRC');
 const target=drc.violations.filter(v=>lines.some(l=>l.id===v.obj1||l.id===v.obj2)).map(v=>({kind:v.errorType,rule:v.ruleName,layers:v.layerIds,obj1:v.obj1,obj2:v.obj2}));
 results.push({topMin,bottomMin,read,state:drc.state,failedItems:drc.failedItems,violations:drc.totalCount,target});
}
return {host:eda.sys_Environment.getEditorCurrentVersion(),boardId:boards[0].uuid,ruleBefore:rule,otherClassRules:Object.keys(original.Physics.Track).filter(k=>k!=='trackWidth'),copper,
        regionCount:regs.length,assignments,lines,calibrations:results};
"""

def run():
    board=next(b for b in MANIFEST["boards"] if b["id"]=="bmp280")
    cache=Path(os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home()/".cache")
    raw=get_board(board,cache/"ChatElectra/holdout-v1",False)
    payload=inspect_eagle(raw,board["targetNet"])[2].encode()
    with tempfile.TemporaryDirectory(prefix="ce-bmp-layer-calibration-") as t:
        d=Path(t)
        seed=json.loads(subprocess.check_output(["node",str(ROOT.parent/"extension/scripts/routing-benchmark.mjs"),"--export",str(d/"seed")]))
        with hidden(Path(seed["projectPath"])) as cv:
            project=import_project(d,cv,d/"import",payload,".brd")
        with hidden(project) as ses:
            data=invoke(d,ses,SCRIPT)
    return {"board":board["id"],"maskedSha256":digest(payload),"unit":"mil for test minima, mm for native readback",**data}


def verify(data):
    if data["host"]!="4.1.128" or data["regionCount"]!=0:
        raise ValueError("Unexpected host version or board region rules")
    layers={p["id"]:p["layer"] for p in data["lines"] if abs(p["widthMil"]-10)<0.001}
    for sample in data["calibrations"]:
        bottom=sample["bottomMin"] if sample["bottomMin"] is not None else sample["topMin"]
        expected={i for i,layer in layers.items() if (sample["topMin"] if layer==1 else bottom)>10}
        observed={obj for v in sample["target"] if v["kind"]=="Track Error" for obj in (v["obj1"],v.get("obj2")) if obj in layers}
        if observed!=expected:
            raise ValueError("Native target-track DRC does not match this rule interpretation")

if __name__=="__main__":
    opts=argparse.ArgumentParser();opts.add_argument("--out",type=Path,required=True);args=opts.parse_args()
    data=run()
    verify(data)
    with args.out.open("x",encoding="utf8",newline="\n") as out:out.write(json.dumps(data,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps([{k:s[k] for k in ("topMin","bottomMin","violations")} for s in data["calibrations"]]))
