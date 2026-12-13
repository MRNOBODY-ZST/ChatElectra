---
name: route-selected-nets
description: 在嘉立创 EDA 专业版为指定普通双焊盘网规划避障走线，补接同层等宽导线断口，诊断目标层的线宽或间距歧义，比较两至三网共享通道的网序，或按旧线清单替换改位支线。适用于已确定端点用途、网络和范围的预览与副本写入。
---

# 为指定的普通信号网规划并布线

## 这个 Skill 做什么

给一条（或两三条）普通信号网，在你指定的**层**和**矩形窗口**里找一条避开障碍的走线。分两步：

1. **预览**（只读）：返回候选路径、线宽、长度、用到的规则和障碍。
2. **写副本**（可选）：把候选落到源板的一份**副本**上并保存。源板不动。

## 什么时候不要用

| 情况 | 去哪里 |
|---|---|
| 差分对、时钟、受控阻抗、等长匹配 | 本 Skill 不支持。指出专项约束和所缺证据，不要硬布 |
| 多于两个焊盘的复杂拓扑 | 不支持，同上 |
| 只想知道“为什么没连上、谁挡住了” | [diagnose-ratline](../diagnose-ratline/SKILL.md) |
| 网上已有旧铜，器件移位后要换掉旧线 | [replace-eco-traces](../replace-eco-traces/SKILL.md)，或本文最后一节 |
| 让宿主自动布线器求解 | 项目约定里的 `routeCopy` 流程，验收见 [review-route-copy](../review-route-copy/SKILL.md) |
| 用户没说清网、层或区域 | 先问清楚，不要替用户挑 |

## 第 1 步：确认五样输入

缺哪样就问用户。

| 输入 | 怎么得到 |
|---|---|
| `session` | 用户指定的窗口。工作台 `list_visible_eda_sessions({})` 可列出 |
| `boardId`（PCB UUID） | 官方 LCEDA MCP 调 `external.chatElectra.bridgeInfo()` 和 `inspectBoard` |
| 精确网名 | 用户给的。说“选中的网”时用 `inspectSelection` 读真实网名 |
| `layer`（层 ID） | 从当前 PCB 已启用的信号层里选，用户授权的那一层 |
| `bounds`（mil 矩形） | `{left,bottom,right,top}`，PCB 原生坐标。**这是本次允许写入的范围** |

再核对这条网是不是“普通信号”：结合工程上下文、端点功能和 `inspectNetRules` 的结果判断。网名叫 LED 但实际送时钟的，按时钟处理。需要查型号指导或规则来源时用 [lookup-pcb-knowledge](../lookup-pcb-knowledge/SKILL.md)。

后续每次调用都同时带 `session` 和 `boardId`。

## 第 2 步：预览

### 普通走线尽量横平竖直

在满足电气和制造约束的前提下，主线段优先水平或垂直，相邻同向走线尽量平行。转弯用短 45° 斜段过渡，采用圆弧时尽量缩小转弯半径。相邻转角尽量保持一致。预览时检查长斜线能否缩短，避免为对齐而增加折返、碎线或过孔。

高速、高频和射频网络不套用上述外观偏好。优先保证信号完整性，按阻抗、参考面与回流连续性、耦合和时延要求选择路径及转角，保留必要的斜段或大半径圆弧。

### 先比较焊盘出线方向

普通焊盘先试从中心沿水平或垂直方向出线，在靠近目标时用 45° 转向。再比较从焊盘斜出的方案。先核对间距、线宽、回流和可焊性。在同样满足约束时，优先选占用通道窄、拐点少、总长短的路径。若斜出能避开邻焊盘或明显缩短路径，保留斜出。复查相邻网络还有没有通过空间。

例如 L0 的 H1.1 到 SW1.1，先沿 H1.1 中心线向下，再转向按键供电干线。向板边斜出后又折回会多占一条侧边通道。多焊盘供电网按分支检查，不能交给双焊盘求解器整网处理。

两种等价入口，任选其一。

**工作台工具**（`chatelectra_workbench`）：

```text
preview_routes({session, boardId, nets, layer, bounds})
```

**命令行**（从含 `extension/scripts/plan-selected-net.mjs` 的 ChatElectra 仓库根目录运行；仓库路径和 EDA 工程路径可以不同）：

