"""Measure the bottom Gerber and DRC with three footprint drawing records individually omitted."""

import argparse
import base64
from io import BytesIO
import json
from pathlib import Path
import re
import tempfile
from zipfile import ZipFile

from holdout import ROOT, digest
from import_live import hidden, invoke
from probe_keygle import convert
from probe_tinyfpga_paired_workbench import node
from run_keygle_mask import drc_new


# Diagnostic mutations on an in-memory archive, never passed into a solver.
# A shared footprint changes every instance. The PCB member stays byte-identical.
RECORDS = {
    48: ("FOOTPRINT/20aa89f125be4389a385cdf2ad8b83d7.efoo", "POLY", "e2"),
    49: ("FOOTPRINT/099d137bde9746588bfdf9f788024386.efoo", "FILL", "e28"),
    50: ("FOOTPRINT/20aa89f125be4389a385cdf2ad8b83d7.efoo", "FILL", "e20"),
}


def omit(raw, layer):
    member, kind, ident = RECORDS[layer]
    edited = BytesIO()
    removed = []
    with ZipFile(BytesIO(raw)) as src, ZipFile(edited, "w") as dst:
        for info in src.infolist():
            data = src.read(info)
            if info.filename == member:
                kept = []
                for line in data.splitlines(keepends=True):
                    record = json.loads(line)
                    if record[:2] == [kind, ident]:
                        if record[3:5] != ["", layer]:
                            raise ValueError("Unexpected footprint drawing role")
                        removed.append(record)
                    else:
                        kept.append(line)
                data = b"".join(kept)
            dst.writestr(info, data)
    if len(removed) != 1:
        raise ValueError("Expected one identified source drawing")
    return edited.getvalue(), {"member": member, "removed": removed[0]}


OBSERVE = """
const guard=async()=>{const doc=await eda.dmt_SelectControl.getCurrentDocumentInfo();
 if(doc?.uuid!==id||doc.documentType!==3)throw Error('wrong observation PCB');};
await guard();
const r=await eda.pcb_Document.getRatlines({net:'KEY1',limit:10});
if(r.hasMore||r.items.length!==1)throw Error('need one target gap');
const {start:a,end:b}=r.items[0], pad=8.5;
const bbox={left:Math.min(a.x,b.x)-pad,right:Math.max(a.x,b.x)+pad,
 bottom:Math.min(a.y,b.y)-pad,top:Math.max(a.y,b.y)+pad};
const region=await eda.pcb_Primitive.findPrimitives({bbox,limit:1000});
if(region.hasMore)throw Error('incomplete local object enumeration');
const graphics=region.items.filter(p=>[48,49,50].includes(p.layerId));
const layers=(await eda.pcb_Layer.getAllLayers()).filter(l=>[48,49,50].includes(l.id))
 .map(l=>({id:l.id,name:l.name,type:l.type,layerStatus:l.layerStatus}));
const g=await eda.pcb_ManufactureData.getGerberFile('bottom-full',false,'mm',
 {integerNumber:4,decimalNumber:5},{metallicDrillingInformation:false,nonMetallicDrillingInformation:false,
 drillTable:false,flyingProbeTestingFile:false},[{layerId:2,isMirror:false}]);
const bytes=new Uint8Array(await g.arrayBuffer());let binary='';
for(let i=0;i<bytes.length;i+=16384)binary+=String.fromCharCode(...bytes.subarray(i,i+16384));
await guard();
return {bbox,graphics,layers,archive:btoa(binary)};
"""


def read_arm(output, name, payload):
    with tempfile.TemporaryDirectory(prefix="ce-keygle-") as temp:
        work = Path(temp)
        project = convert(work, payload)
        with hidden(project) as session:
            snap = node(work, "keygle-snapshot.mjs", {"work":temp, "session":session, "nets":["KEY1"]})
            field = invoke(work, session, "const id=" + json.dumps(snap["boardId"]) + ";\n" + OBSERVE)
    with ZipFile(BytesIO(base64.b64decode(field.pop("archive"), validate=True))) as archive:
        files = [i for i in archive.namelist() if i.lower().endswith(".gbl")]
        if len(files) != 1:
            raise ValueError("Expected one full bottom Gerber")
        plot = archive.read(files[0])
    (output / (name + ".gbl")).write_bytes(plot)
    normalized, n = re.subn(rb"(?m)^G04 EasyEDA Pro v[0-9.]+, [0-9 :\-]+\*\r?$", b"G04 timestamp*", plot)
    if n != 1:
        raise ValueError("Unexpected generator header")
    return {**field, "bridge":snap["bridge"], "boardId":snap["boardId"], "drc":snap["drc"],
            "rats":snap["rats"], "ruleHash":snap["ruleHash"], "copperLines":len(snap["lines"]),
            "plotSha256":digest(plot), "plotIgnoringTimestampSha256":digest(normalized)}


