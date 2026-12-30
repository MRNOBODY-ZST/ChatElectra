---
name: diagnose-ratline
description: 只读定位嘉立创 EDA 飞线的阻挡对象和间距缺口，检查 KiCad 导入后内层电源断连或全层异网锁铜围栏。
---

# 诊断一根飞线为什么连不上

## A. 先确认是哪一根飞线

全程只读。用官方 LCEDA MCP 的 `bridgeInfo`、`inspectBoard` 绑定 session 和 PCB UUID，选中网用 `inspectSelection` 取精确网名。`inspectNet` 按焊盘对、飞线 ID 和已有铜识别目标。记录 `ratlineCalculation`，未启用时不能据空列表判定已连。归档诊断须使用同版源板、宿主板、飞线与逐对象 DRC 回执。

## B. 直连候选被谁挡住

1. `inspectNetRules` 取目标层线宽、对象间距单元、键和单位。核异网规则、网对与区域例外，缺项标明假设。[规则来源](../lookup-pcb-knowledge/SKILL.md)
2. 在绑定会话内执行 `return await external.chatElectra.diagnoseConnection(__CLI__.args);`，参数 `boardId,net,layer,widthMil,clearanceMil,limit`。仅评估**单层一条直线**。
3. 同一根飞线固定 `ratlineCursor`，按 `probe.nextCursor` 读完几何，换飞线用顶层 `nextRatlineCursor` 并清空几何游标。按 ID 汇总 `probe.conflicts` 与 `probe.unmodeled`，用 `inspectRegion` 核包围盒和锁定状态。
4. 报冲突对象、网、层、端点、`edgeClearanceMil` 和 `shortfallMil`，净距为负表示重叠。`no-conflict-in-checked-primitives` 只覆盖本页已测对象，列未读页及未建模项。

单线受阻不能证明整条走廊无解。用[只读避障预览](../route-selected-nets/SKILL.md)复核授权层和窗口。`obstacle-spans-writable-area` 给出膨胀障碍，`no-grid-path` 限当前网格及保守包围盒，`budget-exhausted` 报预算和搜索量。

电源或地飞线沿[各层实际出口](../design-power-supply/references/return-paths.md#重铺后查三件事)列出断开的全部负载。整网已通仍可查局部绕行。

## C. 导入后出现电源飞线

- 将端点 ID 对到 DRC 焊盘与坐标。沿扇出查每段铜、过孔跨度和焊环。若导入后少段，对比层、宽、端点，核实同层焊盘、焊环或重叠端帽能否补足铜路。
- 逐层比较源板与宿主的母区、网名和实际填充。焊环间须找到绕开钻孔、空洞和边界的连续正宽铜路。仅有边框、孔心或局部截图时记待证。
- [TinyFPGA-BX 案例](../../../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/power-plane/README.md)可运行 `python evaluation/tinyfpga_power_plane.py`，原始证据见 `kb_show` 的 `holdout.tinyfpga-power-plane` 和 `holdout.tinyfpga-short-traces`。其他板需重新取证。

## D. 一圈异网锁铜是否封住了端子

确认两个同网单铜层焊盘、一条活动飞线和已锁定正宽异网直线简单环后，调用 `inspect_locked_enclosure({session,boardId,targetNet,guardNet})`。两个网名都来自实际图元。

- `unreachable` 要求两次读取一致，所有物理铜层在相同 XY 边界上连续封闭，端子分别在内外且严格分离。垂直过孔不改变 XY，跨环必触铜。报 `ratline`、`terminals`、逐层 `witnesses[].blockerIds` 和 `geometrySha256`，保留锁铜。[双层实测](../../../tests/cases/blocked-channel/verified-enclosure/README.md)
- `unknown` 保留 `reason` 和已核对象。缺边、环错位、共享节点、保守端子包络相交、超预算或板子变化均可能使证明失效。查开口处实际铜、可换层空间与过孔及网对间距。

## E. 挡路的是覆铜边框

保留 `Pour` 的 ID、网、层和窗口。若 `bridgeInfo().capabilities.regionPourState` 可用，在原板调用 `inspectRegion({boardId,bbox,layers:[layer],includePourState:true,limit:50})`，保持窗口、层和选项按 `nextCursor` 翻完。仅对匹配 ID 且 `detail.kind === 'pour'` 的记录解读 `detail.link`。

- `no-linked-region`、`linked-empty`、旧版仅有边框或 `detail.kind === 'unavailable'` 时，实际净距未知。`lookup-unavailable`、`identity-mismatch` 先复核会话、板、层与父 ID。
- `linked-fills-observed` 记子区、父 ID、层及 `fillCount`。区分边框包围与实铜侵入。量距须有附近填充轮廓、开窗、描边宽度和适用的 Track ↔ Copper/Plane Zone 规则。底层直铜可用[两份 Gerber 复核](../review-pour-clearance/SKILL.md)。

只读任务到此结束。若另获授权在隔离副本上重建，保留重建前后及保存重开后的父 ID、层、填充和连通证据。[分阶段记录](../../../evaluation/outline-regression/README.md)
