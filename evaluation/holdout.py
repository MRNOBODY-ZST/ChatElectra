"""Prepare masked source boards and account for the frozen LCEDA comparison."""
import argparse
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import io
import json
import math
import os
from pathlib import Path
import re
import sys
from urllib.parse import quote
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parent
MANIFEST = json.loads((ROOT / "holdout-v1.json").read_text(encoding="utf-8"))
LIMIT = 96 * 1024 * 1024


def digest(payload):
    return sha256(payload).hexdigest()


def put_checked(path, data, expected):
    if digest(data) != expected:
        raise ValueError(f"{path.name}: SHA-256 differs from frozen source")
    if path.exists():
        if digest(path.read_bytes()) != expected:
            raise ValueError(f"{path.name}: existing cache file differs")
    else:
        with path.open("xb") as out:
            out.write(data)


def get_board(board, cache, fetch):
    cache.mkdir(parents=True, exist_ok=True)
    files = [(board["path"], cache / (board["id"] + Path(board["path"]).suffix), board["sourceSha256"]),
             (board["licensePath"], cache / (board["id"] + ".rights.txt"), board["licenseSha256"])]
    if fetch and any(not path.exists() for _, path, _ in files):
        # Download only from the known project at the manifest revision. Never
        # extract an upstream archive into the user's working tree.
        url = f"https://codeload.github.com/{board['repository']}/zip/{board['revision']}"
        request = Request(url, headers={"User-Agent": "ChatElectra-board-evaluation"})
        with urlopen(request, timeout=60) as remote:
            data = remote.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise ValueError("Archive exceeds download budget")
        with ZipFile(io.BytesIO(data)) as archive:
            for relative, path, expected in files:
                matches = [i for i in archive.infolist() if i.filename.split("/", 1)[-1] == relative]
                if len(matches) != 1 or matches[0].file_size > LIMIT:
                    raise ValueError(f"Unexpected archive member: {relative}")
                put_checked(path, archive.read(matches[0]), expected)
    for _, path, expected in files:
        if digest(path.read_bytes()) != expected:
            raise ValueError(f"{path.name}: cache hash mismatch")
    return files[0][1].read_bytes()


def select_edge(segments):
    # Count endpoints on a layer, excluding intentional joins through vias.
    endpoints = Counter((s["layer"], p) for s in segments for p in (s["a"], s["b"]))
    options = []
    for seg in segments:
        a, b, layer = seg["a"], seg["b"], seg["layer"]
        if seg["straight"] and a != b and endpoints[layer,a] >= 2 and endpoints[layer,b] >= 2:
            a, b = sorted((a,b))
            squared = sum((x - y) ** 2 for x, y in zip(a,b))
            options.append(((-squared, a, b, layer, seg["index"]), seg))
    if not options:
        raise ValueError("No eligible edge satisfies the frozen mask protocol")
    return min(options, key=lambda pair: pair[0])[1]


def inspect_eagle(raw, net):
    text = raw.decode("utf-8")
    xml = ET.fromstring(raw)
    signals = xml.findall("./drawing/board/signals/signal")
    target = next(s for s in signals if s.get("name") == net)
    wires = target.findall("wire")
    # The XML tree selects the net. Pair its index with exact text spans so
    # masking removes one wire without serializing or reformatting the source.
    blocks = list(re.finditer(r"<signal\s+[^>]*>.*?</signal>", text, re.S))
    if len(blocks) != len(signals):
        raise ValueError("Unsupported EAGLE signal structure")
    block = blocks[signals.index(target)]
    spans = list(re.finditer(r"<wire\s+[^>]*/>", block[0]))
    if len(spans) != len(wires):
        raise ValueError("Unsupported EAGLE wire structure")
    segs = []
    for i,w in enumerate(wires):
        coords = tuple(Decimal(w.attrib[key]) for key in ("x1","y1","x2","y2"))
        segs.append({"index":i,"layer":w.get("layer"),"width":Decimal(w.attrib["width"]),
                     "straight":Decimal(w.get("curve","0")) == 0,"a":coords[:2],"b":coords[2:]})
    setup = xml.find(".//designrules/param[@name='layerSetup']")
    layers = re.findall(r"\d+", setup.attrib["value"])
    selected = select_edge(segs)
    match = spans[selected["index"]]
    start, end = block.start() + match.start(), block.start() + match.end()
    counts = {"copperLayers":len(layers),"nets":len(signals),
              "components":len(xml.findall("./drawing/board/elements/element")),
              "signalTrackRecords":sum(len(s.findall("wire")) for s in signals),
              "targetTrackRecords":len(wires),"targetPadContacts":len(target.findall("contactref"))}
    return counts, selected, text[:start]+text[end:]


