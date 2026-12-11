---
name: route-selected-nets
description: 在嘉立创 EDA 专业版为指定普通双焊盘网规划避障走线，补接同层等宽导线断口，诊断目标层的线宽或间距歧义，比较两至三网共享通道的网序，或按旧线清单替换改位支线。适用于已确定端点用途、网络和范围的预览与副本写入。
---

# 在指定区域规划普通信号

项目服务 `chatelectra_workbench` 提供可直接发现的 `preview_routes`、`apply_route_copy`、`inspect_route_net`。传入 `session, boardId, nets, layer, bounds`；`bounds` 为 mil 的 `{left,bottom,right,top}`。预览后，若工程师要求写副本，沿用同一组字段并附 `baselineId, requestId`。该服务调用下文同一套 CLI 及嘉立创官方 MCP，结果可以交给后续独立验收。

单网改版需要保留原理图归属时，在预览、写入两步都传 `copyScope: "board-with-schematic"`（CLI 为 `--copy-scope board-with-schematic`）。这会在同一工程复制 Board、PCB 和原理图。检查回执中的 `sourcePair`、`copyPair`、独立图页 ID 及保存状态，再在重开后对照网表与完整 DRC。默认 `pcb-only` 单独复制 PCB，多网写入也采用这一范围。范围变更需要重新预览；旧插件缺少 `schematicBoardCopy` 时先升级。

## 确定目标

从用户指定窗口或工程确认 session。通过官方 LCEDA MCP 调用 `external.chatElectra.bridgeInfo()`、`inspectBoard`。后续操作同时绑定 session 和返回的 PCB UUID。命令从含有 `extension/scripts/plan-selected-net.mjs` 的 ChatElectra 仓库根目录运行，源码路径与 EDA 工程路径可以不同。

确认精确网名、连接端点、允许写入的层和矩形。对于“选中的网”，先取 `inspectSelection` 并核对真实网名。用工程上下文、端点功能和 `inspectNetRules` 核对普通信号的适用范围。自动寻找绕障新线要求一对受支持的表贴端点。补接已有铜线时，可沿用相同的单网预览命令；当前网络应只有一根飞线，其两端都位于所选层两条等宽直铜的端点，且该宽度满足本层明示的最小和最大值。此模式只预览水平、垂直或 45° 的单段直连，回执中 `connectionMode` 为 `trace-end-gap`，`ruleSources.widthRangeMil` 给出核过的上下限。遇复杂多端拓扑、差分、时钟、受控阻抗或长度匹配时指出专项约束和所缺证据。需要查型号指导、规则来源或实测样例时，[检索本地知识库](../lookup-pcb-knowledge/SKILL.md)。仅询问为什么没连上时按[飞线诊断](../diagnose-ratline/SKILL.md)定位阻碍。

## 取得只读候选

下面以 PowerShell 参数数组示意。填入实际值，范围顺序为左、下、右、上，使用 PCB 原生坐标和 mil。矩形限定本次可写空间；层 ID 从当前 PCB 的已启用信号层读取。

```powershell
$routeArgs = @('--session', '<session>', '--board', '<pcb-uuid>', '--net', '<网名>', '--layer', '<层ID>', '--bounds', '<left>,<bottom>,<right>,<top>')
node extension/scripts/plan-selected-net.mjs @routeArgs
```

从 JSON 读取状态。遇到 `planned`，向用户或后续步骤交付网名、层、线宽、起终点、转折点、长度、基线标识，以及实际使用的规则与障碍。若用户要求先看方案，本次工作到此结束。

- `blocked` 表示在给定几何模型、窗口和搜索条件下未找到路径。报告卡住的位置或已返回的障碍证据。
- `budget-exhausted` 表示本轮搜索预算用尽。记录粒度与搜索上限；需细化或增加预算时使用 `--grid-mil`、`--max-states` 重新预览。
- `unsupported` 表示当前板况、规则或输入超出这版的建模范围。保留原因，转向指定对象的只读检查。

宽度或间距歧义回执中的 `ruleIssue.field` 指向触发拒绝的字段。`track.anchorWidthMil` 需用 `observed` 中的实际线宽及该层允许范围比较；`spacing.tables` 给出表键、状态和缺少的对象间距；`assignments` 可见网络与网类的规则引用。报告网名、层、字段和已知数值。旧版本仅返回 `ambiguous-width-or-spacing` 时，要定位具体单元需再读取同一板的 `inspectNetRules`。

