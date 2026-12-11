"""Export manufacturing drills from a frozen single-board input in a disposable LCEDA project."""
import argparse
import base64
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile

from holdout import MANIFEST, ROOT, digest, get_board, inspect_eagle
from import_live import hidden, import_project, invoke
from probe_poured import focus_import


SNAPSHOT = """
const pads=[], components=[], vias=[];
function pad(p,owner){
  const hole=p.getState_Hole();
  if(!hole) return;
  pads.push({owner,id:p.getState_PrimitiveId(),pin:p.getState_PadNumber(),net:p.getState_Net(),
    layer:p.getState_Layer(),xy:[p.getState_X(),p.getState_Y()],rotation:p.getState_Rotation(),
    offset:[p.getState_HoleOffsetX(),p.getState_HoleOffsetY()],holeRotation:p.getState_HoleRotation(),
    hole,plated:p.getState_Metallization()});
}
for(const c of await eda.pcb_PrimitiveComponent.getAll()){
  const id=c.getState_PrimitiveId(),ref=c.getState_Designator();
  components.push({id,ref,layer:c.getState_Layer(),xy:[c.getState_X(),c.getState_Y()],rotation:c.getState_Rotation()});
  const pins=await c.getAllPins();
  if(!Array.isArray(pins)) throw Error('missing pins for '+ref);
  for(const p of pins) pad(p,id);
}
for(const p of await eda.pcb_PrimitivePad.getAll()) pad(p,null);
for(const v of await eda.pcb_PrimitiveVia.getAll()){
  vias.push({id:v.getState_PrimitiveId(),net:v.getState_Net(),xy:[v.getState_X(),v.getState_Y()],
    viaType:v.getState_ViaType(),hole:v.getState_HoleDiameter()});
}
return {components,pads,vias};
"""

EXPORT = """
const file=await eda.pcb_ManufactureData.getGerberFile(archiveName,false,'mm',
  {integerNumber:4,decimalNumber:5},
  {metallicDrillingInformation:true,nonMetallicDrillingInformation:true,drillTable:false,flyingProbeTestingFile:false});
if(!file || file.size>16*1024*1024) throw Error('invalid manufacturing archive');
const bytes=new Uint8Array(await file.arrayBuffer()); let str='';
for(let i=0;i<bytes.length;i+=16384) str+=String.fromCharCode(...bytes.subarray(i,i+16384));
return btoa(str);
"""


def capture(out, cache, board_id="esp32-poe", masked=False):
    board = next(b for b in MANIFEST["boards"] if b["id"] == board_id)
    raw = get_board(board, cache, False)
    if masked:
        if board_id != "qwiic-twist":
            raise ValueError("Masked capture is supported for Qwiic Twist")
        raw = inspect_eagle(raw, board["targetNet"])[2].encode("utf8")
    return capture_input(out, board_id, raw, Path(board["path"]).suffix)


def capture_input(out, board_id, raw, extension):
    """Import these exact board bytes, then read drills after closing and reopening the project."""
    if out.exists():
        raise ValueError("Output must be a new directory")
    with tempfile.TemporaryDirectory(prefix="ce-board-drills-") as td:
        directory = Path(td)
        seed = json.loads(subprocess.check_output(["node", str(ROOT.parent/"extension/scripts/routing-benchmark.mjs"),
                                                   "--export", str(directory/"seed")], encoding="utf8"))
        with hidden(Path(seed["projectPath"])) as session:
            project = import_project(directory, session, directory/board_id, raw, extension)
        with hidden(project) as session:
            ids = focus_import(directory, session)
            pcb = ids["source"]
            capture_config = {"directory":str(directory), "session":session, "boardId":pcb}
            config = directory/"config.json"
            config.write_text(json.dumps(capture_config), encoding="utf8")
            bridge = json.loads(subprocess.check_output(["node", str(ROOT/"inspect-import-bridge.mjs"), str(config)], encoding="utf8"))
            guard = ("if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== "
                     + json.dumps(pcb) + ") throw Error('unexpected PCB');\n")
            native = invoke(directory, session, guard+SNAPSHOT)
            export = "const archiveName="+json.dumps(board_id+"-drills")+";\n"+EXPORT
            archive = base64.b64decode(invoke(directory, session, guard+export), validate=True)
            if native != invoke(directory, session, guard+SNAPSHOT):
                raise ValueError("Native hole inventory changed during export")
            document = invoke(directory, session, guard+"return await eda.sys_FileManager.getDocumentSource();")
        drills = {}
        with ZipFile(io.BytesIO(archive)) as zipped:
            for entry in zipped.infolist():
                if Path(entry.filename).suffix.lower() != ".drl":
                    continue
                name = Path(entry.filename).name
                if name in drills or entry.file_size > 16*1024*1024:
                    raise ValueError("duplicate or oversized drill file")
                drills[name] = zipped.read(entry)
        if not drills:
            raise ValueError("No drill files exported")
        out.mkdir(parents=True)
        (out/"native.epcb2").write_bytes(document.encode())
        (out/"gerber.zip").write_bytes(archive)
        for name, data in drills.items():
            (out/name).write_bytes(data)
        result = {"schema":"chatelectra.holdout-drills/1","sourceSha256":digest(raw),"boardId":pcb,
                  "projectId":ids["project"],"hostVersion":ids["hostVersion"],"session":session,"bridge":bridge,
                  "unit":"mil","equalInventoriesBeforeAfterExport":True,"gerberZipSha256":digest(archive),
                  "nativeDocumentSha256":digest(document.encode()),
                  "drillFiles":{name:digest(d) for name,d in sorted(drills.items())}, **native}
        (out/"native.json").write_text(json.dumps(result, indent=2, ensure_ascii=False)+"\n", encoding="utf8")
        return {"boardId":pcb,"components":len(native["components"]),"pads":len(native["pads"]),
                "vias":len(native["vias"]),"files":result["drillFiles"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--board", choices=["esp32-poe","qwiic-twist"], default="esp32-poe")
    parser.add_argument("--masked", action="store_true", help="import the frozen single-wire Qwiic mask")
    parser.add_argument("--cache", type=Path, default=Path(os.environ.get("LOCALAPPDATA",Path.home()/".cache"))/"ChatElectra/holdout-v1")
    args = parser.parse_args()
    print(json.dumps(capture(args.out, args.cache, args.board, args.masked)))
