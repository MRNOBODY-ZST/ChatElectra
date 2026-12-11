"""Pair the rescued TinyFPGA schematic and original PCB in one editable local LCEDA Board."""

import argparse
from base64 import b64encode
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from holdout import ROOT, digest
from import_live import hidden, invoke
from probe_tinyfpga_project_import import INVENTORY, PAGE, PCB, compare, convert, electrical_rows
from probe_tinyfpga_split_junctions import save_gzip
from probe_whole_board_copy import canonical
from review_rescued_tinyfpga import CASE, SCHEMATIC, reference
from tinyfpga_electrical import HASHES, REV
from tinyfpga_split_junctions import split_wires


RESULT = CASE / "paired-native"
PCB_NAME = "TinyFPGA-BX.kicad_pcb"
ARCHIVE = "TinyFPGA-BX-LCEDA.zip"
NOTICE = """TinyFPGA-BX by its upstream authors, board revision 27c97a36958cb65ee7529a5410650d07b9a1a3d2
https://github.com/tinyfpga/TinyFPGA-BX/tree/27c97a36958cb65ee7529a5410650d07b9a1a3d2/board
CERN Open Hardware Licence v1.2. See LICENSE.upstream.
Modified design documentation, ChatElectra, 2026-12-10. The recovered KiCad schematic has three wires
split at two existing ground junctions. Both this schematic and the original PCB were converted by
LCEDA Pro and attached to one Board. Their pin memberships, net names, and actual remaining design
rule violations are documented with the editable project at the following location:
https://github.com/MRNOBODY-ZST/ChatElectra/tree/main/evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native
"""


def code(work, session, q, body):
    return invoke(work, session, "const q=" + json.dumps(q) + ";" + body)


def binding(tree):
    sch, = tree["schematics"]
    page, = sch["pages"]
    pcb, = tree["pcbs"]
    if sch["project"] != tree["project"] or pcb["project"] != tree["project"] or page["parent"] != sch["uuid"]:
        raise ValueError("Wrong schematic, page or PCB owner")
    return {"project": tree["project"], "schematic": sch["uuid"], "page": page["uuid"], "pcb": pcb["uuid"]}


def snapshot(work, session, q, save=False):
    out = {}
    for name, script, api in (("sch", PAGE, "sch"), ("pcb", PCB, "pcb")):
        # The two document captures already validate type, active tab, parent project, and target UUID.
        # Keep their guards and assert the page binding again after DRC and the optional save.
        target = q["page" if name == "sch" else "pcb"]
        raw = code(work, session, q, "const read=async()=>{" + script + "};const data=await read();" +
                   f"const active=await eda.dmt_SelectControl.getCurrentDocumentInfo();"
                   f"if(active.uuid!=={json.dumps(target)}||active.parentProjectUuid!==q.project)throw Error('wrong DRC target');"
                   f"const drc=await eda.{api}_Drc.check(true,false,true);"
                   + ("const netlist=await eda.pcb_Net.getNetlist('JLCEDA');" if name == "pcb" else "")
                   + (f"const saved=await eda.{api}_Document.save();if(saved!==true)throw Error('save failed');" if save else "")
                   + "const end=await eda.dmt_SelectControl.getCurrentDocumentInfo();"
                   "if(end.uuid!==active.uuid||end.tabId!==active.tabId||end.parentProjectUuid!==q.project)"
                   "throw Error('document changed during capture');"
                   + ("return {data,drc,netlist};" if name == "pcb" else "return {data,drc};"))
        out[name] = raw
    if any(json.loads(doc)["projectId"] != q["project"] for doc in (out["sch"]["data"]["netlist"], out["pcb"]["netlist"])):
        raise ValueError("Electrical export belongs to another project")
    return out