遇 `track.rows`，在目标网的完整 `track.rows` 中逐项核对层号、min/default/max、`nativeStatus` 与有效铜层，并检查区域类型。ESP32-PoE Rev D 的底层断口曾实测为两条 6 mil 线端、默认 Track 只列层 1、整板有两个禁布线区域。将缺行、标称间距和局部禁布线分别记录，引用[实际回执](../../../evaluation/rule-regression/esp32-poe-r1-target/README.md)。

在 4.1.128 的两层信号板上，如果底层断口沿用两端的实际宽度、目标网直接引用默认 Track 且仅有已校准的单行，查看 `ruleSources.widthRegionCheck`。它并列记录原生区域、层、禁止类型及到候选的包围盒间距下界。类型 5 禁布线，7 禁覆铜。仍须核对局部实际铜和整板异网规则。ESP32-PoE 的冻结预览通过这一步后停在底层 GND 的 37 个填充片段。[七组 DRC 对照](../../../evaluation/rule-regression/esp32-poe-r1-target/calibration.md) · [冻结预览](../../../evaluation/rule-regression/esp32-poe-r1-calibrated/README.md)

当制造图包含多个异网铺铜且没有逐区域网名属性时，报告候选到已核实的网名并集的区间，同时报告 `nominalRuleReview`。ESP32-PoE 的底层 `/ESP_EN` 拟布线到 GND、Earth 与 Net-(C2-Pad2) 并集约 17 mil，规则适用性因区域和空引用仍为 `unknown`。在知识 MCP 中调用 `kb_show({id:"holdout.esp32-poe-gap-pour-clearance"})` 可取两个锚点、净距上下界与规则原文。[两份制造图及离线复算](../../../evaluation/rule-regression/esp32-poe-r1-calibrated/manufacturing/README.md)

在多网板上，查看 `ruleSources.netScan` 的总网数、页数和已覆盖异网数。全板有 32 至 256 网、每网恰有一项直接赋值、没有网对或区域例外时，工作台可合并完全相同的规则分配。回执 `strategy: identical-direct-assignments` 给出实际调用规则解析的代表数 `inspectedRepresentatives`。具有更严间距的异网仍逐名列出。遇网类、区域规则或未知分配结构会逐网查询。全板超过 256 网或本次扫描超过 45 秒会报告预算耗尽。缩小布线窗口无法减少需要核对的全板网名。

直线断口遇到贴近端点的既有线时，`directGapClearedLines` 记录按中心线与两段实际宽度核过净距的图元数和最多 32 个 ID。用 `inspectRegion` 回查线段两端、线宽和同层归属。临界相切、SDK 线形与包围盒不一致、弧线或焊盘仍接受保守的障碍检查。`courtyardGraphics` 单独记录从当前板原生图层读回名称与类型、且确认归属封装的无网占位外框。其他板的同编号自定义层需要重新取证。[TinyFPGA-BX 的原始对象与图层](../../../evaluation/rule-regression/tinyfpga-net-rule-scan.md)

遇到 `unsupported-board-outline`，核对原生板边能否构成受支持的单一闭合轮廓。成功预览的 `boardOutline` 中，`kind` 记录轮廓分类，`edgeClearanceMil` 记录板边间距规则，`edgeBoxes` 记录保守避让框的数量。报告边界问题时区分物理板边和同层 `Pour` 的覆铜边框。

遇到 `unmodeled-region-geometry`，把回执的 `queryBbox`、端点、实际线宽和间距随对象 ID 一起记录。优先看 `objects` 的类型与 `cause`。当 `objectCount` 超过返回的对象数时，保持原规划所用的 `queryBbox`，对全层 `inspectRegion` 继续分页，按实际对象的层和类型核对。旧回执若只有 `objectIds`，从该次实际 `inspectRegion` 调用的参数还原窗口。缺少调用记录时，在同板同条件重取预览；分别记录用户指定窗口、直连诊断窗口与规划器读取窗口。

底层等宽直线断口穿过异网铺铜区时，直接用 `preview_routes`。在 LCEDA Pro 4.1.128，符合条件的单网候选会带 `bottomGapPour`。从 `pourNets`、`lowerNm`、`upperNm` 和 `thresholdNm` 报告这条候选到当前铺铜并集的净距和本板门限。附近旋转矩形焊盘的独立下界在 `registeredPads[].clearanceLowerNm`，使用本板的线到焊盘间距。两类间距可能不同。需要复算铺铜数据时，把 `captureId`、`designSha256`、锚线 ID、板号和同一组铺铜网传给 [`preview_gap_pour_clearance`](../review-pour-clearance/SKILL.md)。

