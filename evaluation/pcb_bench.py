"""Replay single-net top-layer search on frozen LCEDA geometry. No API, EDA or writes."""
import argparse
import hashlib
import itertools
import json
import math
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from shapely.geometry import LineString
from shapely.ops import unary_union

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = HERE / "AgenticPCBDesignBenchmark/Results"
PLANNER = Path("extension/scripts/route-planner.mjs")
BASE = "fdc2d073ef4822b3d357f98c6c40e39ce5f42229"
OLD_SHA = "0caa63a4a03ce3e77b95887f4af84fdd25f52afd5fcd0b8c7f19d3cf3893206d"
GRID, STATES = 5, 20_000
sys.path.insert(0, str(ROOT / ".agents/skills/pcb-routing-style/scripts"))
sys.path.insert(0, str(ROOT / ".agents/skills/plan-pcb-fabrication/scripts"))
from pcb_geometry import EPS, read_layout
from route_probe import probe
from route_search import Budget, Space, octile, path_info
from route_topology import Network
from screen import screen


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def envelopes(item, track_gap, gap):
    """Cover each diagonal by small closed boxes. Never drop part of its radius."""
    x, y, u, v = item.geom.bounds
    diagonal = item.geom.geom_type == "LineString" and min(u - x, v - y) > EPS
    parts = math.ceil(max(u - x, v - y) / 8) if diagonal else 1
    radius = item.radius + (gap - track_gap)
    for j in range(parts):
        if parts > 1:
            a = item.geom.interpolate(j / parts, normalized=True)
            b = item.geom.interpolate((j + 1) / parts, normalized=True)
            x, u = sorted((a.x, b.x))
            y, v = sorted((a.y, b.y))
        yield {"id": item.id, "bbox": dict(left=x - radius, right=u + radius,
                                           bottom=y - radius, top=v + radius)}


def tasks():
    for stem, expected in load(HERE / "pcb-bench-inputs.json").items():
        name = stem.removesuffix("-PCB")
        board = read_layout(RESULTS / name / (stem + ".epro"))
        require(board.sha256 == expected and not board.issues and board.rules and
                board.outline.equals(board.outline.envelope), f"unverified board {stem}")
        rules = board.rules
        x, y, u, v = board.outline.bounds
        bounds = dict(left=x + rules.edge, bottom=y + rules.edge, right=u - rules.edge, top=v - rules.edge)
        boxes = [(item.net, list(envelopes(item, rules.track, rules.gap(item.kind))))
                 for item in sorted(board.items, key=lambda i: i.id) if item.layer in (0, 1)]
        for net, items in sorted(board.by_net.items()):
            # Frozen geometrical study only. Never infer a live net's function from its name.
            if not (re.fullmatch("P[ABC][0-9]+", net) if name.startswith("L3-")
                    else net in ("TX_L", "RX_L", "$1N39", "$1N40", "$1N41")):
                continue
            pads = sorted((i for i in items if i.kind == "pad"), key=lambda p: p.id)
            lines = [i for i in items if i.kind == "line"]
            if len(pads) != 2 or any(p.layer not in (0, 1) for p in pads) or len({i.radius for i in lines}) != 1:
                continue
            lifted = {i.id for i in items if i.kind in ("line", "via")}
            require(net not in board.pours and Network(board, net).connected and
                    not any(board.by_id[k].locked for k in lifted), f"unsafe mask {stem}/{net}")
            points = [pad.geom.centroid.coords[0] for pad in pads]
            trace = dict(start=dict(zip("xy", points[0])), end=dict(zip("xy", points[1])),
                         widthMil=2 * lines[0].radius, clearanceMil=rules.track, gridMil=GRID,
                         bounds=bounds, maxStates=STATES, obstacles=[o for n, group in boxes if n != net for o in group])
            space = Space(board, net, 1, trace["widthMil"], board.outline.bounds, lifted, points)
            yield dict(id=f"{name}/{net}", pins=[p.id for p in pads], oldCopper=sorted(lifted),
                       oldVias=sum(i.kind == "via" for i in items), oldMm=sum(i.geom.length for i in lines) * .0254,
                       space=space, endpoints=points, trace=trace)