def inspect_kicad(raw, net):
    # Both frozen KiCad inputs use the legacy one-line segment statements.
    # Fail closed if presented with a multiline segment or an unfamiliar file.
    text = raw.decode("utf-8")
    nets = {name.strip('"'): code for code,name in re.findall(r"^  \(net (\d+) ([^\r\n]+)\)\r?$", text, re.M)}
    code = nets[net]
    statements = list(re.finditer(r"^  \(segment [^\r\n]+\)(?=\r?$)", text, re.M))
    if len(statements) != text.count("(segment "):
        raise ValueError("Unsupported KiCad segment layout")
    target = [s for s in statements if f"(net {code})" in s[0]]
    segs = []
    for i, s in enumerate(target):
        def xy(key):
            return tuple(Decimal(k) for k in re.search(r"\("+key+r" ([^()]+)\)",s[0])[1].split())
        segs.append({"index":i,"straight":True,"a":xy("start"),"b":xy("end"),
                     "layer":re.search(r"\(layer ([^()]+)\)", s[0])[1].strip('"'),"width":xy("width")[0]})
    selected = select_edge(segs)
    match = target[selected["index"]]
    counts = {"copperLayers":len(re.findall(r'\(\s*\d+\s+"?[\w.]+\.Cu"?\s+(?:signal|power|mixed|jumper)',text)),
              "nets":len(nets)-int("" in nets),"components":len(re.findall(r"^  \(module ",text,re.M)),
              "signalTrackRecords":len(statements),"targetTrackRecords":len(target)}
    return counts, selected, text[:match.start()]+text[match.end():]


def prepare(board, cache, fetch, export):
    raw = get_board(board, cache, fetch)
    ext = Path(board["path"]).suffix
    counts, edge, masked = (inspect_eagle if ext == ".brd" else inspect_kicad)(raw, board["targetNet"])
    masked = masked.encode("utf-8")
    if counts["copperLayers"] != board["copperLayers"] or len(masked) >= len(raw):
        raise ValueError("Frozen geometry and source disagree")
    if export:
        put_checked(export / (board["id"]+ext), masked, digest(masked))
        put_checked(export / (board["id"]+".rights.txt"), (cache/(board["id"]+".rights.txt")).read_bytes(), board["licenseSha256"])
    points = sorted((edge["a"],edge["b"]))
    return {"id":board["id"],"family":board["family"],"sourceSha256":board["sourceSha256"],"maskedSha256":digest(masked),
            "sourceUrl":f"https://github.com/{board['repository']}/blob/{board['revision']}/{quote(board['path'])}",
            "license":board["license"],"nativeSourceFormat":"EAGLE" if ext == ".brd" else "KiCad",
            "targetNet":board["targetNet"],"sourceCounts":counts,"layer":edge["layer"],"widthMm":float(edge["width"]),
            "endpointsMm":[list(map(float,p)) for p in points],"referenceLengthMm":math.dist(*points)}


