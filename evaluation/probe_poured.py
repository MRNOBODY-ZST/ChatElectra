"""Inspect LCEDA's linked copper fill on the frozen Qwiic mask and a rebuilt scratch copy."""
import argparse
import collections
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import time
from xml.etree import ElementTree

from holdout import MANIFEST, ROOT, digest, get_board, inspect_eagle
from import_live import cli, hidden, import_project


def directory_digest(root):
    entries = []
    for item in sorted(root.rglob("*")):
        info = item.lstat()
        if item.is_symlink() or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("The disposable native project contains an external filesystem link")
        name = item.relative_to(root).as_posix()
        if item.is_dir():
            entries.append([name, "directory"])
        elif item.is_file():
            entries.append([name, digest(item.read_bytes())])
        else:
            raise ValueError("Unexpected special file in native project")
    if not entries:
        raise ValueError("Empty native project")
    return digest(json.dumps(entries, separators=(",", ":")).encode()), len(entries)


def copy_native_project(source_root, source_descriptor, destination):
    source_root = source_root.resolve(strict=True)
    descriptor = source_descriptor.resolve(strict=True).relative_to(source_root)
    if source_root.parent != destination.resolve().parent or destination.exists():
        raise ValueError("Expected a new sibling of the disposable import directory")
    fingerprint, count = directory_digest(source_root)
    shutil.copytree(source_root, destination)
    if directory_digest(destination) != (fingerprint, count) or source_descriptor.samefile(destination / descriptor):
        raise ValueError("Independent whole-project copy verification failed")
    return destination / descriptor, fingerprint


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
            id: f.id, width: f.lineWidth, fill: f.fill, paths: f.path?.getSourceStrictComplex?.() ?? null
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
            if not isinstance(paths, list):
                fill["pathError"] = "complex-polygon-source-unavailable"
                continue
            packed = json.dumps(paths, separators=(",", ":")).encode()
            fill.update(pathCount=len(paths), pathSha256=hashlib.sha256(packed).hexdigest(),
                        commandCounts=dict(collections.Counter(v for path in paths for v in path if isinstance(v, str))))
    return observation


def invoke(directory, session, source):
    script = directory / "read-pour.js"
    script.write_text(source, encoding="utf8")
    return cli("invoke", "--session", session, "--code-file", str(script), "--timeout", "24000")


ANCHORS = """
const lineNet = 'ENCODER_A';
const active = await eda.pcb_Document.getCalculatingRatlineStatus();
const lines = await eda.pcb_PrimitiveLine.getAll(lineNet, 1);
const rats = await eda.pcb_Document.getRatlines({net: lineNet, limit: 100});
const ground = await eda.pcb_Document.getRatlines({net: 'GND', limit: 100});
if (active !== 'active' || rats.hasMore || ground.hasMore || rats.items.length !== 1)
    throw Error('incomplete native connectivity observation');
const rat = rats.items[0];
const anchors = lines.filter(line => [rat.startId, rat.endId].includes(line.getState_PrimitiveId())).map(line => ({
    id: line.getState_PrimitiveId(), net: line.getState_Net(), layer: line.getState_Layer(),
    a: [line.getState_StartX(), line.getState_StartY()], b: [line.getState_EndX(), line.getState_EndY()],
    widthMil: line.getState_LineWidth()
}));
if (anchors.length !== 2) throw Error('expected two actual copper endpoint stubs');
const groundPins = [];
for (const component of await eda.pcb_PrimitiveComponent.getAll()) {
    for (const pin of await component.getAllPins()) {
        if (pin.getState_Net() === 'GND') groundPins.push({ref: component.getState_Designator(),
            pin: pin.getState_PadNumber(), id: pin.getState_PrimitiveId(), layer: pin.getState_Layer()});
    }
}
return {rat, anchors, groundRatlines: ground.items.length, groundPins};
"""


def inspect_copied_board(directory, session, board_id):
    from pour_contours import measure_trace_clearances
    guard = "if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!==" + json.dumps(board_id) + ") throw Error('wrong PCB');"
    read = invoke(directory, session, guard + READ)
    area = invoke(directory, session, guard + ANCHORS)
    top = [p for p in read["pours"] if p["net"] == "GND" and p["layer"] == 1]
    region = top[0]["region"] if len(top) == 1 else None
    if region and region["parent"] == top[0]["id"] and region["layer"] == top[0]["layer"]:
        matches = [p for p in read["all"] if p["parent"] == region["parent"] and p["layer"] == region["layer"]]
        if len(matches) == 1 and matches[0]["id"] == region["id"] and matches[0]["fillCount"] == len(region["fills"]):
            # This probe has no matching manufacturing plot for the Qwiic
            # readback. SDK contour coordinates need independent registration.
            clearance = measure_trace_clearances(region["fills"], area["anchors"], source_frame=None)
        else:
            clearance = {"status": "unknown", "reason": "native-fill-inventory-disagrees-with-linked-region"}
    else:
        clearance = {"status": "unknown", "reason": "missing-linked-top-ground-fill"}
    return {**summarize(read), "target": area, "topGroundToExistingTraces": clearance}


