"""Calibrate the imported ESP32-PoE Default track bounds in a disposable masked board."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import tempfile

from holdout import MANIFEST, ROOT, digest, get_board, inspect_kicad
from import_live import hidden, import_project, invoke
from probe_poured import FOCUS
from probe_tinyfpga_paired_workbench import node


BEFORE = FOCUS + r"""
let boards;
for (let i=0;i<30&&!boards?.length;i++){
  boards=await eda.dmt_Pcb.getAllPcbsInfo();
  if(!boards?.length) await new Promise(resolve=>setTimeout(resolve,250));
}
if(boards?.length!==1) throw Error('expected one imported board');
const boardId=boards[0].uuid;
await focusProbeBoard(boardId);
const net='/ESP_EN';
const [rules,assignments,pairRules,regionRules,regions,page,rats,lines,layers]=await Promise.all([
  eda.pcb_Drc.getCurrentRuleConfiguration(),eda.pcb_Drc.getNetRules(),eda.pcb_Drc.getNetByNetRules(),
  eda.pcb_Drc.getRegionRules(),eda.pcb_PrimitiveRegion.getAll(),eda.pcb_Primitive.findPrimitives({types:['Region'],limit:100}),
  eda.pcb_Document.getRatlines({net,limit:100}),eda.pcb_PrimitiveLine.getAll(net),eda.pcb_Layer.getAllLayers()]);
const active=await eda.pcb_Document.getCalculatingRatlineStatus();
if(page.hasMore||rats.hasMore||rats.items.length!==1||active!=='active')
  throw Error('incomplete region/ratline enumeration '+JSON.stringify({regions:regions.length,summaries:page.items.length,
    regionTruncated:page.hasMore,rats:rats.items.length,ratTruncated:rats.hasMore,active}));
const regionIds=new Set(page.items.map(p=>p.primitiveId));
const records=[];
for(const row of (await eda.sys_FileManager.getDocumentSource()).split(/\r?\n/)){
  if(!row.trim())continue;
  const split=row.indexOf('||'),head=JSON.parse(row.slice(0,split));
  if(regionIds.has(head.id)) records.push({head,data:JSON.parse(row.slice(split+2,row.endsWith('|')?-1:undefined))});
}
return {host:eda.sys_Environment.getEditorCurrentVersion(),boardId,net,rat:rats.items[0],rule:rules.config.Physics.Track.Default,
  pairRules,regionRules,assignments:assignments.filter(row=>row.name===net||row.sub?.some(m=>m.name===net)),
  layers:layers.filter(l=>l.layerStatus!==0&&['SIGNAL','PLANE'].includes(l.type)),
  regionSummaries:page.items,regionSourceRecords:records,regions:regions.map(r=>{
    const id=r.getState_PrimitiveId(),summary=page.items.find(p=>p.primitiveId===id);
    if(summary?.type!=='Region'||summary.layerId!==r.getState_Layer()) throw Error('region lookup mismatch');
    return {id,layer:summary.layerId,types:r.getState_RuleType(),name:r.getState_RegionName(),bbox:summary.bbox,
      widthMil:r.getState_LineWidth(),path:r.getState_ComplexPolygon().getSource()};
  }),
  lines:lines.map(l=>({id:l.getState_PrimitiveId(),layer:l.getState_Layer(),widthMil:l.getState_LineWidth(),
    a:[l.getState_StartX(),l.getState_StartY()],b:[l.getState_EndX(),l.getState_EndY()]}))};