def solve(tasks, baseline=False):
    # The only archived executable we allow is the hash-pinned, dependency-free planner.
    script = (subprocess.check_output(["git", "show", f"{BASE}:{PLANNER.as_posix()}"], cwd=ROOT)
              if baseline else (ROOT / PLANNER).read_bytes()).replace(b"\r\n", b"\n")
    require(not baseline or digest(script) == OLD_SHA, "archived planner digest mismatch")
    runner = """
        import {readFileSync} from 'node:fs';
        import {pathToFileURL} from 'node:url';
        const {planTrace} = await import(pathToFileURL(process.argv[1]).href);
        const work = JSON.parse(readFileSync(0,'utf8'));
        const t = performance.now();
        const rows = work.map(planTrace);
        console.log(JSON.stringify({ms:performance.now()-t,rows}));
    """
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "planner.mjs"
        path.write_bytes(script)
        payload = json.dumps([item["trace"] for item in tasks], allow_nan=False)
        output = subprocess.check_output(["node", "--input-type=module", "-e", runner, str(path)],
                                         input=payload.encode(), cwd=tmp, timeout=180)
    result = json.loads(output)
    return dict(plannerSha256=digest(script), searchMs=round(result["ms"], 2)), result["rows"]


def review(task, points):
    """Independently check actual pad anchors, continuous centreline, widths and edge gaps."""
    start, end = task["endpoints"]
    space = task["space"]
    require(len(points) >= 2 and math.dist(start, points[0]) <= EPS and
            math.dist(end, points[-1]) <= EPS, f"wrong endpoints {task['id']}")
    for a, b in itertools.pairwise(points):
        dx, dy = abs(a[0] - b[0]), abs(a[1] - b[1])
        require(math.dist(a, b) > .0001 and min(dx, dy, abs(dx - dy)) <= EPS, "invalid segment")
    geom = LineString(points)
    require(geom.is_simple and not space.blockers(points), f"clearance or crossing {task['id']}")
    info = path_info(points, 1, space.width)
    # Geometric congestion proxy: length within one extra track width of a foreign obstacle.
    fringe = [i.geom.buffer(space.radius + i.radius + gap + space.width) for i, gap in space.obstacles
              if geom.distance(i.geom) < space.radius + i.radius + gap + space.width]
    fraction = geom.intersection(unary_union(fringe)).length / geom.length if fringe else 0
    return dict(pointsMil=points, lengthMm=info["lengthMm"], bends=info["bends"],
                detourVsOctile=round(geom.length / octile(start, end) - 1, 6),
                nearObstacleFraction=round(fraction, 6), vias=0, geometryViolations=0)


def collect(tasks, rows):
    records = []
    for task, row in zip(tasks, rows, strict=True):
        record = dict(reason=row["reason"], checks=row["obstacleChecks"], states=row["expandedStates"])
        require(record["states"] <= STATES and record["checks"] <= 2_000_000, "budget exceeded")
        if row["status"] == "planned":
            points = [(p["x"], p["y"]) for p in row["points"]]
            record.update(review(task, points))
            require(abs(row["lengthMil"] * .0254 - record["lengthMm"]) <= 1e-6 and
                    record["bends"] == row["bendCount"], "planner summary mismatch")
        else:
            require(row["status"] in ("blocked", "budget-exhausted") and "points" not in row, row)
        records.append(record)
    return records


def shape_reference(task):
    """Different solver and geometry, not part of JS search success or timing."""
    space = task["space"]
    result = probe(space.board, sha256=space.board.sha256, net=space.net, pins=task["pins"],
                   layer=space.layer, width=space.width, window=space.window, evidence=task["id"],
                   lift=task["oldCopper"], budget=Budget(grid=GRID, states=STATES))
    points = result.get("candidate", {}).get("pointsMil")
    return dict(reason=result["status"], states=result["expanded"], **(review(task, points) if points else {}))