def analyze(raw):
    upstream, expected = reference()
    rows = electrical_rows(raw["sch"]["data"]["netlist"])
    native = {ref: [uid, prop] for ref, uid, prop in rows["nativeIds"]}
    parts = raw["pcb"]["data"]
    footprints = {part["ref"]: part for part in parts}
    if len(footprints) != len(parts) or len(native) != len(rows["nativeIds"]):
        raise ValueError("Repeated component designator")
    uids = [{"ref": r, "schKey": uid, "schUniqueId": prop, "pcbUniqueId": footprints.get(r, {}).get("uid")}
            for r, (uid, prop) in sorted(native.items())]
    pads = Counter((part["ref"], pin, net) for part in parts for pin, net in part["pins"])
    frozen = Counter((r["ref"], r["pin"], p["net"]) for r in upstream["endpointRows"] for p in r["pcbPads"])
    board = {}
    for ref, pin, net in pads:
        if (ref, pin) in board:
            raise ValueError("Conflicting nets on physical pads sharing a logical pin")
        board[ref, pin] = net
    pcb_export = electrical_rows(raw["pcb"]["netlist"])
    pcb_keys = {r: (key, prop) for r, key, prop in pcb_export["nativeIds"]}
    if (set(pcb_keys) != set(footprints) or any(pcb_keys[r] != (c["uid"], c["uid"]) for r, c in footprints.items())
            or sorted([r,p,n] for (r,p),n in board.items()) != pcb_export["pins"]):
        raise ValueError("PCB JLCEDA export and native PCB components/pads disagree")
    schematic = {(r, p): n for r, p, n in rows["pins"]}
    if len(schematic) != len(rows["pins"]) or schematic.keys() != board.keys():
        raise ValueError("Duplicate or mismatched logical pin set")
    source_groups, sch_groups = defaultdict(set), defaultdict(set)
    for pair, name in board.items():
        source_groups[name].add(pair)
        if schematic[pair]:
            sch_groups[schematic[pair]].add(pair)
    identical = {frozenset(members): name for name, members in sch_groups.items()}
    groups = [{"pcbNet": name, "schNetWithSameMembers": identical.get(frozenset(members)),
               "members": [list(m) for m in sorted(members)]} for name, members in sorted(source_groups.items())]
    pcb_drc = {g["name"]: {h["name"]: len(h["list"]) for h in g["list"]} for g in raw["pcb"]["drc"]}
    sch_drc = Counter(v["rule"] for v in raw["sch"]["drc"])
    footprint_props = [c["props"].get("Footprint") for c in json.loads(raw["sch"]["data"]["netlist"])["components"].values()]
    return {"schematicVsUpstream": compare(rows, expected), "pcbPhysicalPads": pads.total(),
            "pcbPhysicalPadNetMultisetEqualsUpstream": pads == frozen, "pcbLogicalNetsEqualUpstream": board == expected,
            "uids": uids, "pcbOnly": [footprints[r] for r in sorted(footprints.keys() - native.keys())], "groups": groups,
            "sameNameAndMembers": sum(g["pcbNet"] == g["schNetWithSameMembers"] for g in groups),
            "renamedWithSameMembers": sum(g["schNetWithSameMembers"] not in (None, g["pcbNet"]) for g in groups),
            "blankSchematicEndpoints": [[r, p, board[r,p]] for (r,p), name in sorted(schematic.items()) if not name],
            "schematicFootprintPropertiesPopulated": sum(bool(v) for v in footprint_props),
            "pcbDrc": pcb_drc, "schematicDrcRecords": dict(sorted(sch_drc.items()))}


def pack(project, destination):
    # The design documents are copied byte for byte. Replace the local account fields in the
    # outer index with a non-account fixture identity before redistributing the project.
    meta = json.loads(project.read_bytes())
    old_owner = meta["owner_uuid"]
    fixture_owner = "edbea3a0f27546e28033a7fc1ab2147f"
    for key in ("owner_uuid", "creator_uuid", "modifier_uuid"):
        meta[key] = fixture_owner
    meta["profile"]["owner"] = {"uuid": fixture_owner}
    files = {project.name: json.dumps(meta, ensure_ascii=False, indent=2).encode(),
             "LICENSE.upstream": (CASE / "LICENSE.upstream").read_bytes(), "NOTICE.txt": NOTICE.encode()}
    for ext in (".esch2", ".ecfg", ".epcb2"):
        part, = project.parent.rglob("*" + ext)
        files[part.relative_to(project.parent).as_posix()] = part.read_bytes()
    with ZipFile(destination, "x") as archive:
        for name, data in sorted(files.items()):
            if old_owner.encode() in data or str(project.parent).encode() in data:
                raise ValueError("Local project metadata found in portable document")
            info = ZipInfo("TinyFPGA-BX/" + name)
            info.create_system = 0
            archive.writestr(info, data, compress_type=ZIP_DEFLATED)
    return {name: digest(data) for name, data in sorted(files.items())}


