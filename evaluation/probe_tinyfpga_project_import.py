"""Import the pinned KiCad project and read its actual schematic netlist after reopening."""

import argparse
from base64 import b64encode
from collections import Counter, defaultdict
from io import BytesIO
import json
from pathlib import Path
import subprocess
import tempfile
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from holdout import ROOT, digest
from import_live import hidden, invoke
from probe_whole_board_copy import draw_signature
from tinyfpga_electrical import REPO, REV, HASHES, read_export


ARCHIVE_URL = f"https://codeload.github.com/{REPO}/zip/{REV}"
INPUT_HASH = "6155918517efe385a8929adca8f713b9ea695104afd600844f1acaf1f70b1ca3"
INVENTORY = """
let project;
for(let i=0;i<40 && !project?.uuid;i++){
  project=await eda.dmt_Project.getCurrentProjectInfo();
  if(!project?.uuid)await new Promise(r=>setTimeout(r,250));
}
if(!project?.uuid || !await eda.dmt_Project.waitForReady(project.uuid,15000))throw Error('no ready project');
const boards=await eda.dmt_Board.getAllBoardsInfo();
const pcbs=await eda.dmt_Pcb.getAllPcbsInfo();
const schematics=await eda.dmt_Schematic.getAllSchematicsInfo();
return {project:project.uuid,boards:boards.map(b=>({name:b.name,pcb:b.pcb?.uuid,schematic:b.schematic?.uuid})),
  pcbs:pcbs.map(p=>({uuid:p.uuid,name:p.name,project:p.parentProjectUuid})),
  schematics:schematics.map(s=>({uuid:s.uuid,name:s.name,project:s.parentProjectUuid,
    pages:s.page.map(p=>({uuid:p.uuid,name:p.name,parent:p.parentSchematicUuid}))}))};
"""
FOCUS_PAGE = """
if(!await eda.dmt_Project.waitForReady(q.project,15000))throw Error('wrong project');
const info=await eda.dmt_Schematic.getSchematicPageInfo(q.page);
if(info?.parentSchematicUuid!==q.schematic)throw Error('wrong schematic');
const tab=await eda.dmt_EditorControl.openDocument(q.page);
if(!tab||!await eda.dmt_EditorControl.waitForDocumentReady(tab,15000))throw Error('page not ready');
async function guard(){
  const active=await eda.dmt_SelectControl.getCurrentDocumentInfo();
  if(active?.tabId!==tab||active.uuid!==q.page||active.documentType!==1||active.parentProjectUuid!==q.project)
    throw Error('wrong active schematic page');
}
await guard();
"""
PAGE = FOCUS_PAGE + """
const drawing=await eda.sys_FileManager.getDocumentSource();
const netlist=await eda.sch_Netlist.getNetlist('JLCEDA');
await guard();
return {drawing,netlist};
"""
PCB = """
const tab=await eda.dmt_EditorControl.openDocument(q.pcb);
if(!tab||!await eda.dmt_EditorControl.waitForDocumentReady(tab,15000))throw Error('PCB not ready');
async function guard(){
  const active=await eda.dmt_SelectControl.getCurrentDocumentInfo();
  if(active?.tabId!==tab||active.uuid!==q.pcb||active.documentType!==3||active.parentProjectUuid!==q.project)
    throw Error('wrong active PCB');
}
await guard();
const parts=[];
for(const c of await eda.pcb_PrimitiveComponent.getAll()){
  const pins=await c.getAllPins();
  parts.push({ref:c.getState_Designator(),uid:c.getState_UniqueId()??null,
    pins:pins.map(p=>[p.getState_PadNumber(),p.getState_Net()]).sort()});
}
await guard();
return parts.sort((a,b)=>a.ref.localeCompare(b.ref));
"""


def project_input(archive):
    prefix = f"TinyFPGA-BX-{REV}/board/"
    output = BytesIO()
    files = {}
    with ZipFile(BytesIO(archive)) as upstream, ZipFile(output, "w") as project:
        for path in sorted(upstream.namelist()):
            if path.startswith(prefix) and path.endswith((".pro", ".sch", ".lib", ".kicad_pcb", ".kicad_mod")):
                name = path[len(prefix):]
                data = upstream.read(path)
                entry = ZipInfo(name)  # Fixed ZIP timestamp and platform make the input reproducible.
                entry.create_system = 0
                project.writestr(entry, data)
                files[name] = {"bytes": len(data), "sha256": digest(data)}
        reference = upstream.read(prefix + "TinyFPGA-BX.net")
    if digest(output.getvalue()) != INPUT_HASH or digest(reference) != HASHES["TinyFPGA-BX.net"]:
        raise ValueError("Source bytes differ from the frozen design or reference netlist")
    _, expected, _ = read_export(reference)
    return output.getvalue(), files, expected


