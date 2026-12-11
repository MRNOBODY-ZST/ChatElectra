"""Read ten source singleton pins and mark only J3.4 in an independently imported LCEDA control."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import subprocess
import tempfile
from xml.etree import ElementTree
from zipfile import ZipFile

from holdout import ROOT, digest
from import_live import hidden, invoke
from probe_tinyfpga_project_import import FOCUS_PAGE, INVENTORY, convert, electrical_rows
from probe_tinyfpga_split_junctions import save_gzip
from probe_whole_board_copy import canonical
from review_rescued_tinyfpga import CASE, SCHEMATIC, reference
from tinyfpga_legacy_schematic import symbol_library
from tinyfpga_split_junctions import split_wires


RESULT = CASE / "split-junctions" / "no-connect"
SYMBOLS = {"J3": "USB_OTG", "U1": "iCE40-LP8K-CM81", "U4": "MIC5365-1.2YC5-TR"}
READ = """
const rows=[];
for (const c of await eda.sch_PrimitiveComponent.getAll()) {
  const ref=c.getState_Designator();
  if (!Object.hasOwn(q.wanted,ref)) continue;
  const primitiveId=c.getState_PrimitiveId();
  const detail=await eda.sch_SourcePrimitiveComponent.get({...q.source,primitiveId});
  if (!detail.ok || detail.value.designator!==ref || detail.value.primitiveId!==primitiveId)
    throw Error('source component identity mismatch');
  for (const p of await c.getAllPins()) {
    const pin=p.getState_PinNumber();
    if (!q.wanted[ref].includes(pin)) continue;
    const matches=detail.value.pins.filter(v=>v.pinNumber===pin);
    if (matches.length!==1 || matches[0].pinName!==p.getState_PinName() ||
        matches[0].pinId!==p.getState_PrimitiveId()) throw Error('source/canvas pin mismatch');
    const nc=p.getState_NoConnected();
    rows.push({ref,pin,name:p.getState_PinName(),pinType:p.getState_pinType(),
      noConnected:nc===undefined?null:nc,primitiveId,pinId:matches[0].pinId,subPart:detail.value.subPartName});
  }
}
const netlist=await eda.sch_Netlist.getNetlist('JLCEDA');
const violations=await eda.sch_Drc.check(true,false,true);
const drawing=await eda.sys_FileManager.getDocumentSource();
await guard();
return {rows,netlist,violations,drawing};
"""
MARK = """
const detail=await eda.sch_SourcePrimitiveComponent.get({...q.source,primitiveId:q.componentId});
const pins=detail.value?.pins?.filter(p=>p.pinNumber==='4' && p.pinName==='ID');
if (!detail.ok || detail.value.designator!=='J3' || pins?.length!==1 || pins[0].pinId!==q.pinId)
  throw Error('wrong control pin');
