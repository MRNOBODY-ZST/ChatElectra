"""Concise human-readable view of the same route_audit JSON evidence."""

from collections import Counter

LABELS = {
    "protected-net": "专项保护",
    "role-unconfirmed": "用途待确认",
    "pour-connected": "涉及铺铜",
    "locked": "锁定",
    "unpaired-or-branched": "单孔或复杂分支",
    "incomplete-model": "几何不完整",
    "missing-pad-pair": "缺少成对焊盘",
    "disconnected-explicit-copper": "显式铜不连通",
    "closed-loop": "闭环",
    "mixed-width": "线宽变化",
    "ambiguous-cut": "拆线后连接不确定",
    "below-threshold": "未达节省门槛",
    "no-shorter-found": "未找到更短同层走法",
    "budget-exhausted": "搜索预算不足",
    "shorter-candidate": "存在同层候选",
    "two-via-candidate": "存在双孔捷径",
    "no-bridge-found": "未找到双孔捷径",
    "single-layer-candidate": "有同层替代",
    "conditional-candidate": "需联动改线",
    "no-single-layer-found": "未找到同层替代",
    "offset-via-contact": "孔心与线端偏移",
    "project": "原位回层",
    "reroute": "同层重走",
    "with-placement": "器件改位",
    "with-neighbor": "联动重排",
}


def code(s):
    safe = str(s).replace("\n", " ").replace("\r", " ").replace("|", "／").replace(chr(96), "ˋ")
    return chr(96) + safe + chr(96)


def counts(values):
    return "，".join(f"{LABELS.get(k, k)} {v}" for k, v in sorted(values.items())) or "无"


def markdown(report):
    board, totals, settings = report["board"], report["totals"], report["settings"]
    lines = [
        "# PCB 绕行与过孔复核",
        "",
        f"{code(board['pcb'])} · SHA-256 {code(board['sha256'])}",
        "",
        (
            f"报告范围含 {totals['nets']} 网、{totals['lines']} 条直线、{totals['vias']} 颗过孔。"
            f"搜索步长 {settings['gridMil']:g} mil，窗口向外扩展 {settings['marginMil']:g} mil，"
            f"每次最多搜索 {settings['maxStates']} 个状态，每支路最多比较 {settings['maxAttachments']} 个接入组合。"
            f"同层节省参考值 {settings['minSavingMm']:g} mm，"
            f"长斜线复核参考值 {settings['longMm']:g} mm。"
        ),
        "",
        f"- 支路 {counts(totals['branchStatus'])}",
        f"- 过孔 {counts(totals['viaStatus'])}",
    ]
    for key, label in (
        ("signalNets", "指定普通信号"),
        ("specialNets", "指定专项保护"),
        ("neighborNets", "允许联动的邻网"),
    ):
        if settings[key]:
            lines.append(f"- {label} " + "、".join(map(code, settings[key])))
    if board["rulesMil"]:
        rules = board["rulesMil"]
        lines.append(
            f"- 间距筛查下限（mil）　线间 {rules['track']:g}，焊盘与孔 {rules['other']:g}，板边 {rules['edge']:g}"
        )
    if settings["bridgeMil"]:
        size = settings["bridgeMil"]
        lines.append(
            f"- 双孔对照 {size['drill']:g}/{size['outer']:g} mil，{counts(totals['bridgeStatus'])}"
        )
    lines.extend(["", "仅为独立的离线几何候选。节省量不可叠加，未重铺铜、验证回流或运行宿主 DRC。"])
    if board["unmodeled"]:
        lines.extend(["", "**模型不完整，已停止搜索。** " + ", ".join(map(code, board["unmodeled"]))])
    if not settings["signalNets"]:
        lines.extend(["", "尚未指定普通信号网。核对用途后用 " + code("--signal-net") + " 启用搜索。"])
    table = []
    notes = []
    for n in report["networks"]:
        name = code(n["net"])
        if n["guard"]:
            notes.append(f"- {name} {LABELS[n['guard']]}，{n['viaCount']} 孔")
            continue
        status = Counter()
        for b in n["branches"]:
            status[b["status"]] += 1
            options = []
            if "candidate" in b:
                c = b["candidate"]
                options.append(("同层改接" if c["topology"] == "other-tap" else "同层", c, [c]))
                if "shortCorners" in c:
                    s = c["shortCorners"]
                    options.append(("短转角对照", s, [s]))
            if "candidate" in b.get("bridge", {}):
                c = b["bridge"]["candidate"]
                options.append(("双孔改接" if c["topology"] == "other-tap" else "双孔跨层", c, c["routes"]))
            for kind, c, routes in options:
                longest = max(r["longestDiagonalMm"] for r in routes)
                before = b["lengthMm"]
                delta = c.get("bottomDeltaMm", -c["savedMm"] if b["layer"] == 2 else 0)
                table.append(
                    f"| {name} | {code(', '.join(b['ids']))} | {kind} | "
                    f"{before:.3f} → {c['lengthMm']:.3f} | {-c['savedMm']:+.3f} | "
                    f"{c.get('viaDelta', 0):+d} | {delta:+.3f} | {longest:.3f} |"
                )
        notes.append(f"- {name} {n['totalMm']:.3f} mm，{n['viaCount']} 孔，{counts(status)}")
        for pair in n["viaPairs"]:
            keys = code(", ".join(pair["viaIds"]))
            hits = pair.get("projection", {}).get("blockers", [])
            why = "，原位回层受阻于 " + "、".join(code(h["id"]) for h in hits) if hits else ""
            notes.append(
                f"  - {keys} 跨层段 {pair['excursion']['lengthMm']:.3f} mm，{LABELS[pair['status']]}{why}"
            )
            short_options = {
                t["optionIndex"]
                for t in pair.get("localTrials", [])
                if t.get("style") == "short-corners" and "optionIndex" in t
            }
            for index, a in enumerate(pair["alternatives"]):
                change = a["changes"]
                label = LABELS[a["kind"]]
                if "pose" in a:
                    pose = a["pose"]
                    label += f" {code(pose['ref'])} ({pose['dx']:g}, {pose['dy']:g}) mil，{pose['angle']}°"
                if len(change) > 1:
                    label += " " + code(change[1]["net"])
                if index in short_options:
                    label += "（短转角）"
                before = sum(c["beforeMm"] for c in change)
                after = sum(c["route"]["lengthMm"] for c in change)
                longest = max(c["route"]["longestDiagonalMm"] for c in change)
                table.append(
                    f"| {name} | {keys} | {label} | {before:.3f} → {after:.3f} | "
                    f"{a['deltaMm']:+.3f} | {a['viaDelta']:+d} | {a['bottomDeltaMm']:+.3f} | {longest:.3f} |"
                )
    if table:
        lines.extend(
            [
                "",
                "## 候选比较",
                "",
                "长度单位为 mm。联动方案计入两网变化，最长斜段只看新走线。",
                "",
                "| 网 | 原线或孔 | 走法 | 涉及走线 | 总长变化 | 孔数变化 | 底层变化 | 最长斜段 |",
                "|---|---|---|---:|---:|---:|---:|---:|",
                *table,
            ]
        )
    lines.extend(["", "## 各网检查范围", "", *notes])
    return "\n".join(lines)
