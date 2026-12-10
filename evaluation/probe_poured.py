"""Inspect LCEDA's linked copper fill on the frozen Qwiic mask and a rebuilt scratch copy."""
import argparse
import collections
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from xml.etree import ElementTree

from holdout import MANIFEST, ROOT, digest, get_board, inspect_eagle
from import_live import cli, hidden, import_project


FOCUS = """
async function focusProbeBoard(boardId) {
    let tab;
    for (let attempt = 0; attempt < 35 && !tab; attempt++) {
        tab = await eda.dmt_EditorControl.openDocument(boardId);
        if (!tab) await new Promise(resolve => setTimeout(resolve, 250));
    }
    if (!tab || !await eda.dmt_EditorControl.waitForDocumentReady(tab, 18000)) throw Error('PCB not ready');
    const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
    if (doc?.uuid !== boardId) throw Error('wrong active PCB');
    return doc;
}
"""


READ = """
const pours = await eda.pcb_PrimitivePour.getAll();
const all = await eda.pcb_PrimitivePoured.getAll();
const rules = await eda.pcb_Drc.getCurrentRuleConfiguration();
const references = rules?.config?.Spacing?.['Safe Spacing'] || {};
const spacing = Object.entries(references).map(([name, rule]) => {
    const row = rule.row?.indexOf('Copper/Plane Zone'), column = rule.column?.indexOf('Track');
    return {name, unit: rule.unit, valuesByTable: Object.fromEntries(Object.entries(rule.tables || {}).map(([table, data]) =>
        [table, row >= 0 && column >= 0 ? data.content?.[row]?.[column] ?? null : null]))};
});
const rows = [];
for (const p of pours) {
    const id = p.getState_PrimitiveId();
    const cell = await p.getCopperRegion();
    const region = cell ? {
        id: cell.getState_PrimitiveId(), parent: cell.getState_PourPrimitiveId(), layer: cell.getState_Layer(),
        fills: cell.getState_PourFills().map(f => ({
            id: f.id, width: f.lineWidth, fill: f.fill, paths: f.path.getSourceStrictComplex()
        }))
    } : null;
    rows.push({id, layer: p.getState_Layer(), net: p.getState_Net(), method: p.getState_PourFillMethod(),
        preserveSilos: p.getState_PreserveSilos(), priority: p.getState_PourPriority(), region});
}
return {spacing, all: all.map(p => ({id: p.getState_PrimitiveId(), parent: p.getState_PourPrimitiveId(),
    layer: p.getState_Layer(), fillCount: p.getState_PourFills().length})), pours: rows};
"""


def summarize(observation):
    for pour in observation["pours"]:
        region = pour["region"]
        if region is None:
            continue
        for fill in region["fills"]:
            paths = fill.pop("paths")
            packed = json.dumps(paths, separators=(",", ":")).encode()
            fill.update(pathCount=len(paths), pathSha256=hashlib.sha256(packed).hexdigest(),
                        commandCounts=dict(collections.Counter(v for path in paths for v in path if isinstance(v, str))))
    return observation


def invoke(directory, session, source):
    script = directory / "read-pour.js"
    script.write_text(source, encoding="utf8")
    return cli("invoke", "--session", session, "--code-file", str(script), "--timeout", "24000")