def prepare_pair(work, sheet, pcb):
    seed = json.loads(subprocess.check_output(["node", str(ROOT.parent / "extension/scripts/routing-benchmark.mjs"),
                                               "--export", str(work / "seed")]))
    with hidden(Path(seed["projectPath"])) as converter:
        attempt, projects = convert(work, converter, SCHEMATIC, sheet, work / "converted", "", "KiCad")
    project, = projects
    report = {"host": subprocess.check_output(["lceda-pro", "--help"]).decode().strip().splitlines()[0],
              "revision": REV, "schematicSha256": digest(sheet), "pcbSha256": digest(pcb)}
    with hidden(project) as s:
        before = report["initial"] = invoke(work, s, INVENTORY)
        if before["project"] != attempt["sdk"]["returned"]["uuid"] or before["pcbs"]:
            raise ValueError("Expected a new schematic-only project")
        q = {"project": before["project"], "payload": b64encode(pcb).decode(), "name": PCB_NAME}
        returned = code(work, s, q, """
          if ((await eda.dmt_Project.getCurrentProjectInfo())?.uuid!==q.project) throw Error('wrong import target');
          const bytes=Uint8Array.from(atob(q.payload),c=>c.charCodeAt(0));
          const r=await eda.sys_FileManager.importProjectByProjectFile(new File([bytes],q.name),'KiCad',
            {importOption:'ImportDocument',associate3DModel:false},{operation:'Existing Project',existingProjectUuid:q.project});
          return r?{uuid:r.uuid,name:r.friendlyName}:null;
        """)
        if not returned or returned["uuid"] != before["project"]:
            raise ValueError("Existing-project import failed")
        report["existingProjectImport"] = returned
    with hidden(project) as s:
        detached = report["beforeAttach"] = invoke(work, s, INVENTORY)
        q = binding(detached)
        if q["project"] != before["project"] or detached["boards"] != before["boards"] or detached["schematics"] != before["schematics"]:
            raise ValueError("Existing sheet or Board changed during PCB import")
        attachment = code(work, s, q, """
           const sch=await eda.dmt_Schematic.getSchematicInfo(q.schematic), pcb=await eda.dmt_Pcb.getPcbInfo(q.pcb);
           if (sch?.parentProjectUuid!==q.project || pcb?.parentProjectUuid!==q.project) throw Error('wrong board members');
           return (await eda.dmt_Board.createBoard(q.schematic,q.pcb))??null;
        """)
        tree = report["attached"] = invoke(work, s, INVENTORY)
        if not attachment or tree["boards"] != [{"name": attachment, "schematic": q["schematic"], "pcb": q["pcb"]}]:
            raise ValueError("Board membership not confirmed")
        first = analyze(snapshot(work, s, q, save=True))
        report["savedSession"] = s
    return project, q, tree, first, report


def capture(work, output):
    sheet, _ = split_wires((CASE / SCHEMATIC).read_bytes())
    with ZipFile(CASE / "project-input.zip") as src:
        pcb = src.read(PCB_NAME)
    if digest(pcb) != HASHES[PCB_NAME]:
        raise ValueError("Original KiCad PCB checksum mismatch")
    project, q, tree, first, report = prepare_pair(work, sheet, pcb)
    with hidden(project) as cold:
        if cold == report["savedSession"] or invoke(work, cold, INVENTORY) != tree:
            raise ValueError("Hierarchy changed after close/reopen")
        cold_read = snapshot(work, cold, q)
        if analyze(cold_read) != first:
            raise ValueError("Saved design differs from the original read")
        report["coldSession"] = cold
    report["portableFiles"] = pack(project, output / ARCHIVE)
    # This ZIP has just been built from enumerated local files; open it from a different path.
    with ZipFile(output / ARCHIVE) as archive:
        archive.extractall(work / "reopened")
    portable, = (work / "reopened").rglob("*.eprj3")
    with hidden(portable) as restored:
        portable_tree = report["portable"] = invoke(work, restored, INVENTORY)
        nq = binding(portable_tree)
        if (nq["project"] == q["project"] or any(nq[k] != q[k] for k in ("schematic", "page", "pcb"))
                or portable_tree["boards"] != tree["boards"]):
            raise ValueError("Portable project lost its document associations")
        observed = snapshot(work, restored, nq)
        if (analyze(observed) != first or observed["pcb"]["data"] != cold_read["pcb"]["data"] or
                observed["pcb"]["drc"] != cold_read["pcb"]["drc"] or
                observed["sch"]["drc"] != cold_read["sch"]["drc"]):
            raise ValueError("Portable project electrical or DRC results differ")
        report["portableSession"] = restored
    for label, data in (("cold", cold_read), ("portable", observed)):
        save_gzip(output / f"{label}-readback.json.gz", canonical(data).encode())
    report["analysis"] = first
    report["zipSha256"] = digest((output / ARCHIVE).read_bytes())
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path, help="New directory for the editable ZIP and host receipts")
    action.add_argument("--review", type=Path, help="Recompute endpoint, identity and DRC results from a readback.json.gz")
    args = parser.parse_args()
    if args.review:
        print(json.dumps(analyze(json.loads(gzip.decompress(args.review.read_bytes()))), ensure_ascii=True, indent=2))
    else:
        args.out.mkdir()
        with tempfile.TemporaryDirectory(prefix="ce-tinyfpga-native-pair-") as temporary:
            result = capture(Path(temporary), args.out)
        (args.out / "report.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
