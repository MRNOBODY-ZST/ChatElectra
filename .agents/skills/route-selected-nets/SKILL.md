---
name: route-selected-nets
description: 在指定层和 mil 窗口预览 1–3 个普通双焊盘网的避障或单网等宽直线断口。按有效基线授权写副本。只找阻挡用 diagnose-ratline，排除时钟、差分和等长网。
---

# 为指定的普通信号网规划并布线

只对普通双焊盘网在指定层和矩形内规划。按端点功能、`inspectNetRules` 和[型号资料](../lookup-pcb-knowledge/SKILL.md)判断用途，即使网名叫 LED，实际传时钟也按专项处理。差分、时钟、阻抗、等长或复杂拓扑需专项建模。

- 只查阻挡用[飞线诊断](../diagnose-ratline/SKILL.md)。改位替换完整旧线清单用 [ECO](../replace-eco-traces/SKILL.md)。
- 宿主求解走 `routeCopy` 和[原生副本验收](../review-route-copy/SKILL.md)。已有铜的[离线绕行与过孔分析](../pcb-routing-style/references/route-audit.md)不能提供写入基线。

## 绑定与只读预览

用 `list_visible_eda_sessions({})`、`bridgeInfo()`、`inspectBoard` 绑定 session 和源 PCB UUID，选中网经 `inspectSelection` 核实。`inspect_route_net` 可读端点、飞线和铜。确认精确网名、已启用的信号层和 PCB 原生 mil 窗口 `{left,bottom,right,top}`。授权范围不明时先澄清，不自行扩窗、换层、移动器件或拆锁线。

按[布线风格](../pcb-routing-style/SKILL.md)比较直出和斜出，先核[封装内孔槽和规则刻度](../pcb-routing-style/references/route-checks.md#先排除缺失的障碍)。普通走线尽量横平竖直，用短 45° 过渡，复查长斜段、碎线与绕行。调用 `preview_routes({session,boardId,nets,layer,bounds})` 或[命令行](references/cli.md)。

| 模式 | 核对条件 |
|---|---|
| 新线绕障 | 一对支持的表贴焊盘，暂无铜 |
| `connectionMode=trace-end-gap` | 单飞线跨选定层两条等宽直线端点，宽度满足 `ruleSources.widthRangeMil`，只补一段水平、垂直或 45° 直线 |
| 2–3 网共享通道 | 同层同窗，各有一根飞线且无本网铜。按相同预算比较 `orders`，先完成数、再总长与转角，核 `winner.routes`。`partial` 列出未通网，不落铜 |

`planned` 报网、层、宽、端点、转折点、长度、规则、障碍和 `baselineId`。只要求预览时到此为止。`blocked` 仅指当前模型和窗口受阻。`budget-exhausted` 报搜索上限和粒度，可调 `--grid-mil` 或 `--max-states` 重试。`unsupported` 保留原因，先只读查证。

遇 `ruleIssue`、`ruleSources.netScan`、`unsupported-board-outline`、`unmodeled-region-geometry`、`bottomGapPour` 等，按[预览字段](references/preview.md)查局部例外、异网规则和实际填充。重建过铜区的副本要保存重开后重新绑定并预览。

`endpoint-obstructed` 先按 ID 查实际层、端点、铜边与转角。矩形包络存疑时可按[同版铜形复查](../pcb-routing-style/references/route-audit.md#端点被包络挡住)运行 [route_probe.py](../pcb-routing-style/scripts/route_probe.py)。离线候选不能直接写入，仍需重做有效预览。

## 写入与验收

仅在用户要求落铜、整组 `planned` 且基线有效时写入副本。先留存源板焊盘、飞线、保护几何和完整 DRC。把 `requestId` 与 session、源板和 `baselineId` 绑定。

```text
apply_route_copy({session,boardId,nets,layer,bounds,baselineId,requestId})
```

- 预览和写入使用完全相同的规划参数。默认 `copyScope=pcb-only`。多网只支持该范围，需 `bridgeInfo.tools` 支持 `routePathsCopy`。
- 单网需保留板与原理图归属时，确认 `schematicBoardCopy`，两步都传 `copyScope:"board-with-schematic"`。核 `sourcePair`、`copyPair`、独立图页及保存状态，重开后比网表与完整 DRC。
- 输入变化须重新预览，基线漂移先重读源板。工作台超时、`partial` 或 `outcome-unknown` 先用 `route_copy_receipt({boardId:源PCB,requestId})` 查原请求，核会话、副本和已有铜，重启后查工程树。`no-local-record` 不能证明从未写入。同一激活期确认可重试时重新激活源板，沿用原参数、基线和 `requestId`。
- 核 `state=completed`、`copyId`、`geometryVerified`、`protectedRecordsVerified`、`saved` 及目标网与层，多网逐条核 `paths`。按[副本验收](../review-route-copy/SKILL.md)逐网对比源板和重开副本。报告两 UUID、网、层、宽、长度、实际铜路、飞线、锁定对象、DRC 新增与残留及未验证约束。