若仍返回 `unsupported`，先看 `pourReviewFailure`、`objects` 和 `requiredEvidence`。对 `Pour`，`frameBboxRelation` 表明边框与查询框的位置关系，`pour.link.state` 表明宿主能否读到关联填充。旧版本或 `pour-detail-unavailable` 按[飞线诊断](../diagnose-ratline/SKILL.md)补查。沿用常规写入口要求的 `planned` 状态与有效 `baselineId`。

若当前任务在副本上重建了覆铜，保存并重开该副本后再绑定其 UUID，重查目标铜、飞线和填充，然后以重开状态重新预览。分别标明源板、重建后与重开后实际取证的状态。Qwiic 和 BMP280 的历史读数可在 `holdout-v2` 范围[查原始出处](../lookup-pcb-knowledge/SKILL.md)；当前设计仍使用自己的板级与局部规则。

以上退出均保留已有铜。放宽窗口、换层、移动器件或拆除锁线会改变任务范围，根据工程师指定的新范围重新规划。

## 两至三条普通网共享通道

仅在这些网各有一根待连飞线、尚无本网络铜、共用一层和窗口时比较网序。对每条网重复传一个 `--net`。脚本在内存中预留候选铜，枚举两条网的 2 种或三条网的 6 种顺序，每个顺序使用相同的状态预算。

```powershell
$groupArgs = @('--session','<session>', '--board','<pcb-uuid>', '--net','<网一>', '--net','<网二>', '--layer','<层ID>', '--bounds','<left>,<bottom>,<right>,<top>')
node extension/scripts/multi-net.mjs @groupArgs
```

按 `orders` 比较每个顺序的完成网数、总长、转角和失败网；优先完成整组，再在同等完成数中选长度和转角更小的方案。`winner.routes` 给出实际候选点。报告 `partial` 时列明哪条还没走通。只有整组 `planned` 返回基线，且工程师需要落铜，才在相同输入上加 `--apply --baseline '<baselineId>' --request-id '<requestId>'`。这一步要求 `bridgeInfo.tools` 中有 `routePathsCopy`；使用其返回的同一个副本逐网验收。

## 应用并独立回验

用户已经要求在副本完成该网时，直接沿用同一次预览的输入、`baselineId` 和候选。先在源板记录该网焊盘、飞线、受保护几何和完整 DRC 明细。为这次写入生成一个稳定的 `requestId`，保存它与 session、源板 UUID、基线的关联。

```powershell
node extension/scripts/plan-selected-net.mjs @routeArgs --apply --baseline '<baselineId>' --request-id '<requestId>'
```

如改变了网格、预算或其他规划输入，先取得新预览。基线漂移时回读源板。超时、部分执行或回执不明确时，先核对会话、副本 ID 和已有铜。同一插件激活期间重试，需要让源板重新成为活动页，再复用原基线、规划参数和 requestId。更换 session 或重新加载扩展后，先核对工程树中已有的副本。

单网成功回执应有 `copyId`、`geometryVerified`、`protectedRecordsVerified` 和 `saved`。用[副本验收 Skill](../review-route-copy/SKILL.md)获取源板和保存重开的副本 DRC 快照，核对实际铜连通、飞线、已有违规与新增项、源板和锁定对象。报告源板和副本 UUID、网名以及仍待核验的工程约束。

## 器件移位后的旧支线

用布局副本的 UUID 读取移动后两端焊盘中心、本网络原铜 ID 和锁定状态。在工程师授权的支线范围内拟定新路径，检查异网铜、端子、层和规则。仅当本网络现有铜由指名的同层未锁直线构成时，才能使用 `previewEcoRoute({boardId,paths})`，每项含 `net,layer,widthMil,points,removeIds`。该预览支持 1 至 8 条普通双端网，核对的旧线 ID 必须与实际可置换集合一致。需要直接改线时，带这次预览的 `previewId` 和可重试的 `requestId` 调用 `applyEcoRouteCopy`；预览阶段已返回确定的移除数和新增段数。按 `copyId` 回读各网和保护铜，核对实际新增 DRC、平面和原有差分对。非直线本网络分支、多端网络或差分/等长约束需单独建模。[四层接口的两个实机变体](../../../tests/cases/eco-4l/README.md)
