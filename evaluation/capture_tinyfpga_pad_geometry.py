"""Capture TinyFPGA-BX native ownership, pin geometry and raw record fingerprints in a disposable import."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from holdout import ROOT, digest, get_board
from import_live import hidden, import_project, invoke
from probe_poured import focus_import
from tinyfpga_electrical import BOARD


OBSERVE = """
const components=[];
for(const c of await eda.pcb_PrimitiveComponent.getAll()){
  const pins=await c.getAllPins();
  if(!Array.isArray(pins)) throw Error('incomplete native pins');
  components.push({id:c.getState_PrimitiveId(),ref:c.getState_Designator(),layer:c.getState_Layer(),
    xy:[c.getState_X(),c.getState_Y()],angle:c.getState_Rotation(),
    pads:pins.map(p=>({id:p.getState_PrimitiveId(),number:p.getState_PadNumber(),layer:p.getState_Layer(),
      xy:[p.getState_X(),p.getState_Y()],angle:p.getState_Rotation(),shape:p.getState_Pad(),net:p.getState_Net()}))
      .sort((a,b)=>a.id.localeCompare(b.id))});
}
return components.sort((a,b)=>a.id.localeCompare(b.id));
"""


def capture(cache, output):
    if output.exists():
        raise ValueError("Expected a new observation file")
    raw = get_board(BOARD,cache,False)
    with tempfile.TemporaryDirectory(prefix="ce-tinyfpga-pads-") as td:
        work = Path(td)
        seed = json.loads(subprocess.check_output(["node", str(ROOT.parent/"extension/scripts/routing-benchmark.mjs"),
                                                   "--export", str(work/"seed")], encoding="utf8"))
        with hidden(Path(seed["projectPath"])) as session:
            project = import_project(work,session,work/"tinyfpga-bx",raw,".kicad_pcb")
        with hidden(project) as session:
            ids = focus_import(work, session)
            board = ids["source"]
            config = work/"config.json"
            config.write_text(json.dumps({"directory":td,"session":session,"boardId":board}),encoding="utf8")
            bridge = json.loads(subprocess.check_output(["node",str(ROOT/"inspect-import-bridge.mjs"),str(config)],encoding="utf8"))
            guard = "if((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!=="+json.dumps(board)+") throw Error('wrong native PCB');\n"
            read = lambda js: invoke(work,session,guard+js)
            source = "return await eda.sys_FileManager.getDocumentSource();"
            before = read(source)
            geometry = read(OBSERVE)
            if geometry != read(OBSERVE):
                raise ValueError("Geometry or ownership changed between reads")
            # Aggregate diagnostics of the same board for subsequent rule audits.
            rule_counts = read("""
                try {
                  const regional=await eda.pcb_Drc.getRegionRules(),regions=await eda.pcb_PrimitiveRegion.getAll();
                  const nets=await eda.pcb_Drc.getNetRules();
                  const types={}; for(const row of nets) {const type=row.type ?? '(no type)'; types[type]=(types[type]??0)+1;}
                  return {regionRuleCount:regional.length,primitiveRegionCount:regions.length,netRuleTypes:types};
                } catch(e) { return {unavailable:String(e.message)}; }
            """)
            after = read(source)
        for name,blob in [("before",before),("after",after)]:
            (work/(name+".epcb2")).write_bytes(blob.encode())
        records = json.loads(subprocess.check_output(["node",str(ROOT/"tinyfpga-owner-records.mjs"),str(work),board],
                                                    encoding="utf8"))
        result = {"schema":"chatelectra.tinyfpga-native-pads/1","upstreamRevision":BOARD["revision"],
                  "sourceSha256":digest(raw),"boardId":board,"projectId":ids["project"],"hostVersion":ids["hostVersion"],
                  "unit":"mil","bridge":bridge,"sourceBeforeSha256":digest(before.encode()),"sourceAfterSha256":digest(after.encode()),
                  "equalGeometryReadbacks":True,"components":geometry,"records":records,"ruleCounts":rule_counts}
        with output.open("x",encoding="utf8",newline="\n") as f:
            f.write(json.dumps(result,ensure_ascii=False,separators=(",",":"))+"\n")
        print(json.dumps({"components":len(geometry),"pads":sum(len(c["pads"]) for c in geometry),"ruleCounts":rule_counts}))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache",type=Path,default=Path(os.environ.get("LOCALAPPDATA",Path.home()/".cache"))/"ChatElectra/holdout-v1")
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    capture(args.cache,args.out)
