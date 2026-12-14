"""Measure straight copper traces in a JLCEDA Pro PCB 1.8 export, without editing it."""
import argparse
import json
import math
from pathlib import Path
from zipfile import BadZipFile, ZipFile

MM_PER_MIL = 0.0254
COPPER = {"TOP", "BOTTOM", "SIGNAL", "PLANE"}


def read_board(path, member):
    if path.suffix.lower() == ".epcb":
        if member:
            raise ValueError("--pcb 仅用于选择 .epro 内的板文件")
        return path.name, path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() != ".epro":
        raise ValueError("请导出 .epro 或提供 PCB 1.8 的 .epcb 文件")
    with ZipFile(path) as archive:
        boards = [n for n in archive.namelist() if n.lower().endswith(".epcb")]
        matches = [n for n in boards if member is None or member == n]
        if len(matches) != 1:
            raise ValueError(f"请用 --pcb 指定唯一的板文件，可选项 {boards}")
        return matches[0], archive.read(matches[0]).decode("utf-8-sig")


def records(source):
    layers = {}
    traces = []
    header = False
    for number, line in enumerate(source.splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, list) or not row:
            raise ValueError(f"第 {number} 行记录无效")
        if not header:
            if row[:3] != ["DOCTYPE", "PCB", "1.8"]:
                raise ValueError("只支持 PCB 1.8 导出记录")
            header = True
        elif row[0] == "LAYER" and len(row) >= 3:
            layers[row[1]] = row[2]
        elif row[0] in ("LINE", "ARC"):
            if len(row) < 5 or not isinstance(row[3], str):
                raise ValueError(f"第 {number} 行缺少网络或层")
            if row[0] == "LINE" and (len(row) < 10 or not all(
                type(v) in (int, float) and math.isfinite(v) for v in row[5:9]
            )):
                raise ValueError(f"第 {number} 行 LINE 坐标无效")
            traces.append(row)
    if not header or not COPPER.intersection(layers.values()):
        raise ValueError("缺少 PCB 头或铜层定义")
    for row in traces:
        if row[4] not in layers:
            raise ValueError(f"图元 {row[1]} 引用了未定义的层 {row[4]}")
        if layers[row[4]] in COPPER:
            yield row


def measure(rows, threshold):
    directions = dict(horizontal=0, vertical=0, diagonal45=0, other=0, zero=0)
    lengths = []
    diagonals = []
    arcs = 0
    for row in rows:
        if row[0] == "ARC":
            arcs += 1
            continue
        x, y, u, v = row[5:9]
        dx, dy = abs(u - x), abs(v - y)
        length = math.hypot(dx, dy) * MM_PER_MIL
        lengths.append(length)
        if not dx or not dy:
            directions["horizontal" if dx else "vertical" if dy else "zero"] += 1
            continue
        kind = "diagonal45" if abs(dx - dy) < 1e-8 else "other"
        directions[kind] += 1
        # Perpendicular displacement from the closest horizontal, vertical or 45° ray.
        deviation = min(dx, dy, abs(dx - dy) / math.sqrt(2))
        diagonals.append(dict(id=row[1], net=row[3], layer=row[4], startMil=[x, y],
                              endMil=[u, v], lengthMm=length, kind=kind,
                              deviationMil=round(deviation, 6), angleDeg=round(math.degrees(math.atan2(dy, dx)), 5),
                              long=length > threshold))
    diagonals.sort(key=lambda d: d["lengthMm"], reverse=True)
    return dict(lines=len(lengths), arcsNotMeasured=arcs, directions=directions,
                totalMm=math.fsum(lengths), diagonalMm=math.fsum(d["lengthMm"] for d in diagonals),
                longest=diagonals[0] if diagonals else None,
                longCount=sum(d["long"] for d in diagonals),
                review=[d for d in diagonals if d["long"] or d["kind"] == "other"])


def report(path, member=None, threshold=2.0, nets=(), special=()):
    if not math.isfinite(threshold) or threshold <= 0:
        raise ValueError("--long-mm 须为正的有限数值")
    board, source = read_board(path, member)
    rows = list(records(source))
    missing = (set(nets) | set(special)) - {r[3] for r in rows}
    if missing:
        raise ValueError(f"这些网络没有铜层 LINE 或 ARC 记录 {sorted(missing)}")
    selected = [r for r in rows if not nets or r[3] in nets]
    return dict(file=str(path), pcb=board, longAboveMm=threshold,
                nets=sorted({r[3] for r in selected}), specialNets=sorted(set(special)),
                general=measure([r for r in selected if r[3] not in special], threshold),
                special=measure([r for r in selected if r[3] in special], threshold))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--pcb", help="包内路径，例如 PCB/abc.epcb")
    parser.add_argument("--long-mm", type=float, default=2.0, help="长斜段复查参考值，默认 2 mm")
    parser.add_argument("--net", action="append", default=[], help="只统计指定网，可重复")
    parser.add_argument("--special-net", action="append", default=[], help="单列受专项约束的网，可重复")
    args = parser.parse_args()
    try:
        result = report(args.file, args.pcb, args.long_mm, args.net, args.special_net)
    except (ValueError, OSError, BadZipFile) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))