```powershell
$routeArgs = @('--session', '<session>', '--board', '<pcb-uuid>', '--net', '<网名>', '--layer', '<层ID>', '--bounds', '<left>,<bottom>,<right>,<top>')
node extension/scripts/plan-selected-net.mjs @routeArgs
```

工作台的 `inspect_route_net` 可以单独读一条网的端点、飞线和已有铜。

### 两种连接模式

预览会自动判断，结果在回执的 `connectionMode` 里。

| 模式 | 适用条件 | 结果 |
|---|---|---|
| 绕障新线 | 网上是一对受支持的表贴焊盘，还没有铜 | 多段避障路径 |
| `trace-end-gap`（补断口） | 网上只有一根飞线，两端都落在所选层两条**等宽直铜**的端点，宽度满足本层明示的最小和最大值 | 一段水平、垂直或 45° 的直线。`ruleSources.widthRangeMil` 是核过的宽度上下限 |

### 读预览状态

| 状态 | 含义 | 你该做什么 |
|---|---|---|
| `planned` | 找到候选 | 交付网名、层、线宽、起终点、转折点、长度、`baselineId`，以及实际用到的规则和障碍。用户只要预览时到此结束 |
| `blocked` | 在这个几何模型、窗口和搜索条件下没找到路 | 报告卡住的位置和返回的障碍证据 |
| `budget-exhausted` | 搜索预算用完 | 报告网格粒度和搜索上限。要细化或加预算时用 `--grid-mil`、`--max-states` 重新预览 |
| `unsupported` | 板况、规则或输入超出这版能建模的范围 | 保留原因，转去做指定对象的只读检查。见下一步 |

这些退出都不动已有铜。**放宽窗口、换层、移动器件、拆锁线都会改变任务范围**，要工程师指定新范围后重新规划，不要自己放宽。

## 第 3 步：预览没通过时怎么定位

按回执里出现的字段对号入座。

### 线宽或间距歧义（`ruleIssue`）

`ruleIssue.field` 指向触发拒绝的字段。

| `ruleIssue.field` | 怎么查 |
|---|---|
| `track.anchorWidthMil` | 用 `observed` 里的实际线宽和该层允许范围比较 |
| `spacing.tables` | 它给出表键、状态和缺少的对象间距 |
| `assignments` | 看网络与网类的规则引用 |
| `track.rows` | 在目标网完整的 `track.rows` 里逐项核对层号、min/default/max、`nativeStatus` 和有效铜层，并检查区域类型 |

报告网名、层、字段和已知数值。旧版本只返回 `ambiguous-width-or-spacing` 时，再读同一板的 `inspectNetRules` 定位具体单元。

`track.rows` 的实例：ESP32-PoE Rev D 的底层断口实测为两条 6 mil 线端，默认 Track 只列了层 1，整板有两个禁布线区域。缺行、标称间距、局部禁布线要分开记录。[实际回执](../../../evaluation/rule-regression/esp32-poe-r1-target/README.md)

### 底层断口沿用线端宽度（`ruleSources.widthRegionCheck`）

出现条件：4.1.128、两层信号板、底层断口沿用两端实际宽度、目标网直接引用默认 Track 且只有已校准的单行。

它并列记录原生区域、层、禁止类型和到候选的包围盒间距下界。**类型 5 是禁布线，类型 7 是禁覆铜。** 仍然要核对局部实际铜和整板异网规则。ESP32-PoE 的冻结预览过了这一步后停在底层 GND 的 37 个填充片段。[七组 DRC 对照](../../../evaluation/rule-regression/esp32-poe-r1-target/calibration.md) · [冻结预览](../../../evaluation/rule-regression/esp32-poe-r1-calibrated/README.md)

### 多个异网铺铜没有逐区域网名（`nominalRuleReview`）

报告候选到已核实网名**并集**的间距区间，同时报告 `nominalRuleReview`。实例：ESP32-PoE 底层 `/ESP_EN` 拟布线到 GND、Earth 与 Net-(C2-Pad2) 并集约 17 mil，规则适用性因区域和空引用仍为 `unknown`。知识库 `kb_show({id:"holdout.esp32-poe-gap-pour-clearance"})` 有两个锚点、净距上下界和规则原文。[两份制造图及离线复算](../../../evaluation/rule-regression/esp32-poe-r1-calibrated/manufacturing/README.md)

