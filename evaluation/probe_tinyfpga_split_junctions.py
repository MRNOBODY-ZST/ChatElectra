"""Import the split GND junctions, explicitly save their native page, and read it in a new session."""

import argparse
import gzip
import json
from pathlib import Path
import subprocess
import tempfile

from holdout import ROOT, digest
from import_live import hidden, invoke
from probe_tinyfpga_project_import import INVENTORY, PAGE, compare, convert, electrical_rows
from probe_whole_board_copy import draw_signature
from review_rescued_tinyfpga import CASE, SCHEMATIC, reference
from tinyfpga_split_junctions import split_wires


def content(reply, expected):
    rows = electrical_rows(reply["netlist"])
    return {"drawing": draw_signature(reply["drawing"]), "electrical": rows, "comparison": compare(rows, expected)}


def save_gzip(path, raw):
    with path.open("xb") as f:
        with gzip.GzipFile(filename="", fileobj=f, mode="wb", mtime=0) as out:
            out.write(raw)


def capture(work, output):
    _, expected = reference()
    sheet, changes = split_wires((CASE / SCHEMATIC).read_bytes())
    seed = json.loads(subprocess.check_output(["node", str(ROOT.parent / "extension/scripts/routing-benchmark.mjs"),
                                               "--export", str(work / "seed")]))
    with hidden(Path(seed["projectPath"])) as converter:
        attempt, projects = convert(work, converter, SCHEMATIC, sheet, work / "import", "", "KiCad")
    project, = projects
    with hidden(project) as session:
        tree = invoke(work, session, INVENTORY)
        sch, = tree["schematics"]
        page, = sch["pages"]
        if (tree["project"] != attempt["sdk"]["returned"]["uuid"] or sch["project"] != tree["project"]
                or page["parent"] != sch["uuid"] or tree["pcbs"]):
            raise ValueError("Unexpected imported schematic hierarchy")
        q = {"project": tree["project"], "schematic": sch["uuid"], "page": page["uuid"]}
        code = "const q=" + json.dumps(q) + ";const read=async()=>{" + PAGE + "};" + """
        const before=await read();
        const active=await eda.dmt_SelectControl.getCurrentDocumentInfo();
        if(active?.uuid!==q.page || active.parentProjectUuid!==q.project || active.documentType!==1)
          throw Error('unexpected active page before save');
        const saved=await eda.sch_Document.save();
        const after=await eda.dmt_SelectControl.getCurrentDocumentInfo();
        if(saved!==true || after?.uuid!==q.page || after.tabId!==active.tabId || after.parentProjectUuid!==q.project)
          throw Error('unconfirmed save for the active test page');
        return {before,saved,tabId:after.tabId};
        """
        saved = invoke(work, session, code)
    with hidden(project) as cold_session:
        if session == cold_session or invoke(work, cold_session, INVENTORY) != tree:
            raise ValueError("Cold read did not reopen the same project in a fresh session")
        cold = invoke(work, cold_session, "const q=" + json.dumps(q) + ";" + PAGE)
    before, after = content(saved["before"], expected), content(cold, expected)
    if before["electrical"]["pins"] != after["electrical"]["pins"] or before["drawing"]["drawingSha256"] != after["drawing"]["drawingSha256"]:
        raise ValueError("Native page changed across save and cold reopen")
    save_gzip(output / "native-netlist.json.gz", cold["netlist"].encode())
    save_gzip(output / "native-page.txt.gz", cold["drawing"].encode())
    return {"host": subprocess.check_output(["lceda-pro","--help"]).decode().strip().splitlines()[0],
            "sourceSha256": digest((CASE / SCHEMATIC).read_bytes()), "splitSha256": digest(sheet), "changes": changes,
            "import": attempt, "inventory": tree, "binding": q, "session": session, "coldSession": cold_session,
            "saved": saved["saved"], "savedTabId": saved["tabId"], "beforeSave": {
                "drawing": before["drawing"], "comparison": before["comparison"], "netlistSha256": before["electrical"]["rawSha256"]},
            "cold": after}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="New capture directory")
    dest = parser.parse_args().out
    dest.mkdir()
    with tempfile.TemporaryDirectory(prefix="ce-split-crossings-") as scratch:
        result = capture(Path(scratch), dest)
    (dest / "report.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
