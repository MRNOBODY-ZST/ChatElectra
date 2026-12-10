"""Offline field-level checks for the masked Qwiic Twist EAGLE import."""
import json
from collections import Counter
from decimal import Decimal
from math import isclose
from xml.etree import ElementTree

from holdout import MANIFEST, ROOT, digest
from pad_layer_fidelity import compare_net_pin_layers
from probe_poured import top_ground_signature
from verify_pour_spacing import track_to_pour


BOARD = "qwiic-twist"
TARGET = "ENCODER_A"
OBSERVED = ROOT / "outline-regression" / "copper-gap"
# Hash the checked-in LF representation, independent of a Windows checkout's EOL.
RECEIPTS = {
    "spacing-snapshot.json": "31cad6a5ec9488ec2ca3aba541d205df62dcc4990bb89b0ee5316dfc6a72b576",
    "rebuilt-project.json": "1bb8849028e72ea9eb76ffdfd52b2a376f68b1baa81130cf6d6f10919f7f62cb",
    "qwiic-twist-R1-deterministic-1.json": "d87c71cf915191fe4d42ca745fe485f428eec859bc8304d02eda921849adacf5",
}
MM_PER_MIL = Decimal("0.0254")


def row(name, status, detail, **evidence):
    return {"id": "qwiic-" + name, "status": status, "detail": detail, "evidence": evidence}


def read_receipts():
    loaded = []
    for name, expected in RECEIPTS.items():
        payload = (OBSERVED / name).read_bytes().replace(b"\r\n", b"\n")
        if digest(payload) != expected:
            raise ValueError(f"Frozen evidence has changed: {name}")
        loaded.append(json.loads(payload))
    return loaded


def source_mil(value):
    # In EAGLE, dimensional polygon/wire attributes are in mm. DRC parameters
    # contain their own unit (notably '6mil' and '0.3mm' in this input).
    if value.endswith("mil"):
        return Decimal(value[:-3])
    return Decimal(value.removesuffix("mm")) / MM_PER_MIL


def same_mil(one, two):
    return isclose(float(one), float(two), rel_tol=0, abs_tol=0.000001)


def anchors_match(wires, target):
    anchors = target["anchors"]
    rat = target["rat"]
    if (len(anchors) != 2 or len({a["id"] for a in anchors}) != 2 or rat["net"] != TARGET
            or {a["id"] for a in anchors} != {rat["startId"], rat["endId"]}):
        return False
    matched = set()
    for anchor in anchors:
        native = [*anchor["a"], *anchor["b"]]
        reverse = [*anchor["b"], *anchor["a"]]
        end = rat["start"] if anchor["id"] == rat["startId"] else rat["end"]
        if (anchor["net"] != TARGET or anchor["layer"] != 1
                or not any(same_mil(pt[0], end["x"]) and same_mil(pt[1], end["y"]) for pt in (anchor["a"], anchor["b"]))):
            return False
        candidates = []
        for index, w in enumerate(wires):
            points = [source_mil(w.attrib[k]) for k in ("x1", "y1", "x2", "y2")]
            if (w.get("layer") == "1" and not w.get("curve") and same_mil(source_mil(w.attrib["width"]), anchor["widthMil"])
                    and any(all(same_mil(x, y) for x, y in zip(points, other)) for other in (native, reverse))):
                candidates.append(index)
        if len(candidates) != 1:
            return False
        matched.add(candidates[0])
    return len(matched) == 2


def gnd_pours(observation):
    return {p["layer"]: p for p in observation["pours"] if p["net"] == "GND"}


