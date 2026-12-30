"""Import original/masked holdouts to disposable native LCEDA projects and reopen."""
import argparse
import base64
from collections import Counter
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import gzip
from xml.etree import ElementTree as ET

from holdout import MANIFEST, ROOT, digest, get_board, inspect_eagle, inspect_kicad


def cli(*args):
    executable = os.getenv("CHATELECTRA_LCEDA_CLI") or "lceda-pro"
    proc = subprocess.run([executable, *args], capture_output=True, text=True,
                          encoding="utf-8", timeout=85, errors="replace")
    reply = json.loads(proc.stdout)
    if not reply.get("ok"):
        raise RuntimeError(str(reply.get("error")))
    return reply["value"]


@contextmanager
def hidden(project):
    # A headless window inherits the global mode by default. In ONLINE, the
    # frontend can try to import the path instead of opening the local fixture.
    # Never switch global mode or retry online on old, incompatible hosts.
    help_text = subprocess.check_output([os.getenv("CHATELECTRA_LCEDA_CLI") or "lceda-pro","open","--help"],
                                        text=True, encoding="utf-8", errors="replace", timeout=15)
    scoped = "--mode" in help_text
    if not scoped and cli("mode","query").get("mode","").upper() not in ("OFFLINE", "HALF_OFFLINE"):
        raise ValueError("CLI lacks per-session offline mode. Not opening local data in an online window.")
    mode = ["--mode","offline"] if scoped else []
    opened = cli("open","--headless","true",*mode,"--path",str(project))
    if not opened["headless"] or Path(opened["path"]).resolve() != project.resolve():
        raise ValueError("Session is not the requested disposable project")
    session = opened["sessionId"]
    try:
        if (opened.get("mode") or "OFFLINE").upper() not in (("OFFLINE",) if scoped else ("OFFLINE","HALF_OFFLINE")):
            raise ValueError("expected a local OFFLINE fixture")
        yield session
    finally:
        closed = cli("session","close","--session",session,"--destroy","true")
        if closed["sessionId"] != session or closed["status"] != "closed":
            raise RuntimeError("Hidden editor did not close")


def invoke(directory, session, source):
    file = directory/"probe.js"
    file.write_text(source,encoding="utf-8")
    return cli("invoke","--session",session,"--code-file",str(file),"--timeout","65000")


def source_inventory(raw, board):
    target = board["targetNet"]
    if board["path"].endswith(".brd"):
        xml = ET.fromstring(raw)
        signals = xml.findall("./drawing/board/signals/signal")
        padmap = [(s.attrib["name"],p.attrib["element"],p.attrib["pad"]) for s in signals for p in s.findall("contactref")]
        names = sorted(s.attrib["name"] for s in signals)
        texts = [(3 if t.get("layer")=="21" else 4,"".join(t.itertext()))
                 for t in xml.findall("./drawing/board/plain/text") if t.get("layer") in ("21","22")]
        return {"nets":names, "padMap":padmap, "silkTexts":texts, "vias":sum(len(s.findall("via")) for s in signals),
                "refs":sorted(p.attrib["name"] for p in xml.findall("./drawing/board/elements/element"))}
    text = raw.decode("utf-8").replace("\r\n","\n")
    names = {c:n.strip('"') for c,n in re.findall(r"^  \(net (\d+) ([^\n]+)\)$", text, re.M)}
    refs, padmap = [], []
    for mod in re.findall(r"^  \(module [\s\S]*?^  \)", text, re.M):
        ref = re.search(r'^    \(fp_text reference ("[^"]+"|[^\s()]+)',mod,re.M)[1].strip('"')
        refs.append(ref)
        primitives = re.split(r"(?=^    \()",mod,flags=re.M)
        for pad in (p for p in primitives if p.startswith("    (pad ")):
            number = re.match(r'    \(pad ("[^"]*"|[^\s()]+)',pad)[1].strip('"')
            match = re.search(r"\(net (\d+) ",pad)
            if match and names[match[1]]:
                padmap.append((names[match[1]],ref,number))
    assert target in names.values()
    texts = []
    for statement in re.findall(r"^  \(gr_text [\s\S]*?^  \)",text,re.M):
        match = re.match(r'^  \(gr_text ("(?:\\.|[^"\\])*"|[^\s()]+)',statement)
        layer = re.search(r'\(layer "?([FB])\.SilkS"?\)',statement)
        if match and layer:
            value = match[1]
            if value.startswith('"'):
                value = value[1:-1].replace(r"\n","\n").replace(r'\"','"').replace(r"\\","\\")
            texts.append((3 if layer[1]=="F" else 4,value))
    return {"nets":sorted(n for n in names.values() if n), "padMap":padmap, "silkTexts":texts,
            "vias":len(re.findall(r"^  \(via ",text,re.M)), "refs":sorted(refs)}


