"""只读复核 PCB 绕行和成对过孔，输出离线几何候选，不写入工程。"""

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from zipfile import BadZipFile

try:
    from bridge_trial import ViaSize, bridge_trial
    from local_reroute import Pose
    from pcb_geometry import EPS, read_layout
    from route_search import (
        Budget,
        Space,
        bounds,
        find_path,
        length,
        mm,
        octile,
        path_info,
        short_corners,
        wire,
    )
    from route_topology import Network
    from shapely.errors import GEOSException
    from via_audit import review_vias
except ImportError as exc:
    if exc.name and exc.name.startswith("shapely"):
        sys.exit("布线复核需要 Shapely 2，安装命令为 python3 -m pip install shapely==2.1.2")
    raise

from route_summary import markdown
from trace_style import MM_PER_MIL

# Never infer permission from a name. These are additional vetoes, not a classifier.
PROTECTED = re.compile(
    r"(^|[/_.+\-])(?:[A-Z]*GND\d*|V(?:CC|DD|SS|BUS|BAT|IN|OUT|REF|EE)\w*|"
    r"\d+V\d*|POWER|PWR|USB\w*|D[+\-]|CC[12]|DDR\w*|\w*CLK\d*|XTAL\w*|"
    r"RF\d*|ANT\d*|PCIE\w*|MIPI\w*|HDMI\w*)(?:$|[/_.+\-])",
    re.IGNORECASE,
)


def veto(net, signals, special):
    if net.net in special or PROTECTED.search(net.net):
        return "protected-net"
    if net.net in net.board.pours:
        return "pour-connected"
    if net.net not in signals:
        return "role-unconfirmed"
    return net.reason()


def labels(net, layer, points):
    return [sorted(net.terminals.get((layer, p), ())) for p in points]


def search_branch(net, branch, budget, reason, bridge):
    start, end = branch.ends
    ideal = octile(start, end)
    info = path_info(branch.points, branch.layer, branch.width, budget.long_mm)
    info.update(
        ids=branch.ids,
        anchors=labels(net, branch.layer, branch.ends),
        octileMm=mm(ideal),
        chordMm=mm(math.dist(start, end)),
        ratio=round(branch.span / ideal, 4) if ideal > EPS else None,
    )
    protected = reason or branch.protection()
    if protected:
        return dict(info, status=protected)
    pairs = net.cuts(branch, budget.attachments)
    if not pairs:
        return dict(info, status="ambiguous-cut")
    limit = branch.span - budget.min_saving / MM_PER_MIL
    best = None
    trials = []
    for a, b in pairs:
        if octile(a, b) > limit + EPS or octile(a, b) >= branch.span - EPS:
            continue
        window = bounds([*branch.points, a, b], budget.margin)
        space = Space(net.board, net.net, branch.layer, branch.width, window, branch.ids, (a, b))
        route, mode, count = find_path(space, a, b, budget, limit)
        trial = {
            "endsMil": [a, b],
            "mode": mode,
            "expanded": count,
            "straightBlockers": space.blockers([a, b]),
        }
        trials.append(trial)
        if not route:
            continue
        candidate = wire(net.net, branch.layer, branch.width, route)
        if not net.reconnected(branch.ids, [candidate]):
            trial["mode"] = "connectivity-rejected"
            continue
        size = length(route)
        if size >= branch.span - EPS:
            continue
        best = path_info(route, branch.layer, branch.width, budget.long_mm)
        best.update(
            topology="same-ends" if (a, b) == branch.ends else "other-tap",
            anchors=labels(net, branch.layer, (a, b)),
            savedMm=mm(branch.span - size),
            netAfterMm=mm(net.total - branch.span + size),
            viaDelta=0,
        )
        if best["longCount"]:
            shaped = short_corners(route, budget.long_mm)
            alternate = wire(net.net, branch.layer, branch.width, shaped)
            if (
                shaped != route
                and alternate.geom.is_simple
                and not space.blockers(shaped)
                and net.reconnected(branch.ids, [alternate])
                and length(shaped) < branch.span - EPS
            ):
                style = path_info(shaped, branch.layer, branch.width, budget.long_mm)
                style.update(savedMm=mm(branch.span - length(shaped)))
                best["shortCorners"] = style
        limit = size - EPS * 2
    info.update(trials=trials)
    if bridge and trials:
        info["bridge"] = bridge_trial(net, branch, pairs, bridge, budget, limit)
    if best:
        return dict(info, status="shorter-candidate", candidate=best)
    if not trials:
        return dict(info, status="below-threshold")
    if any(t["mode"] == "budget-exhausted" for t in trials):
        return dict(info, status="budget-exhausted")
    return dict(info, status="no-shorter-found")