def qwiic_checks(raw_mask, native_preflight):
    """Read pinned receipts and compare their individual fields with source XML."""
    if isinstance(raw_mask, str):
        raw_mask = raw_mask.encode("utf8")
    if not isinstance(raw_mask, bytes) or not isinstance(native_preflight, dict):
        return [row("provenance", "unverified", "需要遮盖 EAGLE 字节和本板的原生导入预检。")]
    native = native_preflight
    if isinstance(native_preflight.get("boards"), list):
        matches = [b for b in native_preflight["boards"] if isinstance(b, dict) and b.get("id") == BOARD]
        native = matches[0] if len(matches) == 1 else {}
    try:
        spacing, rebuilt, r1 = read_receipts()
        frozen = next(b for b in MANIFEST["boards"] if b["id"] == BOARD)
        mask_sha = digest(raw_mask)
        board_id = native.get("masked", {}).get("boardId") if isinstance(native.get("masked"), dict) else None
        ok = (native.get("id") == frozen["id"] == rebuilt["board"] == r1["board"] and native.get("format") == "EAGLE"
              and native.get("sourceSha256") == frozen["sourceSha256"] and native.get("targetNet") == frozen["targetNet"] == spacing["net"]
              and mask_sha == native.get("maskedSha256") == spacing["maskedSha256"] == rebuilt["maskedSha256"] == r1["maskedSha256"]
              and board_id == spacing["boardId"] == rebuilt["source"] == r1["sourceBoardId"]
              and rebuilt["hostVersion"] == spacing["hostVersion"] == r1["bridge"]["host"])
        evidence = {"maskedSha256": mask_sha, "sourceSha256": frozen["sourceSha256"], "upstreamRevision": frozen["revision"],
                    "boardId": board_id, "host": rebuilt["hostVersion"], "observationDirectory": "evaluation/outline-regression/copper-gap",
                    "observations": dict(RECEIPTS), "nativePreflight": "evaluation/holdout-native-import.json"}
        report = [row("provenance", "verified" if ok else "mismatch",
                      "以遮盖字节 SHA、原始源板清单、目标网、PCB UUID 和宿主版本绑定三份冻结回执。", **evidence)]
        if not ok:
            return report
        xml = ElementTree.fromstring(raw_mask).find("./drawing/board")
        report.extend(compare_fields(xml, spacing, rebuilt, r1))
        return report
    except (KeyError, OSError, StopIteration, TypeError, ValueError, ElementTree.ParseError) as exc:
        return [row("provenance", "mismatch" if isinstance(exc, ValueError) else "unverified",
                    "未建立完整取证链。", reason=str(exc))]