SNAPSHOT = """
let list;
for(let i=0;i<24&&!list?.length;i++){
 list=await eda.dmt_Pcb.getAllPcbsInfo();
 if(!list?.length)await new Promise(r=>setTimeout(r,300));
}
if(list?.length!==1)throw Error('expected one PCB in imported project, received '+String(list?.length));
const id=list[0].uuid;
const tab=await eda.dmt_EditorControl.openDocument(id);
if(!tab||!await eda.dmt_EditorControl.waitForDocumentReady(tab,18000)||
 (await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!==id)throw Error('wrong PCB focus');
const [components,ls,names,vias,lines,strings]=await Promise.all([eda.pcb_PrimitiveComponent.getAll(),
 eda.pcb_Layer.getAllLayers(),eda.pcb_Net.getAllNetsName(),eda.pcb_PrimitiveVia.getAll(),
 eda.pcb_PrimitiveLine.getAll(),eda.pcb_PrimitiveString.getAll()]);
if(![components,ls,names,vias,lines].every(Array.isArray))throw Error('Incomplete SDK arrays: '+[components,ls,names,vias,lines].map(x=>x?.length).join(','));
const copper=ls.filter(l=>l.layerStatus!==0 && (l.type==='SIGNAL'||l.type==='PLANE')).map(l=>l.id);
const pins=[],refs=[];
for(const c of components) {
 const ref=c.getState_Designator();
 refs.push(ref);
 for(const p of await c.getAllPins()) if(p.getState_Net())pins.push([p.getState_Net(),ref,p.getState_PadNumber()]);
}
const primitives={};let cursor;
const cursors=new Set();
for(let page=0;page<1000;page++){
 const r=await eda.pcb_Primitive.findPrimitives({layers:[3,4],limit:1000,cursor});
 for(const obj of r.items){
  const key=String(obj.layerId)+'/'+obj.type;primitives[key]=(primitives[key]||0)+1;
 }
 if(!r.hasMore)break;
 if(!r.nextCursor||cursors.has(r.nextCursor)||page===999)throw Error('incomplete primitive scan');
 cursors.add(r.nextCursor);cursor=r.nextCursor;
}
const targetLines=lines.filter(l=>l.getState_Net()===net&&copper.includes(l.getState_Layer()))
 .map(l=>[l.getState_Layer(), l.getState_StartX(),l.getState_StartY(),l.getState_EndX(),l.getState_EndY(),l.getState_LineWidth()]);
const silkTexts=strings.filter(s=>[3,4].includes(s.getState_Layer())).map(s=>[s.getState_Layer(),s.getState_Text()]);
return {pcbId:id,names,refs,pins,copper,vias:vias.length,targetLines,primitives,silkTexts};
"""


def summarize(native, original, counts, net, masked):
    def sample(a,b):
        return {"missing":list((a-b).elements())[:8],"extra":list((b-a).elements())[:8]}
    src_pads = Counter(map(tuple, original["padMap"]))
    real_pads = Counter(map(tuple, native["pins"]))
    pairs = [(net,p,n) for net,p,n in real_pads.elements()]
    src_silk = Counter(original["silkTexts"])
    missing_silk = src_silk-Counter(map(tuple,native["silkTexts"]))
    silks = {key:val for key,val in native["primitives"].items() if key.split("/")[0] in ("3","4")}
    checks = {"layers":len(native["copper"])==counts["copperLayers"], "designators":Counter(native["refs"])==Counter(original["refs"]),
              "netNames":set(native["names"])==set(original["nets"]), "netPadMembership":src_pads==real_pads,
              "vias":native["vias"]==original["vias"], "targetCopperRecordCount":len(native["targetLines"])==counts["targetTrackRecords"]-int(masked),
              "boardSilkTextCovered":not bool(missing_silk) if src_silk else None}
    return {"boardId":native["pcbId"], "checks":checks,
            "nativeCounts":{"components":len(native["refs"]),"nets":len(native["names"]),"vias":native["vias"],
                            "copperLayers":native["copper"],"namedPads":sum(real_pads.values()),"targetLines":len(native["targetLines"])},
            "sourceCounts":{**counts,"vias":original["vias"],"namedPads":sum(src_pads.values())},
            "padDifferences":sample(src_pads,real_pads), "designatorDifferences":sample(Counter(original["refs"]),Counter(native["refs"])),
            "netDifferences":sample(Counter(original["nets"]),Counter(native["names"])),
            "targetPads":[[p,n] for name,p,n in sorted(pairs) if name==net], "silkscreenPrimitivesByLayerAndType":silks,
            "sourceBoardSilkTextCount":sum(src_silk.values()), "missingSourceBoardSilkTexts":list(missing_silk.elements())[:8]}


