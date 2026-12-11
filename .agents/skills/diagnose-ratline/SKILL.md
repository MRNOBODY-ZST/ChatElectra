---
name: diagnose-ratline
description: 在嘉立创 EDA 中只读诊断飞线。适用于核对 KiCad 导入后的内层电源面断连、定位挡路的铜与间距缺口，或判断异网锁铜是否在所有物理铜层上封住端子。
---

# 诊断一根飞线为什么连不上

## 这个 Skill 做什么

飞线表示两个本该连通的点之间没有铜。这个 Skill 找出原因并给出可复核的证据。全程只读，不改板。

按问题选一节：

| 用户的问题 | 用哪一节 |
|---|---|
| “这两个焊盘之间为什么过不去，谁挡着” | [B 直连候选的间距](#b-直连候选被谁挡住) |
| “导入之后电源网多了飞线” | [C 导入后的电源飞线](#c-导入后出现电源飞线) |
| “被一圈锁住的铜围住了，换层能出去吗” | [D 锁铜围栏](#d-一圈异网锁铜是否封住了端子) |
| 挡路的是覆铜边框 | [E 覆铜边框](#e-挡路的是覆铜边框) |

用户还要求改线时，带着层、网、窗口和诊断结果进入 [route-selected-nets](../route-selected-nets/SKILL.md)。

## A. 先确认是哪一根飞线

1. 通过官方 LCEDA MCP 调 `bridgeInfo` 和 `inspectBoard`，绑定用户指定的 session 和 PCB UUID。
2. 用户说“选中的”时，用 `inspectSelection` 找到精确网名。
3. 用 `inspectNet` 核对两端焊盘、飞线 ID 和已有的铜。
4. 同一网上有多根飞线时，按用户说的端子对辨认目标。
5. 飞线计算没启用时，记录 `ratlineCalculation`。

复查已有归档时，可以直接读同版的源 PCB、宿主保存的 PCB，以及那块板的飞线和逐对象 DRC 回执。

## B. 直连候选被谁挡住

**1. 取规则**

对目标网调 `inspectNetRules`，取目标层的线宽、对应对象类别的间距单元、规则键和单位。

- 间距来自网络对或区域例外时，先取到例外值。
- 对异网铜，核对那个网适用的规则。
- 只有标称规则时，说明诊断采用的假设。

规则怎么解释可以[查知识库](../lookup-pcb-knowledge/SKILL.md)。

**2. 调诊断**

在已绑定 session 的官方 `invoke` 里执行：

```javascript
return await external.chatElectra.diagnoseConnection(__CLI__.args);
```

参数：`boardId, net, layer, widthMil, clearanceMil, limit`。

**它只评估单层、一条直线的候选。**

**3. 翻页**

| 要做什么 | 怎么翻 |
|---|---|
| 读同一根飞线的剩余几何 | 保持 `ratlineCursor` 不变，用 `probe.nextCursor` |
| 换下一根飞线 | 用顶层的 `nextRatlineCursor`，几何游标从空开始 |

按对象 ID 聚合 `probe.conflicts` 和 `probe.unmodeled`，用 `inspectRegion` 查这些对象的包围盒和锁定状态。

**4. 读结果**

| 结果 | 怎么报 |
|---|---|
| 有冲突 | 给出对象 ID、网、层、两端点、`edgeClearanceMil` 和 `shortfallMil`。例：铜边距 −8 mil、要求 6 mil，缺口 14 mil。**负的间距表示铜重叠**。只有某一类对象有额外间距时，按那个类别重检 |
| `no-conflict-in-checked-primitives` | 只覆盖**这一页已测的对象**。列出已测数量、未建模的图元、还没读的页 |

**一条直线撞上障碍，不能证明整个区域走不通。** 用户问的是整条走廊时，用 [route-selected-nets](../route-selected-nets/SKILL.md) 的只读预览在已授权的层和窗口里复核：

| 预览返回 | 含义 |
|---|---|
| `obstacle-spans-writable-area` | 给出窗口和横断它的膨胀障碍 |
| `no-grid-path` | 只对本次网格和保守包围盒成立 |
| `budget-exhausted` | 说明预算和实际搜索量 |

## C. 导入后出现电源飞线

现象：两端同属一个电源网，仍然有飞线。常见于 KiCad 导入后内层电源面断开。

逐项核对：

1. 沿每个焊盘的既有扇出，核对线段、铜层、过孔的层跨度和焊环。
2. 把飞线端点 ID 对到 DRC 所指的焊盘和坐标。
3. 分别列出**源板**和**宿主**在这些内层上的铺铜母区、所属网和实际填充。
4. 源板有既有填充时，在环带之间找一条能避开钻孔、空洞和边界的**连续正宽度铜路**。
5. 导入后线段数量不同时，逐项对照层、宽和端点，再核实缺段附近是否仍有同层焊环、焊盘或重叠端帽接通。

只有边框、孔心或局部截图时，把对应路径记为**待证**，不要下结论。

TinyFPGA-BX 的实测：

- 4.1.128 配对原版从仓库根目录运行 `python evaluation/tinyfpga_power_plane.py` 复算。
- `kb_show({id:"holdout.tinyfpga-power-plane"})`：两条飞线和源填充走廊的固定出处。
- `kb_show({id:"holdout.tinyfpga-short-traces"})`：同一工程另外三处缺短段的逐项证据。

在别的板上要用那块板的实际几何、层表和版本重新定因。[案例、命令与坐标](../../../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/power-plane/README.md)

## D. 一圈异网锁铜是否封住了端子

工程师问“换层能不能出去”“还要不要继续试”，并且从实际图元或区域读到一个可能围住端子的异网时，调工作台：

```text
inspect_locked_enclosure({session, boardId, targetNet, guardNet})
```

用读到的两个**精确网名**。

工具做的事：核对整板启用的物理铜层和层数，连续两次读取图元和飞线并对照。

适用对象：同网的两个单铜层焊盘、一条活动飞线，以及异网上已锁定的正宽直线组成的简单闭环。

| 结果 | 含义 | 怎么报 |
|---|---|---|
| `unreachable` | 所有铜层都在同一 XY 边界上连续布铜，两个焊盘分别固定在边界内外，与锁铜严格分离 | 引用 `ratline`、`terminals` 的内外侧、每层的 `witnesses[].blockerIds` 和 `geometrySha256`。保留源板和已锁铜，按工程师的任务结束尝试或回到原板 |
| `unknown` | 证明不成立或没读全 | 返回原始 `reason` 和读到的层或对象，继续检查 |

`unreachable` 为什么成立：导线的 XY 投影是连续的，垂直过孔不改变 XY，所以任何铜层上跨过这圈都会碰到异网铜。**即使间距下限取零，跨越仍然造成接触。**

`unknown` 的常见原因：某一层缺一条边、各层环线错位、焊盘包围盒的保守外接圆碰到锁铜、多个环共用节点、超出边数预算、读取过程中板子变了。

- 环线投影错开时，可能可以在环之间换层。
- 开环要定量验证通道宽度时，继续取该网对的规则、过孔和现有铜的实际边缘。

[一内一外的双层实机回执](../../../tests/cases/blocked-channel/verified-enclosure/README.md)

## E. 挡路的是覆铜边框

未建模对象是 `Pour` 时：

1. 保留它的 ID、网、层和本次查询框。
2. 读 `bridgeInfo().capabilities.regionPourState`。
3. 为 `true` 时，在相同 session 和 PCB 上调：

   ```text
   inspectRegion({boardId, bbox, layers:[layer], includePourState:true, limit:50})
   ```

   按 `nextCursor` 翻到末页，**查询框、层和选项保持不变**。
4. 找到那个 ID。只有 `detail.kind === 'pour'` 时才解读 `detail.link`。

`detail.kind === 'unavailable'`，或旧桥接只给边框摘要时，把关联的实铜列为**未知**。

| `detail.link.state` | 在诊断里记录 |
|---|---|
| `no-linked-region` | 本次没读到关联区域。记录边框 ID 和当前阶段，铜边间距保持未知 |
| `linked-empty` | 读到了关联区域，但子填充列表为空。同上 |
| `lookup-unavailable` | 读取不可用。核对会话、活动板、父 ID 和层，再查同一对象 |
| `identity-mismatch` | 关联身份不符。同上 |
| `linked-fills-observed` | 记下子区域 ID、父 ID、层和 `fillCount`。要算间距还需要：候选铜附近的实际填充轮廓、开窗、描边宽度，以及适用的 Track ↔ Copper/Plane Zone 间距。先核对网对、区域和源设计的局部例外 |

**两句话要分开说：**

- “覆铜边框包含这条走廊”。这不能给出间距缺口。
- “已测得异网实铜侵入走廊”。只有这一句才能给出该铜造成的缺口。

只要求诊断时，停在这次读取。任务已经包含在隔离副本上重建验证时，分别留下**重建前、重建后、保存关闭后重开同一副本**三次的读数，重查父 ID、层、填充和目标网连通，再报告实际能复核的距离。[原生分阶段记录](../../../evaluation/outline-regression/README.md)

已有的底层直铜到指定异网实际铺铜的边距，可以用两次制造导出来测。[review-pour-clearance](../review-pour-clearance/SKILL.md)

## 回报

给出**最小可复核证据**：

1. session、PCB UUID、网名、飞线 ID 和两端。
2. 用的规则（线宽、间距、来源），以及哪些是假设。
3. 挡路对象的 ID、网、层、位置、间距和缺口。
4. 没测到的部分：未建模的图元、没读的页、未知的实铜。
5. 结论的适用范围：单条直线、单层、本次窗口。

[接口与分页说明](../../../README.md)
