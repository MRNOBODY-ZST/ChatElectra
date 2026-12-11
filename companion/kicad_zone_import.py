"""Preview and stage an independent legacy KiCad board for LCEDA zone import."""

from collections import Counter
import argparse
from dataclasses import dataclass, field
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile


TOKEN = re.compile(rb'\s+|;[^\r\n]*|[()]|"(?:\\[\s\S]|[^"\\])*"|[^\s();"]+')
HEX_STAMP = re.compile(rb"[0-9A-Fa-f]{1,8}")
ZONE_FIELDS = {b"net", b"net_name", b"layer", b"tstamp"}


@dataclass
class Expression:
    name: bytes = b""
    # Keep scalar fields and token offsets. Polygon vertex lists stay on disk.
    args: list = field(default_factory=list)
    children: int = 0


def zone_index(raw):
    start = 3 if raw.startswith(b"\xef\xbb\xbf") else 0
    stack, zones, versions, reserved = [], [], [], set()
    root_seen = False
    cursor = start
    for match in TOKEN.finditer(raw, start):
        if match.start() != cursor:
            raise ValueError(f"Invalid KiCad token at byte {cursor}")
        cursor = match.end()
        token = match[0]
        if token.isspace() or token.startswith(b";"):
            continue
        if token == b"(":
            if stack:
                if not stack[-1].name:
                    raise ValueError("Missing KiCad expression name")
                stack[-1].children += 1
            elif root_seen:
                raise ValueError("More than one top-level KiCad expression")
            stack.append(Expression())
            continue
        if not stack:
            raise ValueError("Unexpected token outside the KiCad board")
        current = stack[-1]
        if token != b")":
            if not current.name:
                current.name = token
                if len(stack) == 1:
                    if token != b"kicad_pcb":
                        raise ValueError("Expected a kicad_pcb document")
                    root_seen = True
                if len(stack) == 2 and token == b"zone":
                    zones.append({"fields": {}, "outlines": 0, "fills": 0, "keepout": False})
            elif current.name in ZONE_FIELDS or current.name == b"version":
                current.args.append((token, match.start(), match.end()))
            continue
        if not current.name:
            raise ValueError("Empty KiCad expression")
        scalar = current.args[0] if len(current.args) == 1 and not current.children else None
        if current.name == b"tstamp" and scalar and HEX_STAMP.fullmatch(scalar[0]):
            reserved.add(int(scalar[0], 16))
        if len(stack) == 2 and current.name == b"version":
            versions.append(scalar)
        if len(stack) == 3 and stack[-2].name == b"zone":
            zone = zones[-1]
            if current.name in ZONE_FIELDS:
                zone["fields"].setdefault(current.name, []).append(scalar)
            elif current.name == b"polygon":
                zone["outlines"] += 1
            elif current.name == b"filled_polygon":
                zone["fills"] += 1
            elif current.name == b"keepout":
                zone["keepout"] = True
        stack.pop()
    if cursor != len(raw) or stack or not root_seen or len(versions) != 1 or not versions[0]:
        raise ValueError("Incomplete KiCad board or missing unique format version")
    return versions[0][0].decode("ascii"), zones, reserved