def top_ground_signature(observation):
    groups = [p for p in observation["pours"] if p["net"] == "GND" and p["layer"] == 1]
    if len(groups) != 1 or not groups[0]["region"]:
        return None
    region = groups[0]["region"]
    if region["parent"] != groups[0]["id"] or region["layer"] != 1 or not region["fills"]:
        return None
    entries = []
    for fill in region["fills"]:
        if not fill.get("pathCount") or not fill.get("pathSha256"):
            return None
        entries.append([fill["fill"], fill["width"], fill["pathSha256"]])
    return digest(json.dumps(sorted(entries), separators=(",", ":")).encode())


def focus_import(directory, session):
    for _ in range(15):
        boards = invoke(directory, session, "return (await eda.dmt_Pcb.getAllPcbsInfo()) || [];")
        if boards:
            break
        time.sleep(0.3)
    if len(boards) != 1:
        raise RuntimeError("Expected one PCB in the imported scratch project")
    source = json.dumps(boards[0]["uuid"])
    return invoke(directory, session, FOCUS + "const doc = await focusProbeBoard(" + source + """);
    return {source: doc.uuid, project: doc.parentProjectUuid, hostVersion: eda.sys_Environment.getEditorCurrentVersion()};
    """)


def probe(directory, session, observed, try_copy):
    observed["phase"] = "locate-source"
    ids = focus_import(directory, session)
    source = json.dumps(ids["source"])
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


def inspect_filesystem_copy(work, project, observed):
    source_root = work / "mask"
    destination = work / "isolated-rebuild"
    observed["phase"] = "duplicate-closed-project"
    clone, fingerprint = copy_native_project(source_root, project, destination)
    observed.update(mode="whole-directory-copy", sourceDirectorySha256=fingerprint,
                    sourceDirectoryChecks=[], copyDescriptor=clone.relative_to(work).as_posix())

    def confirm_source(stage):
        actual, count = directory_digest(source_root)
        observed["sourceDirectoryChecks"].append({"stage": stage, "sha256": actual, "entries": count})
        if actual != fingerprint:
            raise ValueError("Disposable source directory diverged from its initial byte hash")

    try:
        confirm_source("after-copy")
        observed["phase"] = "open-independent-project"
        with hidden(clone) as session:
            identity = focus_import(work, session)
            observed.update(identity)
            board = identity["source"]
            guard = "if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!==" + json.dumps(board) + ") throw Error('wrong scratch PCB');"
            observed["phase"] = "read-independent-project"
            observed["copyBefore"] = inspect_copied_board(work, session, board)
            confirm_source("before-rebuild")
            observed["phase"] = "rebuild-independent-project"
            try:
                observed["rebuildResult"] = invoke(work, session, guard + """
                const poured = await eda.pcb_PrimitivePour.rebuildAllCopperRegions();
                return poured.map(p => ({id: p.getState_PrimitiveId(), parent: p.getState_PourPrimitiveId(),
                    layer: p.getState_Layer(), fills: p.getState_PourFills().length}));
                """)
            except RuntimeError as err:
                if "REQUEST_TIMEOUT" in str(err):
                    raise
                observed["rebuildResult"] = {"hostError": str(err)}
            confirm_source("after-rebuild")
            observed["phase"] = "read-rebuilt-project"
            observed["copyAfter"] = inspect_copied_board(work, session, board)
            observed["phase"] = "save-independent-project"
            observed["saved"] = invoke(work, session, guard + "return await eda.pcb_Document.save();")
            if observed["saved"] is not True:
                raise RuntimeError("Native save failed")
        confirm_source("after-save-and-close")
        observed["copyDirectoryAfterSaveSha256"] = directory_digest(destination)[0]
        observed["phase"] = "reopen-independent-project"
        with hidden(clone) as reopened:
            reopened_ids = focus_import(work, reopened)
            if reopened_ids != identity:
                raise RuntimeError("Reopened project identity changed")
            observed["copyReopened"] = inspect_copied_board(work, reopened, board)
        signatures = {key: top_ground_signature(observed[key]) for key in ["copyBefore", "copyAfter", "copyReopened"]}
        observed["topGroundGeometrySha256"] = signatures
        observed["reopenedSameTopGroundGeometry"] = (
            signatures["copyReopened"] == signatures["copyAfter"] if all(signatures[k] for k in ["copyAfter", "copyReopened"]) else None)
        observed["phase"] = "completed"
    finally:
        confirm_source("final")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--try-native-copy", action="store_true",
                        help="Try the native copy API; only on an identified independent copy attempt a fill rebuild")
    mode.add_argument("--whole-project-copy", action="store_true",
                      help="Copy the closed disposable project directory, verify its fingerprint, rebuild and reopen the copy")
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
        observed = {}
        try:
            if args.whole_project_copy:
                inspect_filesystem_copy(work, project, observed)
            else:
                with hidden(project) as session:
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
