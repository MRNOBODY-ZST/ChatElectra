"""Compare a complete LCEDA Board copy to its source in a disposable Key-Gle masked project."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import tempfile

from holdout import ROOT, digest
from import_live import hidden, invoke
from probe_keygle import convert, snapshot
from probe_poured import copy_native_project, directory_digest


CASE = ROOT / "native-holdout"

# A newly opened hidden workspace may return before its document tree is
# populated. Bind the read to this project after the PCB becomes discoverable.
READY = """
    let pcbs=[];
    for(let i=0;i<40 && !pcbs.length;i++){
      pcbs=(await eda.dmt_Pcb.getAllPcbsInfo()) || [];
      if(!pcbs.length)await new Promise(r=>setTimeout(r,250));
    }
    const target=pcbs.find(p=>p.uuid===q.pcb);
    if(!target || target.parentProjectUuid!==q.project)throw Error('wrong reopened PCB/project: '+JSON.stringify(pcbs.map(p=>[p.uuid,p.parentProjectUuid])));
    if(!await eda.dmt_Project.waitForReady(q.project,15000))throw Error('project not ready after PCB readback');
"""


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def signature(value):
    return digest(canonical(value).encode("utf8"))


def owner(links):
    project, pcb, name = links["project"], links["pcb"], links["parentBoardName"]
    boards = [b for b in links["boards"] if b["pcb"] == pcb]
    if not name or len(boards) != 1 or (boards[0]["name"], boards[0]["project"]) != (name, project):
        raise ValueError("PCB is not uniquely associated with a project Board")
    sch = [s for s in links["schematics"] if s["uuid"] == boards[0]["schematic"]]
    if len(sch) != 1 or (sch[0]["parentBoardName"], sch[0]["project"]) != (name, project):
        raise ValueError("Board schematic parent does not match")
    pages = [p["uuid"] for p in sch[0]["pages"]]
    if not pages or len(set(pages)) != len(pages) or any(p["parentSchematicUuid"] != sch[0]["uuid"] for p in sch[0]["pages"]):
        raise ValueError("Missing, ambiguous or misparented schematic page")
    return {"project": project, "boardName": name, "pcb": pcb, "schematic": sch[0]["uuid"], "pages": sorted(pages)}


def draw_signature(raw, allow_empty=False):
    headers, records, types = [], [], Counter()
    for line in raw.splitlines():
        if not line.strip():
            continue
        left, right = line.split("||", 1)
        header, data = json.loads(left), json.loads(right.removesuffix("|"))
        if header["type"] == "DOCHEAD":
            headers.append(data)
        elif header["type"] != "META":
            # Keep duplicate records, primitive IDs, coordinates, layer styles,
            # values and wire data. Only the editor's transaction ticket varies.
            header.pop("ticket", None)
            types[header["type"]] += 1
            records.append(canonical([header, data]))
    if (not records and not allow_empty) or len(headers) != 1:
        raise ValueError("Missing schematic header or drawing records")
    return {"docType": headers[0].get("docType"), "documentUuid": headers[0].get("uuid"),
            "drawingRecords": len(records), "drawingKinds": dict(types), "drawingSha256": signature(sorted(records))}


def electrical(raw, *, adapter_page=False):
    if adapter_page and not raw:
        return {"status": "no-netlist-returned"}
    data = json.loads(raw)
    evidence = {"returnedNetlistSha256": signature(data)} if adapter_page else {}
    return {**electrical_inventory(data, adapter_page), **evidence}


def electrical_inventory(data, allow_empty=False):
    if isinstance(data, list):
        if len(data) != 1:
            return {"status": "ambiguous-netlist-output", "documents": len(data)}
        data = data[0]
    if allow_empty and isinstance(data, dict) and data.get("components") == {}:
        return {"status": "observed-empty-components", "components": 0, "pins": 0}
    if not isinstance(data, dict) or not isinstance(data.get("components"), dict) or not data["components"]:
        return {"status": "unrecognized-netlist"}
    result = []
    for uid, component in data["components"].items():
        props, pin_map = component.get("props", {}), component.get("pinInfoMap")
        if not uid or not props.get("Designator") or not isinstance(pin_map, dict) or props.get("Unique ID") != uid:
            return {"status": "unrecognized-component", "componentCount": len(data["components"])}
        pins = []
        for number, pin in sorted(pin_map.items()):
            if str(pin.get("number")) != number or "net" not in pin:
                return {"status": "unrecognized-pin", "componentCount": len(data["components"])}
            pins.append([number, pin["net"]])
        result.append([uid, props["Designator"], props.get("Manufacturer Part"), props.get("FootprintName"), pins])
    return {"status": "observed", "components": len(result), "pins": sum(len(r[-1]) for r in result),
            "canonicalNetlistSha256": signature(data), "componentAndPinSha256": signature(sorted(result))}


def read_pages(work, project, binding, *, adapter_pages=False):
    pages = []
    with hidden(project) as session:
        for uuid in binding["pages"]:
            args = canonical({"uuid": uuid, "project": binding["project"], "schematic": binding["schematic"], "pcb":binding["pcb"]})
            reply = invoke(work, session, "const q=" + args + "; " + READY + """
                const page=await eda.dmt_Schematic.getSchematicPageInfo(q.uuid);
                if(page?.parentSchematicUuid!==q.schematic || page.uuid!==q.uuid)throw Error('unexpected page parent');
                const tab=await eda.dmt_EditorControl.openDocument(q.uuid);
                if(!tab || !await eda.dmt_EditorControl.waitForDocumentReady(tab,15000))throw Error('cannot open page');
                const guard=async()=>{
                  const doc=await eda.dmt_SelectControl.getCurrentDocumentInfo();
                  if(doc?.tabId!==tab || doc.uuid!==q.uuid || doc.documentType!==1 || doc.parentProjectUuid!==q.project)
                    throw Error('active schematic page identity changed');
                };
                await guard();
                const drawing=await eda.sys_FileManager.getDocumentSource();
                const netlist=await eda.sch_Netlist.getNetlist('JLCEDA');
                await guard();
                return {name:page.name,drawing,netlist};""")
            pages.append({"uuid": uuid, "name": reply["name"],
                          **draw_signature(reply["drawing"], allow_empty=adapter_pages),
                          "electrical": electrical(reply.get("netlist"), adapter_page=adapter_pages)})
    return pages


def read_board(work, project, pcb):
    host = snapshot(work, project, ["KEY1"], pcb)
    binding = owner(host["projectLinks"])
    if binding["pcb"] != pcb:
        raise ValueError("Captured another PCB")
    return {"binding": binding, "projectLinks": host["projectLinks"], "bridge": host["bridge"],
            "pcbRecordSha256": host["normalizedRecordSha256"], "pcbRecordCount": host["normalizedRecordCount"],
            "ruleSha256": host["ruleHash"], "physicalPadsSha256": signature(sorted(canonical(p) for p in host["pins"])),
            "ratlines": host["rats"], "drc": host["drc"], "pages": read_pages(work, project, binding)}


def clone_board(work, project, binding):
    with hidden(project) as session:
        return invoke(work, session, "const q=" + canonical(binding) + "; " + READY + """
            const before=await eda.dmt_Board.getAllBoardsInfo();
            if(before.length!==1 || before[0].name!==q.boardName || before[0].parentProjectUuid!==q.project
              || before[0].pcb?.uuid!==q.pcb || before[0].schematic?.uuid!==q.schematic)throw Error('wrong disposable Board');
            const name=await eda.dmt_Board.copyBoard(q.boardName);
            if(!name || name===q.boardName)return {status:'copy-refused',returnedName:name??null};
            if(!await eda.dmt_Project.waitForReady(q.project))throw Error('copied Board is not ready');
            const after=await eda.dmt_Board.getAllBoardsInfo();
            const orig=after.find(b=>b.name===q.boardName),copy=after.find(b=>b.name===name);
            if(after.length!==2 || after.some(b=>b.parentProjectUuid!==q.project)
                || orig?.pcb?.uuid!==q.pcb || orig?.schematic?.uuid!==q.schematic
                || !copy?.pcb?.uuid || copy.pcb.uuid===q.pcb || !copy?.schematic?.uuid || copy.schematic.uuid===q.schematic)
              return {status:'unexpected-tree-after-copy',returnedName:name,
                      boards:after.map(b=>({name:b.name,project:b.parentProjectUuid,pcb:b.pcb?.uuid,schematic:b.schematic?.uuid}))};
            return {status:'independent-pair-created',name,pcb:copy.pcb.uuid,schematic:copy.schematic.uuid};""")


def compare(before, source, copied):
    stable = ("binding", "pcbRecordSha256", "ruleSha256", "physicalPadsSha256", "ratlines", "drc", "pages")
    def page_signatures(state):
        return sorted(canonical([p["name"], p["drawingSha256"], p["electrical"].get("componentAndPinSha256")])
                      for p in state["pages"])
    return {
        "sourceUnchanged": all(before[k] == source[k] for k in stable),
        "separateBoardPcbSchematicAndPages": (source["binding"]["project"] == copied["binding"]["project"] and
            all(source["binding"][k] != copied["binding"][k] for k in ("boardName", "pcb", "schematic")) and
            not (set(source["binding"]["pages"]) & set(copied["binding"]["pages"]))),
        "samePcbRecords": copied["pcbRecordSha256"] == source["pcbRecordSha256"],
        "sameRules": copied["ruleSha256"] == source["ruleSha256"],
        "samePhysicalPads": copied["physicalPadsSha256"] == source["physicalPadsSha256"],
        "sameRatlineGeometryAndIdentity": sorted(map(canonical, copied["ratlines"])) == sorted(map(canonical, source["ratlines"])),
        "sameDrcMultiset": Counter(map(canonical, copied["drc"])) == Counter(map(canonical, source["drc"])),
        "sameSchematicsAndPins": (all(p["electrical"]["status"] == "observed" for state in (source, copied) for p in state["pages"])
                                  and page_signatures(copied) == page_signatures(source)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--masked", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if args.report.exists():
        raise FileExistsError(args.report)
    proof = json.loads((CASE / "mask-preflight.json").read_bytes())
    source = json.loads((CASE / "preflight.json").read_bytes())["project"]
    payload = args.masked.read_bytes()
    if digest(payload) != proof["maskedSha256"]:
        raise ValueError("Wrong native input; this experiment requires the frozen masked Key-Gle")
    receipt = {"experiment": "native-whole-board-copy", "sourceSha256": digest(payload),
               "runnerRevision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
               "phase": "convert-pinned-comparison-input"}
    try:
        with tempfile.TemporaryDirectory(prefix="ce-keygle-") as temp:
            work = Path(temp)
            project = convert(work, payload)
            clone, initial = copy_native_project(work / "converted", project, work / "isolated")
            receipt["convertedSha256"] = initial
            try:
                receipt["phase"] = "capture-source"
                before = receipt["before"] = read_board(work, clone, source["pcbUuid"])
                binding = before["binding"]
                if binding["schematic"] != source["schematicUuid"] or binding["pages"] != [source["sheetUuid"]]:
                    raise ValueError("Converted source does not match the frozen native schematic/page")
                receipt["phase"] = "copy-whole-board"
                action = receipt["copyAction"] = clone_board(work, clone, binding)
                receipt["phase"] = "reopen-source"
                after = receipt["reopenedSource"] = read_board(work, clone, source["pcbUuid"])
                if action["status"] != "independent-pair-created":
                    raise ValueError(action["status"])
                receipt["phase"] = "reopen-copy"
                copied = receipt["reopenedCopy"] = read_board(work, clone, action["pcb"])
                if (copied["binding"]["boardName"], copied["binding"]["schematic"]) != (action["name"], action["schematic"]):
                    raise ValueError("Reopened pair does not identify the new Board")
                gates = receipt["checks"] = compare(before, after, copied)
                receipt["status"] = "verified-whole-board-copy" if all(gates.values()) else "observed-differences"
                receipt["phase"] = "completed"
            finally:
                receipt["convertedAfterSha256"] = directory_digest(work / "converted")[0]
                if initial != receipt["convertedAfterSha256"]:
                    raise ValueError("Independent conversion baseline changed")
    except (OSError, ValueError, KeyError, RuntimeError, TypeError, subprocess.SubprocessError) as error:
        receipt.update(status="incomplete", reason=str(error))
    receipt["archiveAfterSha256"] = digest(args.masked.read_bytes())
    if receipt["archiveAfterSha256"] != receipt["sourceSha256"]:
        receipt.update(status="incomplete", reason="Source archive changed")
    with args.report.open("x", encoding="utf8", newline="\n") as output:
        json.dump(receipt, output, ensure_ascii=False, indent=2)
        output.write("\n")
    print(json.dumps({k: receipt[k] for k in ("status", "phase", "checks", "reason") if k in receipt}))
    return int(receipt["status"] == "incomplete")


if __name__ == "__main__":
    raise SystemExit(main())
