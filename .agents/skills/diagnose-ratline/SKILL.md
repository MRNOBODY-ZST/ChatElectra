---
name: diagnose-ratline
description: 在嘉立创 EDA 中只读诊断一根飞线为什么不能直连，定位挡路的铜、量化间距缺口，并解释预算耗尽、模型缺失和区域封堵的区别。适用于断连调查或对失败规划的解释。
---

# 解释一根飞线的阻碍

通过官方 LCEDA MCP 调用 `bridgeInfo` 和 `inspectBoard`，绑定用户指定的 session 与 PCB UUID。选中的对象用 `inspectSelection` 找到精确网名。用 `inspectNet` 核对两端焊盘、飞线 ID 和实际已有铜。同网上有多根飞线时，以请求的端子对辨认目标。计算未启用时记录 `ratlineCalculation`；飞线暂为零时需结合实际铜判断开路。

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