def run_matrix(records, report, evidence_dir=None):
    board_map = {r["id"]:r for r in report}
    slots = {(board,mode,trial):None for board in board_map for mode in MANIFEST["budget"]["modes"]
             for trial in range(1,MANIFEST["budget"]["repetitions"]+1)}
    for record in records:
        key = record["board"],record["mode"],record["trial"]
        if type(record["trial"]) is not int or key not in slots or slots[key] is not None:
            raise ValueError(f"Invalid or duplicate result slot: {key}")
        if record["maskedSha256"] != board_map[key[0]]["maskedSha256"]:
            raise ValueError("Stale board evidence")
        status = record["status"]
        if status not in ("passed","failed","timeout","unsupported"):
            raise ValueError("Invalid run status")
        if type(record.get("wallSeconds")) not in (int,float) or not math.isfinite(record["wallSeconds"]) or record["wallSeconds"]<0:
            raise ValueError("Invalid elapsed time")
        evidence = None
        if evidence_dir is not None:
            path = (evidence_dir / record.get("evidenceFile","")).resolve()
            if not path.is_relative_to(evidence_dir.resolve()) or not path.is_file():
                raise ValueError("Missing evidence inside results directory")
            payload = path.read_bytes()
            evidence = json.loads(payload)
            if (digest(payload) != record.get("evidenceSha256") or
                    any(evidence.get(k) != record[k] for k in ("board","mode","trial","maskedSha256","wallSeconds")) or
                    evidence.get("status", "passed" if status == "passed" else None) != status):
                raise ValueError("Evidence hash, status or slot identity mismatch")
        if status == "passed":
            required = ("nativeFidelity","reopenedConnected","noNewDrc","protectedRecords")
            if (evidence_dir is None or not re.fullmatch("[0-9a-f]{64}", record.get("evidenceSha256","")) or
                    record["wallSeconds"] > MANIFEST["budget"]["maxWallSecondsPerRun"] or
                    type(record.get("candidates")) is not int or not 1 <= record["candidates"] <= MANIFEST["budget"]["maxCandidates"] or
                    type(record.get("replans")) is not int or not 0 <= record["replans"] <= MANIFEST["budget"]["maxReplans"]):
                raise ValueError("Passing result lacks a valid report hash or execution budget")
            if (any(evidence.get(k) is not True for k in required)
                    or not evidence.get("sourceBoardId") or not evidence.get("copyBoardId")
                    or evidence["sourceBoardId"] == evidence["copyBoardId"]):
                raise ValueError("Report hash, identity, or native evidence assertions do not match this run")
        slots[key] = status
    return [{"mode":mode,"planned":sum(k[1]==mode for k in slots),
             "observed":sum(k[1]==mode and v is not None for k,v in slots.items()),
             "passed":sum(k[1]==mode and v=="passed" for k,v in slots.items()),
             **{state:sum(k[1]==mode and v==state for k,v in slots.items()) for state in ("failed","timeout","unsupported")},
             "threeOfThree":sum(all(slots[board,mode,i]=="passed" for i in range(1,4)) for board in board_map),
             "notRun":sum(k[1]==mode and v is None for k,v in slots.items())}
            for mode in MANIFEST["budget"]["modes"]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cache_base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home()/".cache"
    parser.add_argument("--cache-dir",type=Path,default=Path(cache_base)/"ChatElectra"/"holdout-v1")
    parser.add_argument("--fetch",action="store_true",help="Download pinned upstream projects into the cache")
    parser.add_argument("--export",type=Path,help="Write masked copies and their upstream licenses to a new directory")
    parser.add_argument("--results",type=Path,help="JSON array of observed native runs")
    args = parser.parse_args()
    if args.export:
        args.export.mkdir(parents=True,exist_ok=False)
    report = [prepare(b,args.cache_dir,args.fetch,args.export) for b in MANIFEST["boards"]]
    results = json.loads(args.results.read_text(encoding="utf-8-sig")) if args.results else []
    return {"protocol":MANIFEST["version"],"stage":"original-board-and-mask-verified","preparedBoards":len(report),
            "independentFamilies":len({b["family"] for b in report}),"boards":report,
            "nativeMatrix":run_matrix(results,report,args.results.parent if args.results else None)}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        print(json.dumps(main(),ensure_ascii=False,indent=2))
    except (KeyError, ValueError, OSError, StopIteration) as exc:
        print(json.dumps({"error":str(exc)},ensure_ascii=False),file=sys.stderr)
        raise SystemExit(1)
