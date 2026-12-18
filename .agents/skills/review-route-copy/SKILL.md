---
name: review-route-copy
description: 验收嘉立创 EDA 布线副本的连通、DRC 增量、原理图配对、锁定对象与布线风格。可在可见窗口定位新增铜、核对画布前后变化，也可解释 PCB 副本为何少报网表错误。
---

# 验收一份布线副本

## 这个 Skill 做什么

布线写在源板的**副本**上。这个 Skill 回答：这份副本能不能收？

验收分六项。先读[通用布线风格](../pcb-routing-style/SKILL.md)，确定普通网和专项网络各自的比较范围。各项结论独立。

| 项 | 回答的问题 | 本文哪一节 |
|---|---|---|
| A 写入范围 | 原生布线器除了目标网，还动了别的吗 | [A](#a-原生求解副本保存前检查写入范围) |
| B DRC 增量 | 相对源板，新增了哪些违规，消失了哪些 | [B](#b-drc-增量) |
| C 连通与工程意图 | 铜真的从正确的焊盘连到了目标焊盘吗 | [C](#c-连通与工程意图) |
| D 原理图关系 | 副本还和原理图配对吗，网表一致吗 | [D](#d-pcb-与原理图的关系) |
| E 可见复核 | 用户想在窗口里看到改动 | [E](#e-在可见窗口里复核) |
| F 布线风格 | 是否有可避免的绕路或换层，主干、斜段和转角是否合理 | [F](#f-布线风格与实际几何) |

## 开始前：绑定身份

从用户任务和写入回执里取：源板 UUID、副本 UUID、目标网与端子、允许修改的层和区域。

读板前先调 `bridgeInfo`、`inspectBoard` 绑定 session 和板身份。核对授权写集、基线和当前版本。**激活副本后，后续读取都用副本的 UUID。**

源板在改线之后又被编辑过时，用当时留存的原板证据，并说明差异。

## A. 原生求解副本：保存前检查写入范围

用于宿主自动布线器（`routeCopy`）的结果。按顺序做四步。

**1. 在源板还是活动页时取基线**

明确 session、源 PCB、网络、允许的信号层和本次布线的 `routeRequestId`，调工作台：

```text
capture_native_route_baseline({session, boardId: 源PCB, routeRequestId, nets, layers})
```

记下 `baselineId`。基线绑定源板原生设计摘要、工程、原活动标签和当时工程里的 PCB 清单。

**2. 求解**

```text
routeCopy({boardId: 源PCB, requestId: routeRequestId, nets, layers})
```

- 两步用**相同的网和层**。要让宿主自己选层时，两步都省略 `layers`。
- 按 `jobId` 查 `routeStatus`。求解中可以 `cancelRoute`。
- 重试复用同一个 `requestId`。

**3. 作业完成后审查**

等作业明确 completed，且结果副本仍是活动 PCB，调：

```text
review_native_route_copy({session, boardId: 副本PCB, jobId, baselineId})
```

工具会临时激活已打开的原板标签核对全板，再回到结果标签。**用户切到第三个标签时停止。**

读结果：

- `audit.counts`、`audit.groups`：新增、修改、删除的数量，以及各网、各类型是否在授权内。
- 图元详情分页：`offset` 从 0 开始，`limit` 1 到 100，`hasMore` 为真时用同一组输入取下一页。

| 判定 | 含义 |
|---|---|
| 在范围内 | 只新增了指定网的直线、圆弧和普通贯通孔。贯通孔要求整套实际铜层都在授权内 |
| 超出范围 | 编辑或删除了已有原生对象、新增了异网对象、新增对象超出指定层 |
| `unknown` | 缺完整记录、源板有变化、作业与输入不匹配、旧标签读不到 |

**4. 保存**

只在用户要求保留、且 `status=in-scope`、`evidenceTiming=before-host-save` 时：

```text
save_reviewed_native_route_copy({session, boardId: 副本PCB, jobId, baselineId, reviewId, requestId})
```

`reviewId` 是刚读到的；`requestId` 是**这次保存独立的**一个，重试时复用。它在同一次宿主调用里重新比较两个 PCB 的完整记录，通过才保存并回读。写回执在**原源板 UUID** 下查询。

遇到 `out-of-scope`、`unknown`、`outcome-unknown`：报告具体证据和宿主的保存状态，不要保存。

注意：直接调低层 `saveRouteCopy` 只有作业和焦点检查，没有写集核验。已经由旧入口保存的作业，工作台会报告 `after-host-save`。[三个工程工具及适用范围](../../../companion/README.md#原生路由保存前的写集检查)

通过写集检查之后，仍要做下面的 B、C、D。

### 单网作业因新增异网直线被拒绝时

复用同一个 `review_native_route_copy` 查询，加 `inspectTargetLine:true`。

| 字段 | 内容 |
|---|---|
| `targetLine.line` | 唯一新增目标直线的 SDK 端点和线宽 |
| `sourceAnchors`、`anchorTips` | 原板实际的锚线 |
| `endpointOffsetsMil`、`widthDeltaMil` | 逐端偏移和宽度差 |

结论：`same-anchor-geometry`（与原板端点匹配）、`different-anchor-geometry`（有差异）、`unknown`（取证不完整）。

原副本仍受整板写集判定约束。要重新规划时回到源板，显式核对规则和异网铜，通过现有规划入口建立独立的候选和基线。

## B. DRC 增量

从仓库根目录运行。第一条在**源板是活动页**时运行；第二条在**已保存并重新打开的副本**上运行。快照写到指定的新文件。脚本连接官方 LCEDA stdio MCP。

```powershell
$audit = '.agents/skills/review-route-copy/scripts/drc-snapshot.mjs'
node $audit capture --session '<session>' --board '<source-uuid>' --out './before.json'
node $audit capture --session '<session>' --board '<copy-uuid>'   --out './after.json'
node $audit compare --before './before.json' --after './after.json'
```

手头已有同一基线的快照时可以直接 `compare`。工程接入器装在别的目录时，用 ChatElectra 安装根下脚本的绝对路径，输出路径指向当前 PCB 工程。

读比较结果：

- 比较保留同类违规的重复次数，按规则、类型、图层、对象、位置和间距识别新增与消失。**两板违规总数相同，也可能是少了一处、多了另一处短路**，所以要看明细。
- `no-new-drc`：只说明相对这份基线没有新增。同时报告 `remaining`。
- `inconclusive`：核对失败项、快照时间、版本和工程身份。
- 对象 ID 被改写会妨碍对应。把成对出现的“新增/消失”交给现场确认。

**离线审查原生试次**：收到 `run_native.py` 新版生成的单网试次目录时运行 `python evaluation/review_native_route_delta.py <试次JSON>`。它校验同目录 `runs.json` 的文件摘要，把副本里的新增目标线、其他新增、已有记录修改、删除分开计数，并把新增的 Track DRC 关联到本次实际线段。老回执只有 `changedOtherTypes` 时只能报告差异类型，要归到某个网需要那一次源板和副本的原生记录。[逐段定位额外顶层 GND 与新增 DRC](../../../evaluation/rule-regression/qwiic-native-scope/README.md)

## C. 连通与工程意图

### 目标网

对每个目标网调 `inspectNet`，**几何页和飞线页分别翻完**，检查 `ratlineCalculation`。

- 按物理层和铜形核对路径：从正确的焊盘连到目标焊盘。合并或拆分的共线段按几何覆盖比较。
- 多层板要考虑过孔的跨层范围和铜区回填。缺这些数据时指出哪一段连通尚待复核。
- 宿主可能暂时留着旧飞线。保存状态看回执的 `saved`。重开前先处理工程师未保存的编辑。

### 全板飞线

说“还剩几条飞线”时写明是**目标网**还是**全板**。`inspectNet` 只覆盖该网。

要验收全板：在源板和副本上分别用 `eda.pcb_Document.getRatlines({limit,cursor})` 翻完所有页，比较非目标网的名称、两端图元和坐标。

### 多个地脚共用内层铜

1. 从原理图逐脚列出位号、脚号、网络和器件 UID。
2. 在保存的 PCB 上逐个确认：焊盘实际铜形和层、支线两端、过孔上下层范围、内层铜环。
3. 确认这些铜环落在同一块连通铜区。

负片、孔、开槽、挖空或缺失的回填数据会改变结论。报告能追到的最后一个接触面，以及还缺的几何。

四层接口案例 B 的三个重开 PCB 可以用 `evaluation/check_bank_ground.py` 复核 J23、J24 的四条地回路；检查器支持的实心矩形和封装范围列在案例里。[B 的可重放命令与逐脚证据](../../../tests/cases/eco-4l/bank/README.md#从发布包逐脚复核-gnd)

### 保护对象

核对源板和副本的非目标铜、锁线、焊盘和器件有没有变化。

## D. PCB 与原理图的关系

### 配对状态

B 节的 `capture` 命令在 DRC 开始前和末页读完后各读一次活动 PCB、Physical Board、原理图和图页（已装 0.5.1 扩展即可）。离线 `compare` 通过 Python 3.11+ 复用项目的双向配对核验器。

可用 `CHATELECTRA_PYTHON` 指定解释器路径。未指定时先用 `python`，找不到这个命令才尝试 `python3`。若返回 `schematic-context-verifier-unavailable`，保留配对状态为未知，修复解释器后用相同快照重跑。

`schematicContext.source` 和 `.copy` 分别是两块板的状态：

| 状态 | 含义 |
|---|---|
| `paired` | 与原理图配对。同时列出原理图 UUID 和页 UUID。两端都是 `paired` 时再看 `comparison` 是否为同一原理图、同一组图页 |
| `detached` | 工程内 Physical Board 关联表和该 PCB 的父属性都显示它已游离。**副本可能因此少检查一项原理图网表** |
| `unknown` | 旧快照、读取失败、关系不完整，或 DRC 期间发生了变更 |

把写入回执里的源板、副本 UUID 与快照一一核对。

### 为什么副本少报了网表错误

从配对的源板到游离的副本，消失的 `Import Changes / Netlist Error` 算**上下文差异**，不能算布线修好的。

- 即使 PCB DRC 没有新增，也要报告检查范围和 `importChanges`。
- 默认 `netlistConsistency` 为 `unverified`。要判定网表一致仍需逐脚核验。
- 实例：Key-Gle 从 14 项降到 11 项，其中两项与修复的底层断口相符，一项是原理图检查上下文变化造成的，不能归功于布线。[实板记录](../../../evaluation/native-holdout/direct-gap.md)

### 用了 `copyScope=board-with-schematic` 之后

对照回执和独立重开的工程树，逐页核对各自的父原理图、页 UUID、图形记录和网表。

导入单个 PCB 时宿主可能生成一张带图框的模板页。页网表的 `components` 为空时，写明模板页归属、零电气器件和上游原理图的导入情况。没拿到上游原理图时，原理图电气保真度标为未知。DRC 里的 `Import Changes` 按实际增减单列。

### 逐脚核对网表一致

从**同一源工程**分别读原理图和源 PCB 的 JLCEDA 网表，按器件 Unique ID、位号、料号、封装、脚号和网络比对。

- 4.1.128 里要遍历 `components[uniqueId].pinInfoMap[pinNumber]`。
- 打开多个 PCB 后官方接口有时返回多份结果，先核对每份结果对应的签名。最终仍要绑定活动 PCB UUID，直接从每个封装的物理焊盘读网。
- 保存重开后的独立副本可能没有同板原理图。只看到副本 DRC 里 `Import Changes` 消失时，报告源板的原始违规和独立逐脚核对的结果。
- 有配套原理图时，另收集 `sch_Drc.check(true,false,true)` 的全部错误和警告。

[44 器件、88 端点的实机案例](../../../tests/cases/eco-4l/bank/README.md)

### 另有上游原理图、符号库和 PCB 时

先固定同一修订。按端子集合比较源网表和焊盘归网，同一逻辑脚映射到多个物理焊盘的逐项保留。

回到宿主时，身份、脚号和归网分别取证。不同器件可能有完全相同的物理焊盘编号组合，单凭组合不能唯一确定位号。报出已定位和仍有歧义的数量，并注明原理图是否真的导入了当前工程。[TinyFPGA 同版源文件与宿主记录](../../../evaluation/rule-regression/tinyfpga-electrical/README.md)

### 已有真实配对工程回执时

同时复核 PCB 和原理图两端的 JLCEDA 逐脚网表、原生焊盘和两侧 DRC。

- 跨副本比较原理图 DRC：先核实每条诊断所属的真实页 UUID（复制后的页有新 UUID），再比较规则、引脚、图元和其他属性。
- 对照冻结的原版铜：记录冷重开的坐标、线宽精度和实测偏差。

TinyFPGA 的 LED 夹具有 44 个共同 UID、224 个逻辑脚、231 个物理焊盘，运行 `python -B evaluation/review_tinyfpga_electrical_route.py` 可重放。[真实原理图随 Board 复制的 LED 断口](../../../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/led-route/README.md)

## E. 在可见窗口里复核

用户想在 EDA 里看到改动时：

1. 工作台 `list_visible_eda_sessions({})`，对照工程路径和标题选会话。
2. 读该会话的 `bridgeInfo()`。接口里有 `listProjectBoards` 和 `openProjectBoard` 时，从工程清单取 `projectId` 和副本的 PCB UUID，传这两个值打开该 PCB。已装旧桥时，在当前工程树里打开写回执指定的 PCB。
3. 用 `inspectBoard` 核对活动板的 UUID。Board 节点名和子 PCB 标签名可能不同，以 UUID 为准。
4. 从写回执取本次新增图元的 ID，用 `locateObject({boardId,id,scaleRatio})` 定位（当前版本支持时）。保留视口边界和画布截图。
5. 区域缩放成功但截图范围没变时，核对实际图像，报告观察到的范围。可以在同一比例下回到同一参考点，比较画布像素、原选区、焦点和设计摘要。

验收补线时分别记录：源板和已保存副本的板号、目标飞线、完整 DRC、多出的目标铜、保护对象差异，并写明重开的是**标签**还是**编辑器进程**。

已有的实测记录：

- 已装 0.6.1 的 TinyFPGA 可见工程：重开副本 PCB 标签后新增 1 段 LED 铜，飞线 1 变 0，全板 DRC 21 变 19。`python docs/evidence/visible-led/verify.py` 可离线重放。知识卡 `holdout.tinyfpga-visible-led`。[可见配对补线与前后截图](../../../docs/evidence/visible-led/README.md)
- 真实锁线夹具的导航回执来自临时私有命名空间的 0.7.0 包，机器当时装的是 0.6.1。那次只检查了导航和画布，设计摘要相同。知识卡 `locked-guard.visible-navigation`。[可见导航回执](../../../docs/evidence/visible-navigation-070.json)

## F. 布线风格与实际几何

对同版导出运行[绕行和过孔复核](../pcb-routing-style/references/route-audit.md)。按相同网名、规则和预算比较原板与副本，指出哪些支路可缩短、哪些孔需要重排邻线才有替代走法、哪些属于保护或未判定范围。区分试算值和重开后实际回读，单独核对重铺铜后的参考平面。

在保存重开的副本上按[几何复核步骤](../pcb-routing-style/SKILL.md)统计实际铜线。整板按所有网络分类，局部改线比较同一组目标网。优先定位长斜线、非标准角度和折返，结合焊盘、锁定对象及邻网通道判断能否缩短。没有完整图元时说明缺口，不能把零飞线或零 DRC 当作风格检查结果。

## 回报

写明：

1. 源板和副本的身份（UUID、是否保存、重开的是标签还是进程）。
2. 目标端子，最终的层、线宽、长度。
3. 飞线数，说明是目标网还是全板。
4. 受保护对象的具体变化。
5. DRC 的新增项和残留项。
6. 原理图配对状态和 `netlistConsistency`。
7. 布线几何的比较范围、参考值、最长斜段及所在网、长斜段数、非标准角度数与保留理由。
8. 没覆盖到的工程约束。

已留存的报告可以直接离线审查。缺少独立回读时，明确引用的是哪一项已有证据。保护对象或宿主版本的依据可以[查知识库](../lookup-pcb-knowledge/SKILL.md)。[单网实机验收样例](../../../tests/cases/locked-guard/README.md)