def summarize(tasks, rows, common):
    found = [row for row in rows if "pointsMil" in row]
    return dict(attempts=len(rows), routed=len(found), completionRate=len(found) / len(rows),
                reasons=Counter(r["reason"] for r in rows), checks=sum(r["checks"] for r in rows),
                states=sum(r["states"] for r in rows), geometryViolations=sum(r["geometryViolations"] for r in found),
                hostDrc=None, removableViaCandidates=sum(t["oldVias"] for t, r in zip(tasks, rows)
                                                        if "pointsMil" in r),
                commonCount=len(common), commonLengthMm=round(math.fsum(rows[i]["lengthMm"] for i in common), 6),
                oldViaCount=sum(t["oldVias"] for t in tasks),
                commonBends=sum(rows[i]["bends"] for i in common),
                commonMeanNearObstacle=mean(rows, common, "nearObstacleFraction"),
                commonMeanDetourVsBest=mean(rows, common, "detourVsBestObserved"),
                commonMeanDetourVsOctile=mean(rows, common, "detourVsOctile"))


def mean(rows, indices, key):
    return round(math.fsum(rows[i][key] for i in indices) / len(indices), 8) if indices else None


def archive_metrics(revision):
    name = "L3-STM32F411-Run" + revision
    folder = RESULTS / name
    board = read_layout(folder / (name + ".epro"))
    check = load(folder / "check.json")
    pin = load(folder / "PinPaths.json")
    ground = load(folder / "GroundPaths.json")
    for key, sha in check["sha256"].items():
        require(digest((folder / key).read_bytes()) == sha, f"mismatched evidence {key}")
    require(pin["board"]["sha256"] == ground["board"]["sha256"] == board.sha256
            == check["sha256"][name + ".epro"] and
            check["drc"]["boardId"] == check["online"]["saved"]["boardId"], "stale evidence")
    projected = {p["net"]: p for p in pin["projectedPairs"]}
    require(set(projected) == {"HSE_IN", "HSE_OUT", "LSE_IN", "LSE_OUT", "USB_DP", "USB_DM"}
            and len(pin["projectedPairs"]) == 6 and pin["reference"] == {"net": "GND", "layer": 2},
            "unexpected critical paths")
    passed = sum(p["status"] == "measured" and p["projection"]["status"] == "inside"
                 for p in projected.values())
    routes = {tuple(p["pins"]): p for p in pin["pairs"] + pin["projectedPairs"]}
    usb = {}
    for face in "AB":
        legs = [routes["USB1." + face + pin_id, "U1." + dest] for pin_id, dest in [("6", "33"), ("7", "32")]]
        require([r["net"] for r in legs] == ["USB_DP", "USB_DM"] and
                all(r["status"] == "measured" for r in legs), "USB path mismatch")
        usb[face] = dict(dpMinusDmMm=round(legs[0]["lineMm"] - legs[1]["lineMm"], 6),
                         layerChanges=[r["layerChanges"] for r in legs], impedancePass=None, timingPass=None)
    report = screen(board)
    path, = [row for row in ground["paths"] if row["pins"] == ["C20.2", "U3.39"]]
    require(path["status"] == "estimated", "missing decoupling return")
    return dict(archive=name, sha256=board.sha256, hostDrc=check["drc"]["totalCount"],
                ratlines=check["readback"]["ratlineCount"], schematicNoConnect=check["schematic"]["restoredNoConnectCount"],
                allLineMm=round(math.fsum(i.geom.length for i in board.items if i.kind == "line") * .0254, 6),
                drilledVias=check["metal"]["viaDrillCount"], viaDrillToSmdContacts=len(report["drillTouchesSmd"]),
                opens=check["metal"]["opens"], shorts=check["metal"]["shorts"], manufacturingRelease=None,
                criticalProjection=dict(inside=passed, total=len(projected), fraction=passed / len(projected),
                                        minimumMarginMil=min(p["projection"]["marginMil"] for p in projected.values())),
                returnCurrentVerified=None, usb=usb, decouplingReturn=path)