def electrical_rows(raw):
    if not raw:
        return {"status": "no-netlist-returned"}
    doc = json.loads(raw)
    if isinstance(doc, list) and len(doc) == 1:
        doc = doc[0]
    if not isinstance(doc, dict) or not isinstance(doc.get("components"), dict):
        return {"status": "unrecognized-netlist", "rawSha256": digest(raw.encode())}
    refs, pins, native_ids = [], [], []
    for uid, comp in doc["components"].items():
        ref = comp["props"]["Designator"]
        if not uid or not ref:
            raise ValueError("Missing native component identity")
        refs.append(ref)
        native_ids.append([ref, uid, comp["props"].get("Unique ID")])
        for key, pin in comp["pinInfoMap"].items():
            if str(pin["number"]) != key:
                raise ValueError("Inconsistent native pin identity")
            pins.append([ref, key, pin["net"]])
    return {"status": "observed", "refs": sorted(refs), "nativeIds": sorted(native_ids),
            "pins": sorted(pins), "rawSha256": digest(raw.encode())}


def compare(rows, expected):
    if rows["status"] != "observed":
        return {"status": rows["status"]}
    actual = defaultdict(list)
    for ref, pin, net in rows["pins"]:
        actual[ref, pin].append(net)
    observed = defaultdict(set)
    reference = defaultdict(set)
    for pair, names in actual.items():
        for name in names:
            if name:
                observed[name].add(pair)
    for pair, name in expected.items():
        reference[name].add(pair)
    actual_refs = Counter(rows["refs"])
    ref_match = actual_refs == Counter({ref: 1 for ref, _ in expected})
    common = set(actual) & set(expected)
    exact = sum(actual[pair] == [expected[pair]] for pair in common)
    common_groups = len({frozenset(s) for s in reference.values()} & {frozenset(s) for s in observed.values()})
    return {"status": "observed", "componentRecords": len(rows["refs"]), "referenceSetExact": ref_match,
            "pinRows": len(rows["pins"]), "uniquePins": len(actual), "expectedPins": len(expected),
            "commonPins": len(common), "exactNetNamesAtPin": exact, "namedNativeGroups": len(observed),
            "expectedGroups": len(reference), "matchingEndpointGroups": common_groups,
            "nativeLED": sorted(map(list, observed.get("LED", ()))),
            "expectedLED": sorted(map(list, reference["LED"]))}


def reopen(work, output, expected, result):
    result["phase"] = "read-project-inventory"
    with hidden(output) as session:
        tree = result["inventory"] = invoke(work, session, INVENTORY)
        if any(item["project"] != tree["project"] for item in tree["pcbs"] + tree["schematics"]):
            raise ValueError("Imported document belongs to another project")
        result["pages"] = []
        for sch in tree["schematics"]:
            for page in sch["pages"]:
                if page["parent"] != sch["uuid"]:
                    raise ValueError("Mismatched imported page parent")
                result["phase"] = "read-page-netlist"
                q = {"project": tree["project"], "schematic": sch["uuid"], "page": page["uuid"]}
                record = invoke(work, session, "const q=" + json.dumps(q) + ";" + PAGE)
                rows = electrical_rows(record.get("netlist"))
                result["pages"].append({**q, **draw_signature(record["drawing"], allow_empty=True),
                                        "electrical": rows, "comparison": compare(rows, expected)})
        result["pcbs"] = []
        for pcb in tree["pcbs"]:
            result["phase"] = "read-physical-pad-map"
            q = {"project": tree["project"], "pcb": pcb["uuid"]}
            parts = invoke(work, session, "const q=" + json.dumps(q) + ";" + PCB)
            result["pcbs"].append({**q, "parts": parts})
    result["phase"] = "reopened-and-read"


