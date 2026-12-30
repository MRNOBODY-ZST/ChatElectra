---
name: replace-eco-traces
description: 在嘉立创 EDA 布局副本改位后，按旧线 ID 清单和指定路径替换普通双焊盘网的同层直线。
---

# 按旧线清单替换普通网的已有铜

只处理改位后的布局副本，调用方按[实际端点与障碍](../pcb-routing-style/references/route-checks.md)计算拐点，核全宽路径及受影响的邻线。若只查断线用[飞线诊断](../diagnose-ratline/SKILL.md)，尚无铜用[普通网预览](../route-selected-nets/SKILL.md)。

## 确认替换范围

- `bridgeInfo` 确认 `previewEcoRoute` 和 `applyEcoRouteCopy`，绑定当前布局副本的 session、PCB UUID 和要保留的对象。
- 每批 1–8 条普通双焊盘网，两端均可在选定层接触，本网已有铜全部是该层未锁直线。遇到过孔、锁线、曲线、复杂分支、多端、差分或等长约束时列明对象，转专项建模。
- 用 `inspectNet` 取移位后的焊盘中心和所有旧铜 ID、层、宽。`inspectNetRules` 核网类、线宽及间距，`inspectRegion` 查邻网、局部间距及保护参考面。按[布线风格](../pcb-routing-style/SKILL.md)比较新旧走向、转角与通道占用。

## 从预览到副本

每条路径填 `{net,layer,widthMil,points,removeIds}`。使用精确网名和层 ID，`points` 为 2–129 个绝对 mil 坐标，从实际焊盘中心到另一中心，水平、垂直或 45° 连续。`removeIds` 含 1–98 个旧直线 ID，必须与这版实际可置换、已授权的旧直线集合完全相同。

1. `previewEcoRoute({boardId,paths})` 核网名、删除数与新增段数。仅预览到此为止。
2. 需落铜时调 `applyEcoRouteCopy({boardId,previewId,requestId})`，重试复用 `requestId`。遇 `partial` 或超时先查副本 ID、已删 ID 和实际新增铜，禁止直接重发。
3. 重开返回的 `copyId`，按[副本验收](../review-route-copy/SKILL.md)逐网核对端点、新铜、删除集合、飞线和 DRC。复查板框、安装孔、位号、锁定铜和手布差分线。[四层接口用例](../../../tests/cases/eco-4l/README.md)