await guard();
const changed=await eda.sch_SourcePin.setNoConnect({...q.source,primitiveId:q.componentId,pinId:q.pinId,noConnect:true});
if (!changed.ok || changed.value.pinId!==q.pinId || changed.value.noConnect!==true) throw Error('write failed');
const stable=await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:20000});
if (!stable.ok) throw Error('canvas did not settle');
await guard();
const saved=await eda.sch_Document.save();
const persisted=await eda.sch_SourceDocument.waitForPersistReady({...q.source,docIds:[q.page],timeoutMs:20000});
await guard();
if (saved!==true || !persisted.ok) throw Error('control save not confirmed');
return {changed,stable,saved,persisted};
"""


def source_rows():
    frozen, _ = reference()
    groups = {tuple(g["pins"][0]): g for g in frozen["schematicConnectivity"]["groups"]
              if len(g["pins"]) == 1 and not g["labels"] and not g["wires"]}
    xml = ElementTree.fromstring(gzip.decompress((CASE / "split-junctions/kicad-netlist.xml.gz").read_bytes()))
    with ZipFile(CASE / "project-input.zip") as archive:
        symbols = symbol_library(archive.read("TinyFPGA-BX-rescue.lib").decode())
    names = {"P": "passive", "B": "bidirectional"}
    rows = []
    for net in xml.findall("./nets/net"):
        for node in net.findall("node"):
            pair = node.get("ref"), node.get("pin")
            if pair not in groups:
                continue
            group = groups[pair]
            symbol = SYMBOLS[pair[0]]
            pin, = [p for p in symbols[symbol]["pins"] if p[0] == pair[1]]
            if (group["wires"] or group["labels"] or group["noConnect"] or len(net.findall("node")) != 1 or
                    names[pin[6]] != node.attrib["pintype"] or node.attrib["pinfunction"] != f"{pin[1]}_{pair[1]}"):
                raise ValueError("Source singleton evidence disagrees for " + ".".join(pair))
            rows.append({"ref": pair[0], "pin": pair[1], "name": pin[1], "symbol": symbol, "unit": pin[4],
                         "sourceMil": group["pinLocations"][0]["xy"], "sourceMarkers": group["noConnect"],
                         "sourceWires": group["wires"], "legacyNet": group["exportNet"], "libraryTypeCode": pin[6],
                         "kicad10Net": net.attrib["name"], "kicad10PinType": node.attrib["pintype"]})
    if len(groups) != 10 or len(rows) != len(groups):
        raise ValueError("Expected all ten source singletons")
    return sorted(rows, key=lambda row: (row["ref"], row["pin"]))


def summarize(raw):
    pins = electrical_rows(raw["netlist"])["pins"]
    mapping = {(r, p): n for r, p, n in pins}
    rows = sorted(raw["rows"], key=lambda row: (row["ref"], row["pin"]))
    drc = raw["violations"]
    other = sorted(canonical(v) for v in drc if v["rule"] != "CHECKFLOATPIN")
    floating = sorted([p["sheet"], p["designator"], p["name"], p["primitiveId"], v["type"]]
                      for v in drc if v["rule"] == "CHECKFLOATPIN" for p in v["primitives"])
    return {"pins": [dict(row, net=mapping[row["ref"], row["pin"]]) for row in rows],
            "totalEndpoints": len(pins), "pinNetSha256": digest(canonical(pins).encode()),
            "drcRuleRecords": dict(sorted(Counter(v["rule"] for v in drc).items())),
            "otherDrcSha256": digest(canonical(other).encode()), "floatingPinEntries": floating}


def capture(work, output):
    rows = source_rows()
    wanted = {ref: [r["pin"] for r in rows if r["ref"] == ref] for ref in SYMBOLS}
    sheet, _ = split_wires((CASE / SCHEMATIC).read_bytes())
    seed = json.loads(subprocess.check_output(["node", str(ROOT.parent / "extension/scripts/routing-benchmark.mjs"),
                                               "--export", str(work / "seed")]))
    report = {"host": subprocess.check_output(["lceda-pro", "--help"]).decode().strip().splitlines()[0],
              "splitSha256": digest(sheet), "source": rows}
    for role in ("baseline", "control"):
        with hidden(Path(seed["projectPath"])) as converter:
            attempt, projects = convert(work, converter, SCHEMATIC, sheet, work / role, "", "KiCad")
        project, = projects
        with hidden(project) as session:
            tree = invoke(work, session, INVENTORY)
            sch, = tree["schematics"]
            page, = sch["pages"]
            if (tree["project"] != attempt["sdk"]["returned"]["uuid"] or tree["project"] != sch["project"]
                    or page["parent"] != sch["uuid"] or tree["pcbs"]):
                raise ValueError("Unexpected project hierarchy")
            if role == "control" and tree["project"] == report["baseline"]["binding"]["project"]:
                raise ValueError("Control must be an independently imported project")
            q = {"project": tree["project"], "schematic": sch["uuid"], "page": page["uuid"], "wanted": wanted,
                 "source": {"projectId": tree["project"], "schematicName": sch["name"], "pageName": page["name"]}}

            def call(active, code):
                return invoke(work, active, "const q=" + json.dumps(q) + ";" + FOCUS_PAGE + code)

            def record(active, phase):
                raw = call(active, READ)
                if json.loads(raw["netlist"])["projectId"] != q["project"]:
                    raise ValueError("Netlist refers to a different project")
                summary = summarize(raw)
                if [(r["ref"], r["pin"]) for r in summary["pins"]] != [(r["ref"], r["pin"]) for r in rows]:
                    raise ValueError("Did not locate all ten pins exactly once")
                save_gzip(output / f"{role}-{phase}.json.gz", canonical(raw).encode())
                return summary

            entry = report[role] = {"binding": {k: q[k] for k in ("project", "schematic", "page", "source")},
                                    "session": session, "before": record(session, "before")}
            if role == "control":
                target, = [p for p in entry["before"]["pins"] if (p["ref"], p["pin"]) == ("J3", "4")]
                if target["noConnected"] is not False or target["net"] != "":
                    raise ValueError("Unexpected baseline at J3.4")
                q.update(componentId=target["primitiveId"], pinId=target["pinId"])
                entry["write"] = call(session, MARK)
                entry["after"] = record(session, "after")
        if role == "control":
            with hidden(project) as cold:
                if cold == session or invoke(work, cold, INVENTORY) != tree:
                    raise ValueError("Cold session binding mismatch")
                entry["coldSession"] = cold
                entry["cold"] = record(cold, "cold")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="New directory for two independent temporary imports")
    dest = parser.parse_args().out
    dest.mkdir()
    with tempfile.TemporaryDirectory(prefix="ce-tinyfpga-no-connect-") as scratch:
        result = capture(Path(scratch), dest)
    (dest / "report.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
