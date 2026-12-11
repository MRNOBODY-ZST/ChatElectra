---
name: review-route-copy
description: 验收嘉立创 EDA 布线副本的连通、DRC 增量、原理图配对与锁定对象。可在可见窗口定位新增铜、核对画布前后变化，也可解释 PCB 副本为何少报网表错误。
---

# 验收布线副本

## 在可见窗口复核刚补的铜

用户希望在 EDA 中看到改动时，通过工作台 `list_visible_eda_sessions({})` 对照工程路径和标题。读取所选会话的 `bridgeInfo()`。若其实际接口包含 `listProjectBoards` 与 `openProjectBoard`，可从工程清单取 `projectId` 和副本的 PCB UUID，传两者打开该 PCB，再用 `inspectBoard` 核对活动板。Board 节点名、子 PCB 标签名可能不同。已安装旧桥时，在当前工程树打开写回执指定的 PCB 再核对 UUID。

从写回执取本次新增图元 ID，用已核对的副本板号定位。若当前版本支持 `locateObject({boardId,id,scaleRatio})`，保留视口边界和当前画布截图；区域缩放成功但截图范围未变化时，核对实际图像并报告观察到的范围。可在同一比例下回到相同参考点，比较画布像素、原选区、焦点与设计摘要。真实锁线夹具的导航回执来自临时私有命名空间的 0.7.0 包，机器当时安装 0.6.1。该次只检查了导航和画布，设计摘要相同。[可见导航回执](../../../docs/evidence/visible-navigation-070.json)

验收补线时，分别记录源板和已保存副本的板号、目标飞线、完整 DRC、多出的目标铜及保护对象差异，并写明重开的是标签还是编辑器进程。已安装 0.6.1 的 TinyFPGA 可见工程中，重开副本 PCB 标签后新增 1 段 LED 铜，飞线由 1 变 0，全板 DRC 由 21 变 19。`python docs/evidence/visible-led/verify.py` 可离线重放；知识卡 `holdout.tinyfpga-visible-led` 收录该次证据，`locked-guard.visible-navigation` 收录另一次定点缩放对照。[可见配对补线与前后截图](../../../docs/evidence/visible-led/README.md)

## 原生求解副本在保存前检查写入范围

1. 明确嘉立创会话、源 PCB、网络、允许的信号层与本次布线 `routeRequestId`。在原板仍活动时调用工作台 `capture_native_route_baseline({session,boardId:源PCB,routeRequestId,nets,layers})`，记录 `baselineId`。基线会绑定源板原生设计摘要、工程、原活动标签和当时工程中的 PCB 清单。
2. 调用官方桥 `routeCopy({boardId:源PCB,requestId:routeRequestId,nets,layers})`，两步使用相同网和层，需让宿主选层时两步均省略 `layers`。按 `jobId` 查 `routeStatus`，求解中可用 `cancelRoute`。原请求重试复用同一 `requestId`。待作业明确完成且结果副本仍为活动 PCB，调用 `review_native_route_copy({session,boardId:副本PCB,jobId,baselineId})`。工具临时激活已打开的原板标签核对全板，再回到结果标签。用户切换到第三个标签时停止。
3. 按 `audit.counts`、`audit.groups` 回报新增、修改、删除，及各网和类型的授权情况。图元详情的 `offset` 从 0 开始，`limit` 为 1 到 100，`hasMore` 为真时用同一组输入取下一页。已有原生对象的编辑或删除、异网新增和超出指定层的新增均超出本次 `keep` 求解范围。模型可识别新增的指定网直线、圆弧和普通贯通孔；贯通孔需要整套实际铜层在授权内。缺少完整记录、源板有变化、作业与输入不匹配或旧标签不可读，均按 `unknown` 处理。
4. 用户要求保留结果，且 `status=in-scope`、`evidenceTiming=before-host-save` 时，使用 `save_reviewed_native_route_copy`，沿用同组 session、副本板号、jobId、baselineId，增加刚读到的 `reviewId` 和此次保存独立的 `requestId`。它在同一次宿主调用内重新比较两个 PCB 的完整记录，核验通过才调用保存并回读。写回执在原源板 UUID 下查询。遇到 `out-of-scope`、`unknown` 或 `outcome-unknown` 时，报告具体证据和宿主保存状态。重试复用本次保存请求 ID。