def compare_fields(board, spacing, rebuilt, r1):
    target = board.find(f"./signals/signal[@name='{TARGET}']")
    wires = target.findall("wire")
    ground = board.find("./signals/signal[@name='GND']")
    rules = {p.get("name"): p.get("value") for p in board.findall("designrules/param")}
    before, after, reopened = (rebuilt[k] for k in ("copyBefore", "copyAfter", "copyReopened"))
    anchors_ok = all(anchors_match(wires, state["target"]) for state in (before, after, reopened))
    report = [row("target-anchors", "verified" if anchors_ok else "mismatch",
                  "两端原生导线按网、层、两端坐标和宽度逐条与剩余 EAGLE wire 匹配，坐标容差 0.000001 mil。",
                  targetNet=TARGET, sourceWireCount=len(wires), anchors=reopened["target"]["anchors"])]

    width_min = source_mil(rules["msWidth"])
    nominal = {source_mil(w.attrib["width"]) for w in wires}
    track_prefix = ["Physics", "Track", "trackWidth", "form", "data", "1"]
    adapter = r1["adapter"]["ruleTranslation"]
    changes = {c["path"][-1]: c for c in adapter["changes"] if c["path"][:-1] == track_prefix}
    cls = board.find(f"./classes/class[@number='{target.get('class', '0')}']")
    translated = (cls is not None and Decimal(cls.get("width")) == 0 and len(nominal) == 1
                  and adapter["checkedAfterReopen"] is True and set(changes) == {"minValue", "defaultValue"})
    for field, width in (("minValue", width_min), ("defaultValue", next(iter(nominal)))):
        c = changes.get(field, {})
        translated &= c.get("unit") == "mm" and c.get("previous") == 0 and same_mil(source_mil(str(c["value"])), width)
    report.append(row("target-width-translation", "verified" if translated else "mismatch",
                      "该 R1 副本的适配器将导入后的零值恢复到源文件下限及剩余目标铜的统一标称宽度，保存重开回验。",
                      classWidthMm=cls.get("width"), sourceMinMil=float(width_min), targetWidthsMil=sorted(map(float, nominal)),
                      recordedNativeChanges=list(changes.values())))

    source_pours = ground.findall("polygon")
    native_pours = gnd_pours(reopened)
    mapping = {"1": 1, "16": 2}
    frames = [(p, native_pours.get(mapping.get(p.get("layer")))) for p in source_pours]
    frame_ok = (len(frames) == 2 and {p.get("layer") for p in source_pours} == set(mapping)
                and all(n and n["method"] == p.get("pour", "solid") and n["priority"] == int(p.attrib["rank"])
                        and n["preserveSilos"] == (p.get("orphans", "no") == "yes") for p, n in frames))
    report.append(row("ground-frame-fields", "verified" if frame_ok else "mismatch",
                      "核对 GND 两个边框的铜层映射、填充方式、孤岛设置和优先级。这里只比较配置字段。",
                      sourceLayers=[p.get("layer") for p in source_pours], nativeLayers=sorted(native_pours),
                      nativeFrames=[{k: p[k] for k in ("id", "layer", "method", "preserveSilos", "priority")}
                                    for p in native_pours.values()]))
    local = {p.attrib["layer"]: float(source_mil(p.attrib["isolate"])) for p in source_pours}
    matrix = track_to_pour(spacing["rule"], "1")
    cell = Decimal(matrix["clearanceMil"])
    reference = spacing["sourceRule"]
    selection_ok = any(s["name"] == TARGET and s["Safe Spacing"] == reference["reference"] for s in spacing["selection"])
    zone_reads = [s for state in (before, after, reopened) for s in state["spacing"] if s["name"] == reference["ruleKey"]]
    general_ok = (selection_ok and len(zone_reads) == 3
                  and all(s["unit"] == "mm" and source_mil(str(s["valuesByTable"]["1"])) == cell for s in zone_reads))
    spacing_status = "mismatch" if not general_ok else "known-difference" if any(Decimal(str(v)) != cell for v in local.values()) else "verified"
    report.append(row("ground-isolation-config", spacing_status,
                      "两层 EAGLE 异网覆铜局部 isolate 与原生普通 Track↔Copper/Plane Zone 表值分别计算。此项无法确定宿主最终生效间距。",
                      eagleLocalMil=local, sourceWireToWireMil=float(source_mil(rules["mdWireWire"])), nativeGeneral=matrix))

    stages = rebuilt["sourceDirectoryChecks"]
    unchanged = (rebuilt["mode"] == "whole-directory-copy" and rebuilt["saved"] is True
                 and {s["stage"] for s in stages} == {"after-copy", "before-rebuild", "after-rebuild", "after-save-and-close", "final"}
                 and all(s["sha256"] == rebuilt["sourceDirectorySha256"] for s in stages))
    inventory = []
    for observation in (before, after, reopened):
        counts = {layer: len(p["region"]["fills"]) if p["region"] else 0 for layer, p in gnd_pours(observation).items()}
        inventory.append(counts)
    populated = (unchanged and inventory[0] == {1: 0, 2: 0} and inventory[1] == inventory[2]
                 and all(inventory[2].get(layer, 0) > 0 for layer in (1, 2)))
    report.append(row("ground-refill-records", "verified" if populated else "mismatch",
                      "从关联边框的 fills 数组清点重建前、重建后和重开后的记录数，并对照源目录五个阶段的哈希。",
                      sourceDirectorySha256=rebuilt["sourceDirectorySha256"], stages=stages, fillCountsByNativeLayer=inventory))
    first, second = top_ground_signature(after), top_ground_signature(reopened)
    report.append(row("top-fill-path-encoding", "unverified" if not first or not second else "known-difference" if first != second else "verified",
                      "从每条顶层 GND 填充的标志、线宽和路径摘要重算签名。编码有差异时，实际铜边是否等价仍待验证。",
                      rebuiltSha256=first, reopenedSha256=second))
    fills = native_pours[1]["region"]["fills"]
    cmds = Counter()
    for f in fills:
        cmds.update(f["commandCounts"])
    report.append(row("physical-zone-to-target-gap", "unverified",
                      "重开回执保留填充摘要和命令统计，包含曲线和描边。缺少可复算的完整铜边距离，无法证实满足源 isolate。",
                      topFillCommands=dict(cmds), strokedUnfilled=sum(f["fill"] is False and f["width"] > 0 for f in fills),
                      sourceRequiredMil=local["1"]))
    source_pins = sorted((p.get("element"), p.get("pad")) for p in ground.findall("contactref"))
    native_pins = sorted((p["ref"], p["pin"]) for p in reopened["target"]["groundPins"])
    report.append(row("per-pad-thermal-connection", "unverified",
                      "可比较 GND 焊盘归属和宿主全网飞线。逐焊盘的辐条间距、宽度、数量与实际电连接仍无证据。",
                      sourceThermalIsolateMil=float(source_mil(rules["slThermalIsolate"])),
                      sourceViaThermals=rules["slThermalsForVias"], sourceGroundViaCount=len(ground.findall("via")),
                      sourceAndNativeGroundPadsMatch=source_pins == native_pins, groundPinCount=len(native_pins),
                      nativeGroundRatlines=[s["target"]["groundRatlines"] for s in (before, after, reopened)]))
    stages = ("copyBefore", "copyAfter", "copyReopened")
    pins = compare_net_pin_layers(board, "GND", {k: rebuilt[k]["target"].get("groundPins") for k in stages})
    report.append(row("ground-pad-layers", pins.pop("status"),
                      "从 EAGLE 位号、封装和放置面推导各 GND 焊盘所属层，与三个阶段的原生引脚层逐个对照。",
                      **pins, nativeLayerEnum={"1": "TOP", "2": "BOTTOM", "12": "MULTI"},
                      unverifiedFields=["native drill diameter and plating", "pad shape and position",
                                        "per-layer annulus and thermal connection"]))
    return report