def convert(work, session, filename, data, folder, mime, file_type):
    folder.mkdir()
    args = {"name": filename, "payload": b64encode(data).decode(), "folder": str(folder), "mime": mime, "type": file_type}
    code = """
    const bytes=Uint8Array.from(atob(q.payload),c=>c.charCodeAt(0));
    try{
      const project=await eda.sys_FileManager.importProjectByProjectFile(new File([bytes],q.name,{type:q.mime}),q.type??undefined,
        {importOption:'ImportDocument',associate3DModel:false},{operation:'Offline Client Local Path',folderPath:q.folder});
      return {returned:project?{uuid:project.uuid,name:project.friendlyName}:null};
    }catch(error){return {error:String(error)}}
    """
    response = invoke(work, session, "const q=" + json.dumps(args) + ";" + code)
    outputs = sorted(folder.rglob("*.eprj3"))
    return {"filename": filename, "mime": mime, "type": file_type, "bytes": len(data), "sha256": digest(data), "sdk": response,
            "files": [p.relative_to(folder).as_posix() for p in sorted(folder.rglob("*")) if p.is_file()]}, outputs


def repack(project, names, *, folder="", deflate=True):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name in sorted(names):
            entry = ZipInfo(folder + name)
            entry.create_system = 0
            archive.writestr(entry, project.read(name), compress_type=ZIP_DEFLATED if deflate else 0)
    return buffer.getvalue()


def probe(work, data, expected, result):
    result["phase"] = "create-disposable-seed"
    seed = json.loads(subprocess.check_output(
        ["node", str(ROOT.parent / "extension/scripts/routing-benchmark.mjs"), "--export", str(work / "seed")]))
    with ZipFile(BytesIO(data)) as project:
        sch = project.read("TinyFPGA-BX.sch")
        pcb = project.read("TinyFPGA-BX.kicad_pcb")
        names = project.namelist()
        nested = repack(project, names, folder="TinyFPGA-BX/", deflate=False)
        deflated = repack(project, names)
        sch_with_libs = repack(project, [n for n in names if n.endswith((".lib", ".sch"))])
        pcb_zip = repack(project, ["TinyFPGA-BX.kicad_pcb"])
    variants = [("project-root", "TinyFPGA-BX.zip", data, ""), ("project-folder", "TinyFPGA-BX.zip", nested, ""),
                ("project-root-mime", "TinyFPGA-BX.zip", data, "application/zip"),
                ("project-deflated-mime", "TinyFPGA-BX.zip", deflated, "application/zip"),
                ("project-autodetect", "TinyFPGA-BX.zip", deflated, "application/zip"),
                ("schematic-with-libraries", "TinyFPGA-BX.zip", sch_with_libs, "application/zip"),
                ("pcb-zip-control", "TinyFPGA-BX.zip", pcb_zip, "application/zip"),
                ("schematic-alone", "TinyFPGA-BX.sch", sch, ""), ("pcb-control", "TinyFPGA-BX.kicad_pcb", pcb, "")]
    result["attempts"] = []
    for label, filename, source, mime in variants:
        result["phase"] = "import-" + label
        with hidden(Path(seed["projectPath"])) as converter:
            attempt, outputs = convert(work, converter, filename, source, work / label, mime,
                                       None if label == "project-autodetect" else "KiCad")
        attempt["variant"] = label
        attempt["projects"] = []
        result["attempts"].append(attempt)
        for output in outputs:
            record = {"file": output.relative_to(work / label).as_posix()}
            attempt["projects"].append(record)
            try:
                reopen(work, output, expected, record)
            except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as error:
                record["error"] = str(error).replace(str(work), "<temporary>")
    result["phase"] = "attempts-complete"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Local copy of the pinned upstream repository ZIP")
    parser.add_argument("--out", required=True, type=Path, help="New receipt path")
    args = parser.parse_args()
    if args.archive:
        archive = args.archive.read_bytes()
    else:
        with urlopen(ARCHIVE_URL, timeout=45) as response:
            archive = response.read(16_000_001)
        if len(archive) > 16_000_000:
            raise ValueError("Unexpectedly large upstream archive")
    data, files, expected = project_input(archive)
    result = {"upstream": ARCHIVE_URL, "revision": REV, "host": subprocess.check_output(
        ["lceda-pro", "--help"]).decode().strip().splitlines()[0], "inputSha256": INPUT_HASH, "files": files}
    with args.out.open("x", encoding="utf-8") as receipt, tempfile.TemporaryDirectory(prefix="ce-bx-sch-") as scratch:
        try:
            probe(Path(scratch), data, expected, result)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            result["error"] = str(error).replace(scratch, "<temporary>")
        receipt.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"phase": result["phase"], "error": result.get("error")}, ensure_ascii=True))
    return int("error" in result or any("error" in project for attempt in result.get("attempts", [])
                                        for project in attempt["projects"]))


if __name__ == "__main__":
    raise SystemExit(main())