通过写集检查后，继续按下面的方法验证飞线、DRC、规则和制造输出。直接调用低层 `saveRouteCopy` 只有作业和焦点检查。对已由旧入口保存的作业，工作台会报告 `after-host-save`。[三个工程工具及适用范围](../../../companion/README.md#原生路由保存前的写集检查)

若单网原生作业因新增异网直线被拒绝，复用该 `review_native_route_copy` 查询，传 `inspectTargetLine:true`。从 `targetLine.line` 读唯一新增目标直线的 SDK 端点与线宽；从 `sourceAnchors`、`anchorTips` 读原板实际锚线，用 `endpointOffsetsMil` 与 `widthDeltaMil` 报告逐端偏移和宽差。目标线与原板端点匹配时返回 `same-anchor-geometry`，有差异为 `different-anchor-geometry`，取证不完整返回 `unknown`。原副本仍受整板写集判定约束。若要重新规划，回到源板、显式核对规则和异网铜，再通过现有规划入口建立独立候选和基线。

从用户任务和该次回执取得源板与副本 UUID、目标网与端子、允许修改的层和区域。读原板前取 `bridgeInfo`、`inspectBoard`，绑定 session 和板身份。核对授权写集、基线和当前版本；源板在改线后又被编辑过时，应使用当时留存的原板证据，并说明差异。

## 对同一次检查取全量明细

从仓库根目录运行以下命令。第一条在源板为活动页时运行；第二条在已保存、重新打开的副本上运行。快照写到指定新文件。若手头已有同一基线的快照，可直接比较。该脚本连接官方 LCEDA stdio MCP。

```powershell
$audit = '.agents/skills/review-route-copy/scripts/drc-snapshot.mjs'
node $audit capture --session '<session>' --board '<source-uuid>' --out './before.json'
node $audit capture --session '<session>' --board '<copy-uuid>'   --out './after.json'
node $audit compare --before './before.json' --after './after.json'
```

比较保留同类违规的重复次数，按规则、类型、图层、对象、位置和间距识别新增与消失项。即使两板总数相同，也可能增加了另一处短路。`no-new-drc` 仅描述相对于该基线的 DRC 增量；一并报告 `remaining`。`inconclusive` 时核对失败项、快照时间、版本和工程身份。对象 ID 改写会妨碍对应，将成对的新增/消失结果返回现场确认。

若收到 `run_native.py` 新版生成的单网原生试次目录，可离线运行 `python evaluation/review_native_route_delta.py <试次JSON>`。它校验同目录 `runs.json` 的文件摘要，将副本中新增目标线、其他新增、已有记录修改、删除分开计数，并把新增的 Track DRC 关联到本次实际线段。若老回执只有 `changedOtherTypes`，只能报告差异类型；归属到某个网需这一次源板与副本的原生记录。[逐段定位额外顶层 GND 与新增 DRC](../../../evaluation/rule-regression/qwiic-native-scope/README.md)

## 从落盘铜路核对工程意图

对每个目标网调用 `inspectNet`，分别翻完几何和飞线页，检查 `ratlineCalculation`。按物理层和铜形核对路径从正确焊盘连接到目标焊盘，合并或拆分的共线段按几何覆盖比较。在多层工程中考虑过孔跨层范围和铜区回填，缺少这些数据时指出哪段连通尚待复核。宿主可能暂留旧飞线，保存状态由回执 `saved` 核实，重开前先处理工程师未保存的编辑。

说明“剩余几条飞线”时写明目标网或全板。要验收全板，分别在源板和副本用 `eda.pcb_Document.getRatlines({limit,cursor})` 翻完所有页，比较非目标网的名称、两端图元及坐标。目标网的 `inspectNet` 回读只覆盖该网。

遇到多个地脚共用内层铜时，从原理图逐脚列出位号、脚号、网络与器件 UID。在保存的 PCB 上逐个确认焊盘实际铜形和层、支线两端、过孔上下层范围和内层铜环，再确认铜环落在同一连通铜区。负片、孔、开槽、挖空或缺失的回填数据会改变结论。报告能追到的最后一个接触面，以及尚缺的几何。四层接口案例 B 的三个重开 PCB 可直接用 `evaluation/check_bank_ground.py` 复核 J23、J24 的四条地回路；检查器支持的实心矩形和封装范围列在案例中。[B 的可重放命令与逐脚证据](../../../tests/cases/eco-4l/bank/README.md#从发布包逐脚复核-gnd)

核对源板、副本的非目标铜、锁线、焊盘和器件。激活副本时以其 UUID 绑定后续读取。报告源/副本身份、目标端子、最终层/宽/长、飞线数、受保护对象的具体变化、DRC 残留或新增项，以及未覆盖的工程约束。已留存的报告可直接离线审查；缺少独立回读时，明确引用的是哪项已有证据。有关保护对象或宿主版本的依据可按需 [检索工程知识库](../lookup-pcb-knowledge/SKILL.md)。[单网实机验收样例](../../../tests/cases/locked-guard/README.md)
### 原理图端点与 PCB 副本

需要确认网表一致时，从同一源工程分别读出原理图和源 PCB 的 JLCEDA 网表，再按器件 Unique ID、位号、料号、封装、脚号与网络比对。在 4.1.128 中要遍历 `components[uniqueId].pinInfoMap[pinNumber]`。打开多个 PCB 后，官方接口有时返回多份结果，先核对每份结果对应的签名；最终仍要绑定活动 PCB UUID，直接从每个封装的物理焊盘读网。保存重开后的独立副本可能缺少同板原理图，若只有副本 DRC 中的 `Import Changes` 消失，应报告源板原始违规与独立逐脚核对结果。具备配套原理图时，另收集 `sch_Drc.check(true,false,true)` 的全部错误和警告。[44 器件、88 端点的实机案例](../../../tests/cases/eco-4l/bank/README.md)

## 核验 PCB 与原理图的关系

上面的 `capture` 命令在 DRC 开始前和末页读完后各读取一次活动 PCB、Physical Board、原理图和图页。已装 0.5.1 扩展即可使用。离线 `compare` 命令通过 Python 3.11+ 复用项目的双向配对核验器，`schematicContext.source` 和 `.copy` 分别报告两块板的状态。状态为 `paired` 时还会列出对应原理图 UUID 和页 UUID。工程接入器安装在其他目录时，使用 ChatElectra 安装根下的脚本绝对路径，输出路径指向当前 PCB 工程。

一端为 `detached`，表示工程内的 Physical Board 关联表与该 PCB 的父属性都显示它已游离。此时副本可能少检查一项原理图网表。两端各自为 `paired` 时，继续看 `comparison` 是否为同一原理图及同一组图页。旧快照、读取失败、关系不完整或 DRC 期间变更均保留 `unknown`。两次 DRC 的完整违规差分仍可在 `added`、`removed`、`remaining` 中核对。

把写入回执中的源板和已保存副本 UUID 与快照一一核对。即便 PCB DRC 没有新增，也要报告检查范围和 `importChanges`。从配对源板到游离副本消失的 `Import Changes / Netlist Error` 计作上下文差异。若要判定网表设计一致，仍需逐脚核验，默认 `netlistConsistency` 为 `unverified`。Key-Gle 实例从 14 项降至 11 项，其中两项与修复的底层断口相符，一项因原理图检查上下文变化而不能归功于布线。[实板记录](../../../evaluation/native-holdout/direct-gap.md)

使用 `copyScope=board-with-schematic` 后，对照回执与独立重开的工程树，逐页核对各自的父原理图、页 UUID、图形记录和网表。导入单个 PCB 时宿主可能生成有图框的模板页。若页网表的 `components` 为空，写明模板页归属、零电气器件和上游原理图的导入情况。未取得上游原理图时，将原理图电气保真度标为未知；DRC 中的 `Import Changes` 按实际增减单列。

若另有上游原理图、符号库与 PCB，先固定同一修订。按端子集合比较源网表和焊盘归网，逐项保留同一逻辑脚映射的多个物理焊盘。回到宿主时，身份、脚号和归网分别取证。不同器件可能有完全相同的物理焊盘编号组合，此时单凭组合不能唯一确定位号。报出已定位和仍有歧义的数量，并注明原理图是否实际导入了当前工程。[TinyFPGA 同版源文件与宿主记录](../../../evaluation/rule-regression/tinyfpga-electrical/README.md)

已有真实配对工程回执时，同时复核 PCB 与原理图两端的 JLCEDA 逐脚网表、原生焊盘与两侧 DRC。跨副本比较原理图 DRC 时，先核实每条诊断所属的真实页 UUID，再比较规则、引脚、图元与其他属性；复制后的页有新 UUID。对照冻结原版铜时，记录冷重开坐标/线宽精度与实测偏差。TinyFPGA 的 LED 夹具有 44 个共同 UID、224 个逻辑脚、231 个物理焊盘，可直接运行 `python -B evaluation/review_tinyfpga_electrical_route.py` 重放。[真实原理图随 Board 复制的 LED 断口](../../../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/led-route/README.md)