### 多网板的全板规则扫描（`ruleSources.netScan`）

它给出总网数、页数和已覆盖的异网数。

- 全板 32 到 256 网、每网恰有一项直接赋值、没有网对或区域例外时，工作台会合并完全相同的规则分配。回执 `strategy: identical-direct-assignments`，`inspectedRepresentatives` 是实际解析规则的代表数。间距更严的异网仍逐名列出。
- 有网类、区域规则或未知分配结构时逐网查询。
- 全板超过 256 网，或本次扫描超过 45 秒，报告预算耗尽。
- **缩小布线窗口不能减少要核对的全板网名。**

### 直线断口贴着既有线（`directGapClearedLines`）

它记录按中心线和两段实际宽度核过净距的图元数，以及最多 32 个 ID。用 `inspectRegion` 回查这些线段的两端、线宽和同层归属。临界相切、SDK 线形与包围盒不一致、弧线、焊盘仍按保守障碍处理。

`courtyardGraphics` 单独记录从当前板原生图层读回名称与类型、且确认归属封装的无网占位外框。别的板上同编号的自定义层要重新取证。[TinyFPGA-BX 的原始对象与图层](../../../evaluation/rule-regression/tinyfpga-net-rule-scan.md)

### 板框（`unsupported-board-outline`、`boardOutline`）

`unsupported-board-outline`：核对原生板边能否构成受支持的单一闭合轮廓。

成功预览的 `boardOutline` 里：`kind` 是轮廓分类，`edgeClearanceMil` 是板边间距规则，`edgeBoxes` 是保守避让框的数量。报告边界问题时把**物理板边**和同层 `Pour` 的**覆铜边框**分开说。

### 区域里有没建模的几何（`unmodeled-region-geometry`）

把回执的 `queryBbox`、端点、实际线宽和间距连同对象 ID 一起记录。优先看 `objects` 的类型和 `cause`。

- `objectCount` 大于返回的对象数时：保持原规划用的 `queryBbox`，对全层 `inspectRegion` 继续分页，按实际对象的层和类型核对。
- 旧回执只有 `objectIds` 时：从那次实际 `inspectRegion` 调用的参数还原窗口。没有调用记录就在同板同条件重取预览。
- 分开记录三个窗口：用户指定的窗口、直连诊断的窗口、规划器读取的窗口。

### 底层断口穿过异网铺铜（`bottomGapPour`）

底层等宽直线断口穿过异网铺铜区时，直接用 `preview_routes`。在 LCEDA Pro 4.1.128，符合条件的单网候选带 `bottomGapPour`。

- 从 `pourNets`、`lowerNm`、`upperNm`、`thresholdNm` 报告候选到当前铺铜并集的净距和本板门限。
- 附近旋转矩形焊盘的独立下界在 `registeredPads[].clearanceLowerNm`，用本板的线到焊盘间距。这两类间距可能不同。
- 要复算铺铜数据时，把 `captureId`、`designSha256`、锚线 ID、板号和同一组铺铜网传给 [`preview_gap_pour_clearance`](../review-pour-clearance/SKILL.md)。

仍返回 `unsupported` 时，先看 `pourReviewFailure`、`objects` 和 `requiredEvidence`。对 `Pour`：`frameBboxRelation` 是边框与查询框的位置关系，`pour.link.state` 是宿主能否读到关联填充。旧版本或 `pour-detail-unavailable` 按 [diagnose-ratline](../diagnose-ratline/SKILL.md) 补查。写入仍然要求 `planned` 状态和有效的 `baselineId`。

### 本次任务在副本上重建过覆铜

保存并重开该副本，绑定它的 UUID，重查目标铜、飞线和填充，再以重开后的状态重新预览。分别标明源板、重建后、重开后三个状态各自的取证。Qwiic 和 BMP280 的历史读数在 `holdout-v2` 范围[可查原始出处](../lookup-pcb-knowledge/SKILL.md)；当前设计仍用自己的板级和局部规则。

## 第 4 步：写副本

只在**用户已经要求在副本上完成这条网**、且预览为 `planned` 时做。