def probe(directory, session, observed, try_copy):
    observed["phase"] = "locate-source"
    for _ in range(15):
        boards = invoke(directory, session, "return (await eda.dmt_Pcb.getAllPcbsInfo()) || [];")
        if boards:
            break
        time.sleep(0.3)
    if len(boards) != 1:
        raise RuntimeError("Expected one PCB in the imported scratch project")
    source = json.dumps(boards[0]["uuid"])
    ids = invoke(directory, session, FOCUS + "const doc = await focusProbeBoard(" + source + """);
    return {source: doc.uuid, project: doc.parentProjectUuid, hostVersion: eda.sys_Environment.getEditorCurrentVersion()};
    """)
    observed.update(ids)
    source_guard = "if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!==" + source + ") throw Error('wrong source');"
    observed["phase"] = "read-source"
    source_read = summarize(invoke(directory, session, source_guard + READ))
    observed["sourceRead"] = source_read
    if not try_copy:
        observed["phase"] = "source-read"
        return
    observed["phase"] = "copy-scratch"
    make_copy = FOCUS + """
    const copy = await eda.dmt_Pcb.copyPcb(source);
    if (!copy || copy === source || !await eda.dmt_Project.waitForReady(project)) throw Error('scratch copy failed');
    if ((await focusProbeBoard(copy)).parentProjectUuid !== project) throw Error('wrong scratch project');
    return copy;
    """
    copy = invoke(directory, session, "const {source,project}=" + json.dumps(ids) + ";" + make_copy)
    observed["copy"] = copy
    guard = "if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!==" + json.dumps(copy) + ") throw Error('wrong copy');"
    observed["phase"] = "read-copy"
    observed["copyBefore"] = summarize(invoke(directory, session, guard + READ))
    observed["phase"] = "rebuild-copy"
    try:
        rebuilt = invoke(directory, session, guard + """
        const rebuilt = await eda.pcb_PrimitivePour.rebuildAllCopperRegions();
        return rebuilt.map(p => ({id: p.getState_PrimitiveId(), parent: p.getState_PourPrimitiveId(),
            layer: p.getState_Layer(), fillCount: p.getState_PourFills().length}));
        """)
    except RuntimeError as err:
        if "REQUEST_TIMEOUT" in str(err):
            raise
        rebuilt = {"hostError": str(err)}
    observed["rebuildResult"] = rebuilt
    observed["phase"] = "read-rebuilt-copy"
    observed["copyAfter"] = summarize(invoke(directory, session, guard + READ))
    observed["phase"] = "save-copy"
    if not invoke(directory, session, guard + "return await eda.pcb_Document.save();"):
        raise RuntimeError("Could not save scratch copy")
    reopen = FOCUS + guard + """
    if (!await eda.dmt_EditorControl.closeDocument((await eda.dmt_SelectControl.getCurrentDocumentInfo()).tabId)) {
        throw Error('could not close scratch copy');
    }
    await focusProbeBoard(""" + json.dumps(copy) + ");"
    observed["phase"] = "read-reopened-copy"
    observed["copyReopened"] = summarize(invoke(directory, session, reopen + READ))
    observed["phase"] = "reread-source"
    after_source = summarize(invoke(directory, session, FOCUS + "await focusProbeBoard(" + source + ");" + source_guard + READ))
    observed["sourceObservationUnchanged"] = after_source == source_read
    observed["phase"] = "completed"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--try-native-copy", action="store_true",
                        help="Try the native copy API; only on an identified independent copy attempt a fill rebuild")
    args = parser.parse_args()
    if args.report.exists():
        raise FileExistsError(args.report)
    board = next(b for b in MANIFEST["boards"] if b["id"] == "qwiic-twist")
    raw = get_board(board, Path(os.environ["LOCALAPPDATA"]) / "ChatElectra" / "holdout-v1", False)
    payload = inspect_eagle(raw, board["targetNet"])[2].encode()
    preflight = json.loads((ROOT / "holdout-native-import.json").read_text(encoding="utf8"))
    assert next(b for b in preflight["boards"] if b["id"] == board["id"])["maskedSha256"] == digest(payload)
    with tempfile.TemporaryDirectory(prefix="ce-pour-probe-") as tmp:
        work = Path(tmp)
        seed = json.loads(subprocess.check_output(["node", str(ROOT.parent / "extension/scripts/routing-benchmark.mjs"),
                                                   "--export", str(work / "seed")], encoding="utf8"))
        with hidden(Path(seed["projectPath"])) as converter:
            project = import_project(work, converter, work / "mask", payload, ".brd")
            with hidden(project) as session:
                observed = {}
                try:
                    probe(work, session, observed, args.try_native_copy)
                except (ValueError, RuntimeError) as error:
                    observed["hostError"] = str(error)
    with args.report.open("x", encoding="utf8", newline="\n") as out:
        polygons = [{"net": signal.get("name"), **polygon.attrib, "vertices": len(polygon.findall("vertex"))}
                    for signal in ElementTree.fromstring(payload).findall("./drawing/board/signals/signal")
                    for polygon in signal.findall("polygon")]
        json.dump({"board": board["id"], "maskedSha256": digest(payload), "eaglePolygons": polygons, **observed},
                  out, indent=2)
        out.write("\n")
    print(json.dumps({"phase": observed["phase"], "report": str(args.report)}))
    raise SystemExit(int("hostError" in observed))