def analyze(raw):
    version, zones, reserved = zone_index(raw)
    records, stamps, changed, blocks = [], [], [], []
    for index, zone in enumerate(zones, 1):
        def scalar(name):
            values = zone["fields"].get(name, [])
            return values[0] if len(values) == 1 else None

        def label(name):
            value = scalar(name)
            if value is None:
                return None
            token = value[0]
            if token.startswith(b'"'):
                token = re.sub(rb'\\(["\\])', rb'\1', token[1:-1])
            return token.decode("utf8")

        stamp = scalar(b"tstamp")
        number = int(stamp[0], 16) if stamp and HEX_STAMP.fullmatch(stamp[0]) else None
        stamps.append(number)
        net_token = scalar(b"net")
        net_number = int(net_token[0]) if net_token and net_token[0].isdigit() else None
        records.append({"zone": index, "net": label(b"net_name"), "netNumber": net_number, "layer": label(b"layer"),
                        "stamp": label(b"tstamp"), "outlines": zone["outlines"], "filledPolygons": zone["fills"]})
    if version != "4":
        blocks.append("仅 KiCad PCB 文件格式 4 的重复零时间戳有本项目的宿主对照。")
    elif any(n is None for n in stamps) or any(n != 0 and count > 1 for n, count in Counter(stamps).items()):
        blocks.append("存在无法唯一解析的时间戳或重复的非零时间戳。")
    if stamps.count(0) > 1:
        next_stamp = 1
        for zone, record, number in zip(zones, records, stamps):
            if number != 0:
                continue
            if (zone["keepout"] or not record["net"] or not record["netNumber"] or
                    not (record["layer"] or "").endswith(".Cu") or not zone["outlines"]):
                blocks.append(f"铺铜区 {record['zone']} 的铜层、网络、轮廓或用途不符合该处理的实测条件。")
                continue
            while next_stamp in reserved:
                next_stamp += 1
            old, left, right = zone["fields"][b"tstamp"][0]
            changed.append({"zone": record["zone"], "offset": left, "end": right, "old": old.decode("ascii"),
                            "new": f"{next_stamp:0{len(old)}X}"})
            next_stamp += 1
    if blocks:
        changed = []
    parts, pos = [], 0
    for delta in changed:
        parts.extend((raw[pos:delta["offset"]], delta["new"].encode("ascii")))
        pos = delta["end"]
    result = b"".join([*parts, raw[pos:]]) if changed else raw
    report = {"status": "unsupported" if blocks else "ready" if changed else "no-change",
              "fileVersion": version, "sourceSha256": sha256(raw).hexdigest(), "candidateSha256": sha256(result).hexdigest(),
              "zones": records, "changes": changed, "limitations": blocks,
              "multipleOutlineZones": [r["zone"] for r in records if r["outlines"] > 1],
              "hostValidation": "pending"}
    if report["multipleOutlineZones"]:
        report["limitations"].append("存在多轮廓母区。实测 TinyFPGA 导入可保留缓存填充却遗漏母区轮廓。请对照每个轮廓，在独立副本重铺、保存再冷重开核查飞线及 DRC。")
    return report, result


def prepare(source, destination=None, expected=None):
    source = Path(source)
    if not source.is_absolute() or source.suffix.lower() != ".kicad_pcb":
        raise ValueError("需要已有 .kicad_pcb 板文件的绝对路径。")
    report, candidate = analyze(source.read_bytes())
    if destination is None:
        return report
    if expected != report["sourceSha256"]:
        raise ValueError("源板摘要与预览不一致，请重新预览。")
    if report["status"] != "ready":
        raise ValueError("该板没有适用的候选副本。请检查预览状态。")
    output = Path(destination)
    if not output.is_absolute() or output.suffix.lower() != ".kicad_pcb" or output.resolve() == source.resolve():
        raise ValueError("需要独立 .kicad_pcb 输出文件的绝对路径。")
    # Publish complete bytes exclusively. A retry after a lost response may
    # reuse the identical file, but never replace an existing different board.
    temp = tempfile.NamedTemporaryFile(dir=output.parent, delete=False)
    temp_path = Path(temp.name)
    try:
        with temp:
            temp.write(candidate)
        try:
            if os.name == "nt":
                temp_path.rename(output)
            else:
                os.link(temp_path, output)
        except FileExistsError:
            if not output.is_file() or output.read_bytes() != candidate:
                raise ValueError("输出位置已有其他文件，请另选路径。") from None
    finally:
        temp_path.unlink(missing_ok=True)
    return {**report, "status": "prepared", "outputPath": str(output)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("--output",type=Path)
    parser.add_argument("--source-sha256")
    args = parser.parse_args()
    if bool(args.output) != bool(args.source_sha256):
        parser.error("--output and --source-sha256 are used together")
    try:
        print(json.dumps(prepare(args.source.absolute(),args.output.absolute() if args.output else None,
                                 args.source_sha256),ensure_ascii=False,indent=2))
    except (OSError,ValueError) as exc:
        parser.exit(1,str(exc)+"\n")
