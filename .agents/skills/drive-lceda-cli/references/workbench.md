# 在指定窗口操作 ChatElectra

在可信工程使用[官方 LCEDA stdio MCP 与工作台](../../../../README.md)。先查当前客户端版本和插件支持的方法。线上配对只用 `online_sessions` 该窗口列出的权限与方法。旧插件的 `bridgeInfo` 可能列出更多本机能力。不要因缺工具切到其他工程或扩大写入范围。

## 窗口和工程

- 用户要观看时用 `list_visible_eda_sessions` 识别窗口。按路径、标题与 session 匹配，板级操作走该窗口插件。本地工程可用 `open` 配 `headless:false`。用 `listProjectBoards` 查目录，`openProjectBoard` 按工程和 PCB UUID 激活。等待目标标签就绪。
- 新建前或重启后复查目录避免重复。经授权用 `create_local_project` 和 `open_local_project` 创建并打开返回的 EPRJ3，重新绑定新 session 和工程 UUID。已有工程用 `create_project_board` 加空白配对板。[版本与步骤](../../../../companion/README.md#在可见窗口建工程和-board)
- 保存后按用户要求保留可见副本或关闭本轮已持久化的训练窗口。用 `locateObject` 定位，无 region 的 `captureBoard` 或 `capture_board_view` 检查原视口。截图不能证明连通。

## 从读取到验收

1. 在目标 session 核 `external.chatElectra.bridgeInfo()` 和 `inspectBoard`。后续传回读的 PCB UUID，换板或版本变化重新绑定。选线宽或诊断飞线前用 `inspectNetRules` 核规则、单位、层与例外，`inspectRegion` 查障碍与焊盘，`diagnoseConnection` 查指定层直连。取完各自分页，核 `hasMore`、`unmodeled` 和规则来源。
2. 改位按[布局预览](../../place-interface-group/SKILL.md)绑定 `previewId`。普通双焊盘自动找路按[指定网布线](../../route-selected-nets/SKILL.md)绑定网、层、mil 矩形和 `baselineId`。已给定拐点时用 `routePathCopy`。只求预览的任务止于预览。
3. 宿主求解先按[原生写集审查](../../review-route-copy/SKILL.md#原生求解的写入范围)用 `capture_native_route_baseline` 绑定源板、网络、层及请求，再调 `routeCopy`。作业完整结束后在活动副本 `review_native_route_copy` 核增删改。仅保留通过审查且获授权的副本，调用 `save_reviewed_native_route_copy` 并核保存回执。
4. 区分预览、操作完成、保存和独立重开。只有本机工作台 `apply_route_copy`、`apply_route_copy_refill` 和 `save_reviewed_native_route_copy` 可按源 PCB UUID 与该次 `requestId` 查 `route_copy_receipt`。另核作业、工程目录与副本。建工程中断查目标文件夹，加板中断查工程目录。直接插件和在线配对按各自回执与实物核实。没有回执仍可能创建了副本。勿换号重发。按副本 UUID 验收并报告对象、实际回读和未证项。[锁线夹具](../../../../tests/cases/locked-guard/README.md)可独立复验保护对象。