def drawing_signature(plot):
    """Preserve every plot command and macro, resolving only aperture selection and build time."""
    apertures = {}
    used = set()
    commands = []
    timestamps = 0
    for line in plot.decode("ascii").rstrip("\r\n").splitlines():
        if re.fullmatch(r"G04 EasyEDA Pro v[0-9.]+, [0-9 :\-]+\*", line):
            timestamps += 1
        elif m := re.fullmatch(r"%ADD([1-9]\d+)([^*]+)\*%", line):
            if m[1] in apertures:
                raise ValueError("Redefined aperture")
            apertures[m[1]] = m[2]
        elif m := re.fullmatch(r"(?:G54)?D([1-9]\d+)\*", line):
            used.add(m[1])
            commands.append(["select", apertures[m[1]]])
        else:
            if re.search(r"D[1-9]\d+", line) or line.startswith(("%ADD", "%AB")):
                raise ValueError("Unrecognized aperture use or definition")
            commands.append(["verbatim", line])
    if timestamps != 1 or not used or not commands or commands[-1] != ["verbatim", "M02*"]:
        raise ValueError("Incomplete LCEDA copper plot")
    return {"commandCount":len(commands), "sha256":digest(json.dumps(commands,separators=(",",":")).encode()),
            "unusedDefinitions":{k:v for k,v in apertures.items() if k not in used}}


def replay(directory):
    report = json.loads((directory/"report.json").read_bytes())
    raw_base = (directory/"baseline.gbl").read_bytes()
    base = drawing_signature(raw_base)
    ref = report["baseline"]
    if digest(raw_base) != ref["plotSha256"] or not report["archiveStillMatches"]:
        raise ValueError("Source archive or Gerber digest differs")
    rows = {}
    for layer, (_, kind, ident) in RECORDS.items():
        arm = report["arms"][str(layer)]
        raw = (directory/f"{layer}.gbl").read_bytes()
        drawing = drawing_signature(raw)
        host = arm["observed"]
        removed = arm["mutation"]["removed"]
        role = [g for g in ref["graphics"] if g["layerId"]==layer]
        if (digest(raw) != host["plotSha256"] or len(role)!=1 or not(role[0].get("designator") and role[0].get("componentId"))
                or removed[:2] != [kind,ident] or removed[3:5] != ["",layer]
                or [role[0]["primitiveId"]] != arm["absentIdsInsideWindow"] or role[0] in host["graphics"]
                or any(g["primitiveId"]==role[0]["primitiveId"] for g in host["graphics"])
                or sorted((g["primitiveId"],g["layerId"]) for g in ref["graphics"] if g["layerId"]!=layer)
                    != sorted((g["primitiveId"],g["layerId"]) for g in host["graphics"])
                or ref["ruleHash"] != host["ruleHash"] or ref["rats"] != host["rats"]
                or ref["copperLines"] != host["copperLines"] or ref["layers"] != host["layers"]
                or drc_new(ref["drc"],host["drc"]) or drc_new(host["drc"],ref["drc"])
                or drawing["sha256"] != base["sha256"]):
            raise ValueError(f"Layer {layer} drawing/DRC isolation check failed")
        rows[layer] = {"removedInWindow":role[0]["primitiveId"],"drc":len(host["drc"]),**drawing}
    return {"status":"passed","baseline":base,"omissions":rows}


def run(path, output, report):
    raw = path.read_bytes()
    expected = json.loads((ROOT/"native-holdout"/"mask-preflight.json").read_bytes())["maskedSha256"]
    if digest(raw) != expected:
        raise ValueError("Unexpected frozen archive")
    report["maskedSha256"] = expected
    ref = report["baseline"] = read_arm(output, "baseline", raw)
    dump(output, report)
    for layer in RECORDS:
        modified, mutation = omit(raw, layer)
        arm = read_arm(output, str(layer), modified)
        original_ids = {item["primitiveId"] for item in ref["graphics"] if item["layerId"] == layer}
        current_ids = {item["primitiveId"] for item in arm["graphics"] if item["layerId"] == layer}
        removed = sorted(original_ids - current_ids)
        report["arms"][layer] = {"mutation":mutation, "archiveSha256":digest(modified),
                                 "observed":arm, "absentIdsInsideWindow":removed,
                                 "addedDrc":drc_new(ref["drc"],arm["drc"]),
                                 "removedDrc":drc_new(arm["drc"],ref["drc"]),
                                 "sameFullBottomPlot":ref["plotIgnoringTimestampSha256"]==arm["plotIgnoringTimestampSha256"]}
        dump(output, report)
    report["archiveStillMatches"] = digest(path.read_bytes()) == expected
    report["status"] = "measured"


def dump(output, report):
    (output/"report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False)+"\n",encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--masked", type=Path, help="Capture into a new directory. Otherwise replay its report.")
    args = parser.parse_args()
    output = args.directory.resolve()
    if not args.masked:
        print(json.dumps(replay(output), indent=2))
        raise SystemExit(0)
    output.mkdir(parents=True, exist_ok=False)
    report = {"status":"incomplete", "arms":{}}
    try:
        run(args.masked, output, report)
    finally:
        dump(output, report)
    print(json.dumps({"status":report["status"], "arms":list(report["arms"])}))
