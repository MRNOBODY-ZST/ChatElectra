---
name: diagnose-ratline
description: 在嘉立创 EDA 中只读诊断飞线。适用于核对 KiCad 导入后的内层电源面断连、定位挡路的铜与间距缺口，或判断异网锁铜是否在所有物理铜层上封住端子。
---

# 解释一根飞线的阻碍

实机检查通过官方 LCEDA MCP 调用 `bridgeInfo` 和 `inspectBoard`，绑定用户指定的 session 与 PCB UUID。选中的对象用 `inspectSelection` 找到精确网名。用 `inspectNet` 核对两端焊盘、飞线 ID 和实际已有铜。同网上有多根飞线时，以请求的端子对辨认目标。计算未启用时记录 `ratlineCalculation`。复查已有归档时，可直接读取同版源 PCB、宿主保存的 PCB 和该板的飞线、逐对象 DRC 回执。

## 导入后出现电源飞线

两端同属一个电源网却仍有飞线时，沿每个焊盘的既有扇出核对线段、铜层、过孔层跨度与焊环。将飞线端点 ID 对到 DRC 所指的焊盘和坐标。分别列出源板与宿主在这些内层上的铺铜母区、所属网及实际填充。源板有既有填充时，在环带之间找能避开钻孔、空洞和边界的连续正宽度铜路。只有边框、孔心或局部截图时，将对应路径记为待证。若导入后的线段数量也不同，逐项对照层、宽与端点，再核实缺段附近是否仍有同层焊环、焊盘或重叠端帽接通。

TinyFPGA-BX 的 4.1.128 配对原版可从仓库根目录运行 `python evaluation/tinyfpga_power_plane.py` 复算。知识 MCP 的 `kb_show({id:"holdout.tinyfpga-power-plane"})` 给出两条飞线与源填充走廊的固定出处。`kb_show({id:"holdout.tinyfpga-short-traces"})` 可查同一工程另外三处缺少短段的逐项证据。在其他板上使用其实际几何、层表和版本重新定因。[案例、命令与坐标](../../../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/power-plane/README.md)

## 核查一圈异网锁铜是否封住两端

工程师问“换层能不能出去”“是否继续尝试”，且从实际图元或区域读到可能围住一个端子的异网时，调用工作台 `inspect_locked_enclosure({session, boardId, targetNet, guardNet})`。使用读到的两个精确网名。工具核对整板启用的物理铜层和层数，连续两次读取图元与飞线并对照。适用对象是同网的两个单铜层焊盘、一条活动飞线，以及异网上已锁定的正宽直线组成的简单闭环。

- `unreachable` 时，引用 `ratline`、`terminals` 的内外侧、每层 `witnesses[].blockerIds` 和 `geometrySha256`。所有铜层在同一 XY 边界连续布铜，固定在边界两侧的焊盘与锁铜有严格分离。导线的 XY 投影连续，垂直过孔保持 XY，任一铜层跨过这圈时都将接触异网铜。即使间距下限取零，跨越仍会造成接触。保留源板与已锁铜，按工程师任务结束尝试或回到原板。
- `unknown` 时，返回原始 `reason` 及读到的层或对象。例如一层缺边、各层环线错位、焊盘包围盒的保守外接圆触及锁铜、多个环共用节点、超出边数预算或读取中变板，均需进一步检查。环线投影错开时可能在环间换层。开环若需要定量验证通道宽度，可继续获取该网对的规则、过孔与现有铜的实际边缘。[一内一外的双层实机回执](../../../tests/cases/blocked-channel/verified-enclosure/README.md)

## 核查直连候选的间距

对目标网调用 `inspectNetRules`，取得目标层的线宽、对应对象类别的间距单元、规则键和单位。间距来自网络对或区域例外时需先取得例外值。对异网铜核对该网适用规则。仅有标称规则时说明诊断所采用的假设。按需[查询如何解释这些规则](../lookup-pcb-knowledge/SKILL.md)。

在已绑定 session 的官方 `invoke` 里执行 `return await external.chatElectra.diagnoseConnection(__CLI__.args);`。提供 `boardId, net, layer, widthMil, clearanceMil, limit`。结果只评估单层直线候选。对同一根飞线，保持 `ratlineCursor` 不变，用 `probe.nextCursor` 读取剩余几何。选择下一根时改用顶层 `nextRatlineCursor`，从无几何游标开始。以对象 ID 聚合 `probe.conflicts` 和 `probe.unmodeled`，用 `inspectRegion` 查对象包围盒及锁定状态。

- 有冲突时给出对象 ID、网、层、两端点、`edgeClearanceMil` 和 `shortfallMil`。例如铜边距 −8 mil、要求 6 mil，缺口为 14 mil。负间距意味着铜重叠。只有某一种对象有额外间距时，按对应类别重检。
- `no-conflict-in-checked-primitives` 只覆盖该页已测对象。将已测数量、未建模图元及仍未读取的页列出；单条直线碰撞并不能证明整个区域不可达。
- 用户问到整个走廊时，可用[普通网只读预览](../route-selected-nets/SKILL.md)复核已授权层和窗口。返回 `obstacle-spans-writable-area` 时给出窗口和横断它的膨胀障碍；`no-grid-path` 只适用于本次网格和保守包围盒，`budget-exhausted` 则需说明预算和实际搜索量。

## 遇到覆铜边框

如果未建模对象为 `Pour`，先保留它的 ID、网、层和本次查询框。读 `bridgeInfo().capabilities.regionPourState`；为 `true` 时，在相同 session 和 PCB 上调用 `inspectRegion({boardId,bbox,layers:[layer],includePourState:true,limit:50})`，按返回的 `nextCursor` 翻到末页，保持查询框、层及选项不变。找到该 ID，只有 `detail.kind === 'pour'` 时解读 `detail.link`。遇到 `detail.kind === 'unavailable'` 或旧桥接只给边框摘要时，将关联实铜列为未知。

| `detail.link.state` | 在诊断中记录 |
|---|---|
| `no-linked-region` / `linked-empty` | 前者本次未读到关联区域，后者读到关联区域但子填充列表为空。记录边框 ID 和当前阶段，铜边间距保持未知。 |
| `lookup-unavailable` / `identity-mismatch` | 读取不可用或关联身份不符。核对会话、活动板、父 ID 和层，再查同一对象。 |
| `linked-fills-observed` | 记下子区域 ID、父 ID、层与 `fillCount`。计算间距还需候选铜附近的实际填充轮廓、开窗、描边宽度及适用的 Track ↔ Copper/Plane Zone 间距；先核对网对、区域和源设计的局部例外。 |

分别描述“覆铜边框包含走廊”和“已测得异网实铜侵入走廊”。只有后一项可给出该铜造成的间距缺口。仅要求诊断时停在此次读取；如果任务已包含对隔离副本的重建验证，分别留下重建前、重建后和保存关闭后重开同一副本时的读数，重查父 ID、层、填充及目标网连通，再报告实际能复核的距离。[原生分阶段记录](../../../evaluation/outline-regression/README.md)

对于已有的底层直铜，可用两次制造导出测量整段到指定异网实际铺铜的边距。[复核铺铜间距](../review-pour-clearance/SKILL.md)

返回最小可复核证据。如果工程师还要求改线，再带着层、网、窗口与诊断结果进入规划流程。[接口与分页说明](../../../README.md)