def human_gap():
    # Retrospective controlled endpoints, not a hidden test or a quality endorsement.
    source, = (ROOT / "training/oshwhub-study/lessons").glob("*-k7p3.md")
    text = source.read_text(encoding="utf-8")
    match = re.search(r"U1.23 至 H2.15 的 P2.2，比作者少 (\d+) 孔，却从 ([\d.]+) 增到 ([\d.]+) mil，"
                      r"盘外折点从 (\d+) 增到 (\d+)", text)
    require(match, "recheck K7P3 reference pin comparison")
    vias, original, candidate, bends, after = map(float, match.groups())
    return dict(source=source.name, pins=["U1.23", "H2.15"], net="P2.2",
                offPadDeltaMil=round(candidate - original, 2), viaDelta=-int(vias),
                bendDelta=int(after - bends), expertGradeVerified=None)


def compare_reference(task, current, reference):
    """External, pre-reviewed comparison on the *same* frozen ordinary two-pad problem."""
    space = task["space"]
    require(reference["sha256"] == space.board.sha256 and reference["pins"] == task["pins"]
            and reference["layer"] == space.layer and reference["widthMil"] == space.width
            and isinstance(reference["reviewEvidence"], str) and reference["reviewEvidence"].strip(),
            "reference input mismatch or missing review evidence")
    human = review(task, reference["pointsMil"])
    delta = None
    if "pointsMil" in current:
        delta = {key: round(current[key] - human[key], 6)
                 for key in ("lengthMm", "bends", "nearObstacleFraction")}
    return dict(reference=human, currentMinusReference=delta,
                reviewEvidence=reference["reviewEvidence"], expertGradeVerified=None)


def benchmark(compare=False, references=None):
    references = references or {}
    work = list(tasks())
    require(len(work) == 89, "changed task population")
    runs, stats = {}, {}
    for name in (["baseline", "current"] if compare else ["current"]):
        meta, rows = solve(work, name == "baseline")
        runs[name] = collect(work, rows)
        stats[name] = meta
    common = [i for i in range(len(work)) if all("pointsMil" in rows[i] for rows in runs.values())]
    require(isinstance(references, dict) and not (set(references) - {t["id"] for t in work}),
            "unknown reference task")
    records = []
    for i, task in enumerate(work):
        candidates = {name: rows[i] for name, rows in runs.items()}
        candidates["shapeReference"] = shape_reference(task)
        measured = [r for r in candidates.values() if "lengthMm" in r]
        for row in measured:
            row["detourVsBestObserved"] = round(row["lengthMm"] / min(r["lengthMm"] for r in measured) - 1, 6)
        record = {key: task[key] for key in ("id", "pins", "oldCopper", "oldVias", "oldMm")}
        record.update(layer=1, widthMil=task["trace"]["widthMil"], **candidates)
        if task["id"] in references:
            record["humanComparison"] = compare_reference(task, candidates["current"], references[task["id"]])
        records.append(record)
    for name, rows in runs.items():
        stats[name].update(summarize(work, rows, common))
    stats["shapeReference"] = dict(reasons=Counter(r["shapeReference"]["reason"] for r in records),
                                   routed=sum("pointsMil" in r["shapeReference"] for r in records))
    return dict(scope="independent offline top-layer masks only", gridMil=GRID, maxStates=STATES,
                maxObstacleChecksJS=2_000_000, stats=stats, humanReference=human_gap(),
                archives=[archive_metrics("04"), archive_metrics("05")], tasks=records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", action="store_true", help="also run the digest-checked planner from fdc2d07")
    parser.add_argument("--human-reference", type=Path, help="reviewed same-input reference polylines in JSON")
    args = parser.parse_args()
    references = load(args.human_reference) if args.human_reference else None
    print(json.dumps(benchmark(args.compare, references), ensure_ascii=False, allow_nan=False, indent=2))
