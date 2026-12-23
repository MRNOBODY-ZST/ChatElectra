# 避障预览失败与规则定位

按回执字段查对应小节。坐标和阈值须取当前板，样板读数仅供复算。

## 线宽或间距歧义（`ruleIssue`）

`ruleIssue.field` 指向触发拒绝的字段。

| `ruleIssue.field` | 怎么查 |
|---|---|
| `track.anchorWidthMil` | 用 `observed` 里的实际线宽和该层允许范围比较 |
| `spacing.tables` | 它给出表键、状态和缺少的对象间距 |
| `assignments` | 看网络与网类的规则引用 |
| `track.rows` | 在目标网完整的 `track.rows` 里逐项核对层号、min/default/max、`nativeStatus` 和有效铜层，并检查区域类型 |

报告网名、层、字段和已知数值。旧版本只返回 `ambiguous-width-or-spacing` 时，再读同一板的 `inspectNetRules` 定位具体单元。

`track.rows` 的实例：ESP32-PoE Rev D 的底层断口实测为两条 6 mil 线端，默认 Track 只列了层 1，整板有两个禁布线区域。缺行、标称间距、局部禁布线要分开记录。[实际回执](../../../../evaluation/rule-regression/esp32-poe-r1-target/README.md)

## 底层断口沿用线端宽度（`ruleSources.widthRegionCheck`）

出现条件：4.1.128、两层信号板、底层断口沿用两端实际宽度、目标网直接引用默认 Track 且只有已校准的单行。

它并列记录原生区域、层、禁止类型和到候选的包围盒间距下界。**类型 5 是禁布线，类型 7 是禁覆铜。** 仍然要核对局部实际铜和整板异网规则。ESP32-PoE 的冻结预览过了这一步后停在底层 GND 的 37 个填充片段。[七组 DRC 对照](../../../../evaluation/rule-regression/esp32-poe-r1-target/calibration.md) · [冻结预览](../../../../evaluation/rule-regression/esp32-poe-r1-calibrated/README.md)

## 多个异网铺铜没有逐区域网名（`nominalRuleReview`）

报告候选到已核实网名**并集**的间距区间，同时报告 `nominalRuleReview`。实例：ESP32-PoE 底层 `/ESP_EN` 拟布线到 GND、Earth 与 Net-(C2-Pad2) 并集约 17 mil，规则适用性因区域和空引用仍为 `unknown`。知识库 `kb_show({id:"holdout.esp32-poe-gap-pour-clearance"})` 有两个锚点、净距上下界和规则原文。[两份制造图及离线复算](../../../../evaluation/rule-regression/esp32-poe-r1-calibrated/manufacturing/README.md)

## 多网板的全板规则扫描（`ruleSources.netScan`）

它给出总网数、页数和已覆盖的异网数。

- 全板 32 到 256 网、每网恰有一项直接赋值、没有网对或区域例外时，工作台会合并完全相同的规则分配。回执 `strategy: identical-direct-assignments`，`inspectedRepresentatives` 是实际解析规则的代表数。间距更严的异网仍逐名列出。
- 有网类、区域规则或未知分配结构时逐网查询。
- 全板超过 256 网，或本次扫描超过 45 秒，报告预算耗尽。
- **缩小布线窗口不能减少要核对的全板网名。**

## 直线断口贴着既有线（`directGapClearedLines`）

它记录按中心线和两段实际宽度核过净距的图元数，以及最多 32 个 ID。用 `inspectRegion` 回查这些线段的两端、线宽和同层归属。临界相切、SDK 线形与包围盒不一致、弧线、焊盘仍按保守障碍处理。

`courtyardGraphics` 单独记录从当前板原生图层读回名称与类型、且确认归属封装的无网占位外框。别的板上同编号的自定义层要重新取证。[TinyFPGA-BX 的原始对象与图层](../../../../evaluation/rule-regression/tinyfpga-net-rule-scan.md)

## 板框（`unsupported-board-outline`、`boardOutline`）

`unsupported-board-outline`：核对原生板边能否构成受支持的单一闭合轮廓。

成功预览的 `boardOutline` 里：`kind` 是轮廓分类，`edgeClearanceMil` 是板边间距规则，`edgeBoxes` 是保守避让框的数量。报告边界问题时把**物理板边**和同层 `Pour` 的**覆铜边框**分开说。

## 区域里有没建模的几何（`unmodeled-region-geometry`）

把回执的 `queryBbox`、端点、实际线宽和间距连同对象 ID 一起记录。优先看 `objects` 的类型和 `cause`。

- `objectCount` 大于返回的对象数时：保持原规划用的 `queryBbox`，对全层 `inspectRegion` 继续分页，按实际对象的层和类型核对。
- 旧回执只有 `objectIds` 时：从那次实际 `inspectRegion` 调用的参数还原窗口。没有调用记录就在同板同条件重取预览。
- 分开记录三个窗口：用户指定的窗口、直连诊断的窗口、规划器读取的窗口。

## 底层断口穿过异网铺铜（`bottomGapPour`）

底层等宽直线断口穿过异网铺铜区时，直接用 `preview_routes`。在 LCEDA Pro 4.1.128，符合条件的单网候选带 `bottomGapPour`。

- 从 `pourNets`、`lowerNm`、`upperNm`、`thresholdNm` 报告候选到当前铺铜并集的净距和本板门限。
- 附近旋转矩形焊盘的独立下界在 `registeredPads[].clearanceLowerNm`，用本板的线到焊盘间距。这两类间距可能不同。
- 要复算铺铜数据时，把 `captureId`、`designSha256`、锚线 ID、板号和同一组铺铜网传给 [`preview_gap_pour_clearance`](../../review-pour-clearance/SKILL.md)。

仍返回 `unsupported` 时，先看 `pourReviewFailure`、`objects` 和 `requiredEvidence`。对 `Pour`：`frameBboxRelation` 是边框与查询框的位置关系，`pour.link.state` 是宿主能否读到关联填充。旧版本或 `pour-detail-unavailable` 按 [diagnose-ratline](../../diagnose-ratline/SKILL.md) 补查。写入仍然要求 `planned` 状态和有效的 `baselineId`。

## 本次任务在副本上重建过覆铜

保存并重开该副本，绑定它的 UUID，重查目标铜、飞线和填充，再以重开后的状态重新预览。分别标明源板、重建后、重开后三个状态各自的取证。Qwiic 和 BMP280 的历史读数在 `holdout-v2` 范围[可查原始出处](../../lookup-pcb-knowledge/SKILL.md)；当前设计仍用自己的板级和局部规则。
