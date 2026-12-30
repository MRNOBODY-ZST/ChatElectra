"""在已核普通双端网上按 PCB 1.8 铜形试走单层路径。只读，不产生写入基线。"""
import argparse
import hashlib
import json
import re
from pathlib import Path
from zipfile import BadZipFile

from route_audit import PROTECTED
from pcb_geometry import ALL, EPS, number, read_layout
from route_search import Budget, Space, find_path, path_info, wire
from route_topology import Network
from shapely.geometry import Point, box


def probe(board, *, sha256, net, pins, layer, width, window, evidence, lift=(), budget=None):
    budget = budget or Budget()
    if not sha256 or sha256 != board.sha256 or not evidence.strip():
        raise ValueError("源文件摘要不匹配或缺少规则与用途依据")
    if board.issues or board.rules is None or board.outline is None:
        raise ValueError(f"板框、规则或几何不完整 {board.issues}")
    if (not net.strip() or net not in board.by_net or net in board.pours or PROTECTED.search(net)
            or re.search(r"(^|[_.+-])(HSE|LSE|SWDIO|DQS|MCLK|OSC)([_.+-]|$)", net, re.I)):
        raise ValueError("网络未知、为铺铜网或命中专项保护")
    network = Network(board, net)
    if layer not in (1, 2) or len(pins) != 2 or len(network.pads) != 2 or set(pins) != network.pads:
        raise ValueError("限定同一层的两个指定物理焊盘")
    items = network.items
    pads = [items[k] for k in pins]
    if any(p.layer not in (ALL, layer) for p in pads) or pads[0].touches(pads[1]):
        raise ValueError("焊盘层不适用或两盘已接触")
    if len(set(lift)) != len(lift) or set(lift) != set(items) - network.pads:
        raise ValueError("已有铜须逐项指明全部假设移除的目标线孔 ID")
    width = number(width, positive=True)
    if lift and (not network.connected or any(
        items[k].locked or items[k].kind not in ("line", "via")
        or (items[k].kind == "line" and abs(2 * items[k].radius - width) > EPS)
        for k in lift
    )):
        raise ValueError("不试移锁定、断连、混宽或未知铜")
    left, bottom, right, top = map(number, window)
    if min(right - left, top - bottom) <= width:
        raise ValueError("窗口过小或边界颠倒")
    for k in lift:
        item = items[k]
        if not box(left, bottom, right, top).covers(item.geom.buffer(item.radius)):
            raise ValueError(f"原铜 {k} 超出假设调整窗口")
    half = width / 2
    inner = (left + half, bottom + half, right - half, top - half)
    anchors = [p.geom.centroid.coords[0] for p in pads]
    if not all(p.at(a) and box(*inner).covers(Point(a)) for p, a in zip(pads, anchors)):
        raise ValueError("焊盘中心不在铜内或指定窗口不足")
    space = Space(board, net, layer, width, inner, set(lift), anchors)
    path, mode, count = find_path(space, *anchors, budget)
    result = dict(scope="offline-geometry-only", board=board.summary(), evidence=evidence, net=net,
                  pins=pins, anchorsMil=anchors, liftedIds=sorted(lift), layer=layer, widthMil=width,
                  boundsMil=window, gridMil=budget.grid, maxStates=budget.states, expanded=count,
                  straightBlockers=space.blockers(anchors), status=mode, hostDrc=None,
                  unverified=["refilled copper", "local rules", "drilled lands", "return path", "reopen"])
    if path:
        route = wire(net, layer, width, path)
        info = path_info(path, layer, width)
        if (info["nonStandard"] or not route.geom.is_simple or not box(*inner).covers(route.geom)
                or space.blockers(path) or not network.reconnected(lift, [route])):
            raise ValueError("候选未通过角度、窗口、净距或整网显式铜接触复核")
        result["candidate"] = info
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--pcb", help="归档中确切的 PCB/xxx.epcb 路径")
    parser.add_argument("--sha256", required=True, help="冻结的输入文件 SHA-256")
    parser.add_argument("--evidence", required=True, help="同版普通网用途、线宽和间距依据")
    parser.add_argument("--signal-net", required=True, help="明确核实的普通双端信号")
    parser.add_argument("--pads", nargs=2, required=True, help="两个确切的物理焊盘 ID")
    parser.add_argument("--layer", type=int, choices=(1, 2), required=True)
    parser.add_argument("--width-mil", type=float, required=True)
    parser.add_argument("--clearance-mil", type=float, required=True)
    parser.add_argument("--edge-mil", type=float, required=True)
    parser.add_argument("--bounds-mil", type=float, nargs=4, required=True, metavar=("L", "B", "R", "T"))
    parser.add_argument("--lift", action="append", default=[], help="逐项指定假设移除的本网线孔，不传只支持空网")
    parser.add_argument("--grid-mil", type=float, default=5)
    parser.add_argument("--max-states", type=int, default=12000)
    args = parser.parse_args()
    try:
        if hashlib.sha256(args.file.read_bytes()).hexdigest() != args.sha256:
            raise ValueError("源文件摘要不匹配")
        board = read_layout(args.file, args.pcb, args.clearance_mil, args.edge_mil)
        result = probe(board, sha256=args.sha256, net=args.signal_net, pins=args.pads, layer=args.layer,
                       width=args.width_mil, window=args.bounds_mil, evidence=args.evidence, lift=args.lift,
                       budget=Budget(grid=args.grid_mil, states=args.max_states))
    except (ValueError, OSError, BadZipFile) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