"""

SAMPLE = """
const focused = async()=>{if((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!==input.boardId)
  throw Error('wrong calibration board');};
await focused();
const cfg=(await eda.pcb_Drc.getCurrentRuleConfiguration()).config;
if (input.rows) {
  cfg.Physics.Track.Default.form.data=input.rows;
  if(!await eda.pcb_Drc.overwriteCurrentRuleConfiguration(cfg)) throw Error('rule write failed');
}
const read=(await eda.pcb_Drc.getCurrentRuleConfiguration()).config.Physics.Track.Default.form;
const drc=await eda.pcb_Drc.checkDetailed();
if(drc.failedItems||!['passed','failed'].includes(drc.state)||drc.violations.length!==drc.totalCount)
  throw Error('incomplete DRC');
await focused();
const ids=new Set(input.ids);
return {read,state:drc.state,totalCount:drc.totalCount,failedItems:drc.failedItems,
  target:drc.violations.filter(v=>ids.has(v.obj1)||ids.has(v.obj2)).map(v=>({kind:v.errorType,rule:v.ruleName,
    obj1:v.obj1,obj2:v.obj2,layers:v.layerIds,clearance:v.clearance,explanation:v.explanation}))};
"""


@contextmanager
def prepared_mask(cache):
    board = next(b for b in MANIFEST["boards"] if b["id"] == "esp32-poe")
    raw = get_board(board, cache, False)
    payload = inspect_kicad(raw, board["targetNet"])[2].encode()
    frozen = next(b for b in json.loads((ROOT / "holdout-native-import.json").read_text(encoding="utf8"))["boards"]
                  if b["id"] == board["id"])
    if digest(payload) != frozen["maskedSha256"]:
        raise ValueError("Unexpected masked PCB")
    with tempfile.TemporaryDirectory(prefix="ce-holdout-native-esp32-rule-") as temp:
        work = Path(temp)
        seed = json.loads(subprocess.check_output(["node", str(ROOT.parent / "extension/scripts/routing-benchmark.mjs"),
                                                   "--export", str(work / "seed")], encoding="utf8"))
        with hidden(Path(seed["projectPath"])) as converter:
            project = import_project(work, converter, work / "masked", payload, ".kicad_pcb")
        with hidden(project) as session:
            prep = node(work, "native_baseline.mjs", {"session":session, "directory":str(work), "net":board["targetNet"],
                        "mode":"R1-deterministic", "layer":2, "preparedHierarchyOnly":True})
            if prep.get("status") != "prepared" or prep.get("beforeRatlines") != 1:
                raise ValueError("Independent input preparation did not reproduce the open target gap")
            yield work, session, board, raw, payload, prep


def run(cache):
    with prepared_mask(cache) as (work, session, board, raw, payload, _prep):
        native = invoke(work, session, BEFORE)
        original = native["rule"]["form"]["data"]
        if (native["host"] != "4.1.128" or list(original) != ["1"] or native["rule"]["unit"] != "mm" or
                native["rule"]["form"]["status"] != 1 or len(native["lines"]) != 28):
            raise ValueError("Unexpected baseline track rule or target copper")
        low = {"minValue": 0.2032, "defaultValue": 0.2032, "maxValue": 2.54}  # 8..100 mil
        high = {"minValue": 0.1016, "defaultValue": 0.1016, "maxValue": 0.127}  # 4..5 mil
        trials = [("baseline", None), ("all-min-8", {"1": low}), ("all-max-5", {"1": high}),
                  ("bottom-default", {"1": low, "2": original["1"]}),
                  ("bottom-max-5", {"1": original["1"], "2": high}),
                  ("bottom-min-8", {"1": original["1"], "2": low}), ("restored", original)]
        samples = []
        for name, rows in trials:
            inputs = {"boardId": native["boardId"], "ids": [l["id"] for l in native["lines"]], "rows": rows}
            observation = invoke(work, session, "const input=" + json.dumps(inputs) + ";\n" + SAMPLE)
            samples.append({"name":name, "requested":rows or original, **observation})
    return {"board": board["id"], "revision": board["revision"], "sourceSha256":digest(raw),
            "maskedSha256":digest(payload), "units":"native rule in mm; PCB geometry in mil", **native, "samples":samples}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", required=True, type=Path)
    cli.add_argument("--cache-dir", type=Path, default=Path(os.environ.get("LOCALAPPDATA") or
                     os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "ChatElectra/holdout-v1")
    args = cli.parse_args()
    if args.out.exists():
        cli.error("Output already exists")
    data = run(args.cache_dir)
    with args.out.open("x", encoding="utf8", newline="\n") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print([(s["name"],s["totalCount"],len(s["target"])) for s in data["samples"]])