1. **先在源板留底**：记录该网的焊盘、飞线、受保护几何和完整 DRC 明细。
2. **生成一个 `requestId`**，保存它与 session、源板 UUID、`baselineId` 的对应关系。重试时复用它。
3. **用与预览完全相同的输入写入**：

   ```text
   apply_route_copy({session, boardId, nets, layer, bounds, baselineId, requestId})
   ```

   ```powershell
   node extension/scripts/plan-selected-net.mjs @routeArgs --apply --baseline '<baselineId>' --request-id '<requestId>'
   ```

4. **读回执**。单网成功回执应有 `copyId`、`geometryVerified`、`protectedRecordsVerified` 和 `saved`。

### 复制范围（`copyScope`）

| 取值 | 复制什么 | 什么时候用 |
|---|---|---|
| `pcb-only`（默认） | 只复制 PCB | 一般情况。多网写入只支持这一种 |
| `board-with-schematic` | 在同一工程复制 Board、PCB 和原理图 | 单网改版需要保留原理图归属时 |

用 `board-with-schematic` 时**预览和写入两步都要传**（命令行是 `--copy-scope board-with-schematic`）。检查回执里的 `sourcePair`、`copyPair`、独立图页 ID 和保存状态，重开后再对照网表和完整 DRC。改了范围要重新预览。旧插件没有 `schematicBoardCopy` 能力时先升级。

### 出问题时

| 情况 | 处理 |
|---|---|
| 改了网格、预算或其他规划输入 | 先取新预览 |
| 基线漂移 | 回读源板 |
| 超时、部分执行、回执不明确 | 先核对会话、副本 ID 和已有铜，**不要直接重发** |
| 同一插件激活期间重试 | 让源板重新成为活动页，复用原基线、规划参数和 `requestId` |
| 换了 session 或重新加载了扩展 | 先核对工程树里是否已经有副本 |

## 第 5 步：验收并回报

用 [review-route-copy](../review-route-copy/SKILL.md) 取源板和**保存重开后**副本的 DRC 快照，核对实际铜连通、飞线、已有违规与新增项、源板和锁定对象。

回报：源板和副本的 UUID、网名、层、线宽、长度、飞线变化、DRC 新增与残留、仍待核验的工程约束。

## 两到三条网共用一条通道

适用条件：这些网**各有一根待连飞线、还没有本网的铜、共用同一层和窗口**。

每条网重复传一个 `--net`。脚本在内存里预留候选铜，枚举 2 条网的 2 种或 3 条网的 6 种先后顺序，每种顺序用相同的状态预算。

```powershell
$groupArgs = @('--session','<session>', '--board','<pcb-uuid>', '--net','<网一>', '--net','<网二>', '--layer','<层ID>', '--bounds','<left>,<bottom>,<right>,<top>')
node extension/scripts/multi-net.mjs @groupArgs
```

读结果：

- `orders`：每种顺序的完成网数、总长、转角和失败网。**先比完成数，同等完成数再比长度和转角。**
- `winner.routes`：实际候选点。
- `partial`：列明哪条还没走通。

只有整组 `planned` 并返回了基线、且工程师要落铜时，才在相同输入上加 `--apply --baseline '<baselineId>' --request-id '<requestId>'`。这一步要求 `bridgeInfo.tools` 里有 `routePathsCopy`。写入后用它返回的同一个副本逐网验收。

## 器件移位后替换旧支线

1. 用**布局副本**的 UUID 读移动后两端焊盘中心、本网原有铜的 ID 和锁定状态。
2. 在工程师授权的支线范围内拟定新路径，检查异网铜、端子、层和规则。
3. 只有本网现有铜全部是**指名的、同层、未锁的直线**时，才能调 `previewEcoRoute({boardId,paths})`。每项含 `net,layer,widthMil,points,removeIds`。支持 1 到 8 条普通双端网，`removeIds` 必须与实际可置换的集合一致。预览返回确定的移除数和新增段数。
4. 要落铜时，带预览的 `previewId` 和可重试的 `requestId` 调 `applyEcoRouteCopy`。
5. 按 `copyId` 回读各网和保护铜，核对实际新增 DRC、平面和原有差分对。

非直线的本网分支、多端网络、差分或等长约束需要单独建模。完整流程见 [replace-eco-traces](../replace-eco-traces/SKILL.md)。[四层接口的两个实机变体](../../../tests/cases/eco-4l/README.md)