def import_project(directory, session, folder, data, ext, file_type=None):
    folder.mkdir()
    filename = json.dumps(folder.name+ext)
    fmt = file_type or ("EAGLE" if ext == ".brd" else "KiCad")
    compressed = len(data)>650000
    payload = json.dumps(base64.b64encode(gzip.compress(data) if compressed else data).decode())
    unpack = ("await (async()=>{const r=new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip')).getReader();"
              "const chunks=[];for(;;){const v=await r.read();if(v.done)break;chunks.push(v.value)}return new Blob(chunks)})()"
              if compressed else "bytes")
    script = ("const bytes=Uint8Array.from(atob("+payload+"),c=>c.charCodeAt(0));const file=new File(["+unpack+"],"+filename+");"
              "const project=await eda.sys_FileManager.importProjectByProjectFile(file,"+json.dumps(fmt)+
              ",{importOption:'ImportDocument',associate3DModel:false},{operation:'Offline Client Local Path',folderPath:"+
              json.dumps(str(folder))+"}); return {id:project?.uuid};")
    imported = invoke(directory,session,script)
    files = list(folder.rglob("*.eprj3"))
    if not imported.get("id") or len(files)!=1:
        raise ValueError("Import did not create one native project")
    return files[0]


def probe(board, cache, directory, source_session):
    raw = get_board(board, cache, False)
    ext = Path(board["path"]).suffix
    fmt = "EAGLE" if ext==".brd" else "KiCad"
    counts, edge, masked = (inspect_eagle if fmt=="EAGLE" else inspect_kicad)(raw,board["targetNet"])
    original = source_inventory(raw,board)
    out = {"id":board["id"],"format":fmt,"targetNet":board["targetNet"],"sourceSha256":digest(raw),"maskedSha256":digest(masked.encode())}
    segments = []
    for variant, data in [("original",raw),("masked",masked.encode())]:
        project = import_project(directory, source_session, directory/(board["id"]+"-"+variant), data, ext)
        with hidden(project) as session:
            native = invoke(directory,session,"const net="+json.dumps(board["targetNet"])+";"+SNAPSHOT)
        segments.append(native["targetLines"])
        out[variant] = summarize(native,original,counts,board["targetNet"],variant=="masked")
    def line_key(l):
        layer,x,y,xx,yy,w = l
        return (layer,*sorted(((round(x,4),round(y,4)),(round(xx,4),round(yy,4)))),round(w,5))
    before,after=[Counter(map(line_key,l)) for l in segments]
    removed,added=list((before-after).elements()),list((after-before).elements())
    out["targetCopperDiff"]={"removed":len(removed),"added":len(added),"removedGeometryMil":removed[:2]}
    out["referenceWidthMm"]=float(edge["width"])
    return out


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--board",action="append",choices=[b["id"] for b in MANIFEST["boards"]])
    base=os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home()/".cache"
    parser.add_argument("--cache-dir",type=Path,default=Path(base)/"ChatElectra"/"holdout-v1")
    args=parser.parse_args()
    records=[]
    with tempfile.TemporaryDirectory(prefix="ce-native-import-") as td:
        directory=Path(td)
        seed=json.loads(subprocess.check_output(["node",str(ROOT.parent/"extension/scripts/routing-benchmark.mjs"),
                                                "--export",str(directory/"seed")],encoding="utf-8"))
        with hidden(Path(seed["projectPath"])) as source:
            for board in MANIFEST["boards"]:
                if not args.board or board["id"] in args.board:
                    try:
                        records.append(probe(board,args.cache_dir,directory,source))
                    except (RuntimeError,ValueError,OSError,subprocess.SubprocessError) as exc:
                        records.append({"id":board["id"],"error":str(exc)})
    return {"stage":"official-offline-import-and-independent-reopen","boards":records}


if __name__=="__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    data=main()
    print(json.dumps(data,ensure_ascii=False,indent=2))
    raise SystemExit(int(any("error" in b for b in data["boards"])))