def analyze(board, *, signals=(), special=(), nets=(), budget=None, neighbors=(), poses=(), bridge=None):
    """Only engineer-confirmed ordinary signals get speculative reroutes."""
    budget = budget or Budget()
    signals, special, nets = map(set, (signals, special, nets))
    known = {name for name in board.by_net if name}
    neighbors = set(neighbors)
    missing = (signals | special | nets | neighbors) - known
    if not known:
        raise ValueError("没有可复核的具名铜网")
    if missing or "" in (signals | special | nets | neighbors):
        raise ValueError(f"未找到指定网络 {sorted(missing)}")
    if signals & special:
        raise ValueError(f"普通与专项网络名单重叠 {sorted(signals & special)}")
    selected = sorted(nets or known)
    networks = {name: Network(board, name) for name in selected}
    if poses and (not neighbors or any(p.ref not in board.origins for p in poses)):
        raise ValueError("--try-pose 需要指定 --neighbor-net 和板上存在的位号")
    helpers = []
    for name in sorted(neighbors):
        helper = networks.get(name) or Network(board, name)
        reason = veto(helper, neighbors, special)
        if reason:
            raise ValueError(f"不可参与重排的邻网 {name} ({reason})")
        helpers.append(helper)
    results = []
    statuses = Counter()
    via_status = Counter()
    bridge_status = Counter()
    for name, net in networks.items():
        reason = veto(net, signals, special)
        paths = [search_branch(net, b, budget, reason, bridge) for b in net.branches]
        bridge_status.update(p["bridge"]["status"] for p in paths if "bridge" in p)
        vias, reviews = review_vias(net, budget, reason, helpers, poses)
        via_status.update(v["status"] for v in vias)
        results.append(
            {
                "net": name,
                "guard": reason,
                "padCount": len(net.pads),
                "viaCount": len(net.vias),
                "totalMm": mm(net.total),
                "branches": paths,
                "vias": vias,
                "viaPairs": reviews,
            }
        )
        statuses.update(p["status"] for p in paths)
    return {
        "schema": 1,
        "scope": "offline-candidates-only",
        "board": board.summary(),
        "limits": [
            "no-pour-refill",
            "no-return-path-or-impedance-check",
            "no-native-drc",
            "verify-net-class-and-local-rules",
            "alternatives-not-additive",
        ],
        "settings": {
            "gridMil": budget.grid,
            "marginMil": budget.margin,
            "maxStates": budget.states,
            "maxAttachments": budget.attachments,
            "minSavingMm": budget.min_saving,
            "longMm": budget.long_mm,
            "signalNets": sorted(signals),
            "specialNets": sorted(special),
            "neighborNets": sorted(neighbors),
            "poses": [vars(p) for p in poses],
            "bridgeMil": vars(bridge) if bridge else None,
        },
        "totals": {
            "nets": len(results),
            "lines": sum(len(n.lines) for n in networks.values()),
            "branches": sum(statuses.values()),
            "branchStatus": dict(statuses),
            "vias": sum(via_status.values()),
            "viaStatus": dict(via_status),
            "bridgeStatus": dict(bridge_status),
            "viaPairs": sum(len(row["viaPairs"]) for row in results),
        },
        "networks": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="PCB 1.8 .epro 或 .epcb")
    parser.add_argument("--pcb", help="多板包的 PCB/xxx.epcb 路径")
    parser.add_argument(
        "--format", choices=("json", "markdown"), default="json", help="详细 JSON 或中文 Markdown 摘要"
    )
    parser.add_argument("--net", action="append", default=[], help="仅报告这个网，仍保留全板障碍。可重复")
    parser.add_argument("--signal-net", action="append", default=[], help="允许试算的普通信号网，可重复")
    parser.add_argument("--special-net", action="append", default=[], help="保护的专项网络，可重复")
    parser.add_argument(
        "--neighbor-net",
        action="append",
        default=[],
        help="去孔试算允许一起重排的普通邻网，每次一条支路，可重复",
    )
    parser.add_argument(
        "--try-pose",
        action="append",
        default=[],
        metavar="REF,DX,DY,DEG",
        help="去孔试算时双焊盘器件的相对位移 mil 和旋转增量，可重复",
    )
    parser.add_argument("--min-saving-mm", type=float, default=0.5, help="绕行候选至少缩短的 mm 数")
    parser.add_argument("--long-mm", type=float, default=2, help="长斜线的复查参考值")
    parser.add_argument("--grid-mil", type=float, default=5)
    parser.add_argument("--margin-mil", type=float, default=80)
    parser.add_argument("--max-states", type=int, default=12000, help="每次搜索的状态预算")
    parser.add_argument(
        "--max-attachments", type=int, default=8, help="每支路尝试的端点组合，1 表示固定端点"
    )
    parser.add_argument("--clearance-mil", type=float, help="显式净距下限")
    parser.add_argument("--edge-mil", type=float, help="板边间距下限")
    parser.add_argument(
        "--bridge-mil", metavar="DRILL,OUTER", help="可选，按指定孔径和外径 mil 对比增加两孔的跨层捷径"
    )
    args = parser.parse_args()
    try:
        board = read_layout(args.file, args.pcb, args.clearance_mil, args.edge_mil)
        budget = Budget(
            args.grid_mil,
            args.margin_mil,
            args.max_states,
            args.min_saving_mm,
            args.max_attachments,
            args.long_mm,
        )
        report = analyze(
            board,
            signals=args.signal_net,
            special=args.special_net,
            nets=args.net,
            budget=budget,
            neighbors=args.neighbor_net,
            poses=[Pose.parse(t) for t in args.try_pose],
            bridge=ViaSize.parse(args.bridge_mil) if args.bridge_mil else None,
        )
        print(
            markdown(report)
            if args.format == "markdown"
            else json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
        )
    except (OSError, ValueError, BadZipFile, GEOSException, TypeError, IndexError, KeyError) as error:
        parser.error(f"无法复核 {error}")
    if board.issues:
        sys.exit(2)


if __name__ == "__main__":
    main()
