---
name: review-route-copy
description: 核嘉立创 EDA 布线副本的写集、保存回执、连通、DRC 增量和原理图配对。原生求解先留基线，写入不明先查证。规划普通网用 route-selected-nets。
---

# 验收一份布线副本

先读[布线风格](../pcb-routing-style/SKILL.md)。用 `bridgeInfo`、`inspectBoard` 绑定 session、工程、源板和副本 UUID。按写回执核网、端子、授权层、窗口和基线，切到副本后读取用副本 UUID。源板随后有编辑时保留当时的证据，标出版本差异。

按[分阶段核查](references/copy-checks.md)对照初读、写入、重铺和重开。复布另核验空、各批新增和保护项。出现拆段合段、重建 ID 或旧段重现，先核同层覆盖和累计长度。

## 原生求解的写入范围

仅限 `routeCopy`。在源板活动时先留 DRC、保护对象和原生基线。以下各调用按顺序执行，网和层保持一致。宿主自选层时前两步均省略 `layers`。

1. `capture_native_route_baseline({session,boardId:源PCB,routeRequestId,nets,layers})`。留存 `baselineId`，绑定设计摘要、工程、源标签及 PCB 清单。
2. `routeCopy({boardId:源PCB,requestId:routeRequestId,nets,layers})`。按 `jobId` 查 `routeStatus`，求解中可 `cancelRoute`，重试复用本次 ID。
3. 作业 `completed`、`partial` 不为真、无错误且结果 PCB 仍活动时调 `review_native_route_copy({session,boardId:副本PCB,jobId,baselineId})`。工具会切到已打开的原板核对再返回，用户切至第三个标签时停止。核对 `audit.counts` 和 `audit.groups` 的增删改、网和类型。详情 `offset` 从 0 起，`limit` 1–100，按 `hasMore` 翻完。
4. 仅在要求保留且 `status=in-scope`、`evidenceTiming=before-host-save` 时调 `save_reviewed_native_route_copy({session,boardId:副本PCB,jobId,baselineId,reviewId,requestId})`。使用刚返回的 `reviewId`，独立生成保存 ID 并在重试时复用。工具重验两板后保存，检查 `saved`，写回执在**源 PCB UUID** 下查询。

只允许在指定网、指定层新增线段、弧及普通贯通孔，贯通孔须授权全部实际铜层。编辑或删除旧对象、越网越层均越界。源板漂移、旧标签不可读、作业不匹配或记录不全时证据不足。遇 `out-of-scope`、`unknown` 或 `outcome-unknown` 停止保存，核对实际状态。低层 `saveRouteCopy` 不验写集，`after-host-save` 不能补证保存前检查。[工具说明](../../../companion/README.md#原生路由保存前的写集检查) · [inspectTargetLine 与单网试次](references/audit.md)

## DRC 和配对

从仓库根按活动页分别采集。源板在修改前，副本在保存重开后。已有同一基线快照可直接比较。`drc-snapshot.mjs` 用违规明细和计数比较指纹，未收集分组。要核各组，直接调用 `runDrc`。明细按 `truncated` 与 `offset` 读取，支持分组续页的版本另按 `groupsTruncated` 和 `nextGroupOffset` 传 `groupOffset`。续页绑定同一 `boardId` 和首屏的 `expectedCheckedAt=checkedAt`，报告漂移、计数不符或无可靠续页标识时从头重查，仍缺项则记未核。

```powershell
$audit = '.agents/skills/review-route-copy/scripts/drc-snapshot.mjs'
node $audit capture --session '<session>' --board '<source-uuid>' --out './before.json'
node $audit capture --session '<session>' --board '<copy-uuid>'   --out './after.json'
node $audit compare --before './before.json' --after './after.json'
```

- 按规则、类型、层、对象、位置、间距和重复次数列新增、消失与 `remaining`。`no-new-drc` 仍可有残留。`inconclusive` 查失败项、时间、版本和工程身份。核实 ID 变化引起的成对增减。
- `capture` 在 DRC 前后核活动 PCB、Physical Board、原理图与页。`compare` 用 Python 3.11+，可指定 `CHATELECTRA_PYTHON`。若 `schematic-context-verifier-unavailable`，配对记未知，修复后重跑同一快照。
- 分别核 `schematicContext.source` 与 `.copy`。`paired` 列原理图和页 UUID，两端配对查 `comparison`。`detached` 须父属性和关联表均证实游离。`unknown` 说明版本、读取或关系缺口。
- [游离副本](../../../evaluation/native-holdout/direct-gap.md)减少的 `Import Changes / Netlist Error` 单列检查上下文差异。`netlistConsistency` 默认 `unverified`。`board-with-schematic` 要核独立工程树、页归属、有无空模板，再[逐脚对照](references/audit.md)配对网表、物理焊盘及两侧 DRC。

## 保存重开后的实际结果

- 处理未保存编辑，注明重开标签还是重启进程。逐网 `inspectNet`，几何和飞线分别翻完，核 `ratlineCalculation`。按真实焊盘、铜形、共线覆盖、过孔跨度、各层回填追到目标端子。共享地脚查 UID、焊环是否在同一连通铜区，扣除孔槽、负片和挖空。缺资料报最后可证接触面。
- 报目标网或全板飞线时写明范围。全板对比须在两板分别翻完 `eda.pcb_Document.getRatlines({limit,cursor})`，核非目标网名、端点对象和坐标。检查非目标铜、锁线、焊盘与器件变化。
- 按同范围、规则和预算比[绕行与过孔](../pcb-routing-style/references/route-audit.md)。报实际层、宽、长、最长斜段及所在网、长斜段数、非标准角度和保留原因。整板按所有网分类，局部只核目标网。区分候选和实铜，重铺后核参考面。写集通过、零飞线或 DRC 结论均不能代替其余检查。
- 要可见复核时用 `list_visible_eda_sessions`、`listProjectBoards` 和 `openProjectBoard` 绑定工程与副本，`inspectBoard` 验 UUID。按新增对象 ID 调 `locateObject({boardId,id,scaleRatio})`，保留实际视口截图。缩放无变化时核对同参考点、选区、焦点及设计摘要。[可重放的实测记录](references/audit.md) · [锁线样例](../../../tests/cases/locked-guard/README.md)
