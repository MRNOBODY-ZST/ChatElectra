---
name: chatelectra-agent
description: 用本机 MCP 操作嘉立创 EDA 专业版，画原理图和 PCB、查询原生 API、截图、高亮、管理配对板及 OSHWHub 复布。
---

# 使用本机 Agent

本仓库的 Codex 和 Claude Code 项目配置会各自通过 stdio 启动 [server.py](scripts/server.py)。从 MCP 0.16.0 起，同一台电脑上使用同一密钥的 Agent 自动共享 `127.0.0.1:18766` 的[本机服务](scripts/agent_hub.py)。扩展仍自动连接，默认只读。第一个客户端退出不影响其他客户端。最后一个客户端断开且在途调用结束后，服务自行退出。无需手动启动或分配端口。

## 多个 Agent 同时工作

- 若当前工具声明支持筛选，先调 `online_sessions({methods:[]})` 只列窗口、权限和方法名，选定后按需调 `online_sessions({session,methods:["inspectBoard"]})` 取签名，查 `unavailableMethods`。旧接口仅用空参。核对 `serverVersion`、`multiAgent=true`、`configured=true` 和目标 `session`。各客户端看到相同的窗口列表和权限。插件的“允许本次连接”针对这个 EDA 窗口与服务的连接，所有通过验证的本机 Agent 共享该授权。仅在用户已授权相应任务且目标窗口 `write=true` 时写入。
- 不同窗口可以并行处理请求。同一窗口一次处理一个调用，排队超过 5 秒会明确返回“本次未下发”。一个 Agent 切页、缩放或高亮也会影响其他 Agent。多步操作之间可能穿插其他调用，修改同一板时由一个 Agent 负责写入，其他 Agent 用已保存的截图或快照复核。
- 新建、切换工程或断线后重新核对 session、权限及工程和文档 UUID。各自使用唯一的写入 `requestId`。若连接中断或结果未知，先回读实际对象和回执，禁止自动重发。

## 本机工程权限

- “允许本次连接操作工程”仅对当前连接授权。要自动恢复，用户可在 0.14.0 起的私有插件中手动确认“始终允许本机 Agent 操作工程”。设置保存在扩展用户配置中，适用于同一密钥下的所有工程，包括新工程与断线重连。轮换密钥后需要重新开启。无需为此功能重启已有的 0.13.0 MCP。
- “本窗口仅限只读”在当前窗口重连时仍保持只读，保留全局偏好。“撤销始终允许并切换为只读”会关闭偏好，本窗口随即重连为只读。其他窗口在读到撤销后降为只读，若仍显示可写，断开并重开窗口。已发出的操作须回读确认结果。
- “桥接状态”分别显示连接状态与保存的偏好。`bridgeInfo.authorization` 为 `readOnly`、`once` 或 `persistent`。若配置写入或回读失败，本窗口回到只读，按提示核实设置。MCP 无权更改这个选项。

## 先看画布，按任务选入口

按当前操作选用[原理图意图与逐脚核对](../review-imported-netlist/references/schematic-intent.md)、[功能组试排](../place-interface-group/SKILL.md)、[走线与回流](../pcb-routing-style/SKILL.md)或[副本验收](../review-route-copy/SKILL.md)。实作由工具按实际引脚、障碍及规则算坐标和净距。手工练习按任务指定的阶段和范围验算。缺少对应模型时保留未核项。

- 0.16.0 起私有版支持[编辑器操作](../../../docs/LCEDA-Editor-API.md)。用 `listEditorPages`、`switchEditorPage` 核对目标，`listEditorCommands` 查当前菜单。打开预览、查看过滤和图层也可用只读连接。设置过滤、铺铜显示、图层、`pcbTuning` 和 `runEditorCommand` 需要工程操作权限。命令另传唯一 `requestId`，编辑操作还要按返回要求传 `confirm`。派发后回读效果，切勿把启动工具当作已改线。
- 高速数据组、时钟和差分对先查[实际参考与离对](../review-highspeed-layout/references/signal-paths.md)，再按[分组量长、调长及回读](references/length-tuning.md)处理。先按物理端点核最差线和换层，必要时调整通道，再在指定直段预览单线或双线补长。多负载另算各路径，不能用整网总长代替。
- 想看板子、原理图或某条线时，按[画布截图与整网高亮](references/canvas-review.md)绑定目标，先用 `captureCanvas` 直接看图，再用 `inspectNet` 等核实疑点。旧版 PCB 先用 `captureBoard`。看图无需开启工程写入，也无需先导出 Gerber。
- 用户要从开源广场学习复布时，按 [OSHWHub 真实项目复布](references/oshwhub-reroute.md)选板、留原图、复制配对板、清线验空、自主布线。保留同版原理图、布局、板框和规则。不用自建题、摘取库件或只看截图代替原作者工程。
- 每完成一个关键功能组立即看图，把最值得检查的一对焊盘放大，比较出口、绕行与回流。只在有疑点或需要制造验收时生成同版制造资料。没有实测就标未知。

## 首次安装和排查

- 使用 Python 3.11+ 和 Node 22+。缺依赖时在仓库根运行 `python -m pip install "websockets>=15,<18"`、`npm --prefix extension ci` 和 `npm --prefix extension run build:agent`。用 `npm --prefix extension run test:agent` 在隔离的临时端口做模拟编辑器联调。
- 在专业版扩展管理器导入本机生成的 `extension/build/chatelectra-bridge-0.16.2-private.eext` 并授予外部交互权限。与普通版同 UUID，更新前确认替换范围。私有包内嵌用户目录 `.chatelectra/agent.key` 的密钥，禁止分享、发布或提交。换机重新构建。泄露时停用扩展，轮换密钥，重建并重新导入。
- 用 `online_sessions.serverVersion` 核服务端、`bridgeInfo.version` 核插件，两端从 0.13.0 开始支持 `captureCanvas` 的图片返回。遇到更旧服务端先升级并重新加载持有该连接的 MCP 服务，不要把图片当 Base64 文本喂给模型。
- 从独占端口的旧服务升级时，先确认没有未决写入，再重新加载持有端口的 `chatelectra_online` MCP 和其他客户端。仅启用共享无需重装已使用 18766 的私有扩展。若提示无法建立共享连接，核实端口归属和密钥，勿强停其他会话。若返回 18765 或要求配对码，请核实是否使用了普通版入口。没有窗口时查插件版本、外部交互权限和桥接状态。自动重连最多等约 40 秒再核对。手动断开后用菜单恢复。
- 宿主文档见 [WebSocket](https://prodocs.lceda.cn/cn/api/reference/pro-api.sys_websocket.html) 和 [在线工程](https://prodocs.lceda.cn/cn/api/reference/pro-api.dmt_project.createproject.html)。

## 查询与调用

用 `online_sessions` 取得 session 与权限。后续使用 `online_call`，先读 bridgeInfo、listProjectBoards。按工程、Board、PCB、原理图和页 UUID 确定目标，多窗口不要默认选第一项。布局、改线和验收沿用[工作台的绑定和验收约定](../drive-lceda-cli/references/workbench.md)，可用同名专用方法时优先使用。用户要求在线插件时不切 CLI。

```json
{"session":"SESSION","method":"apiSearch","args":{"query":"dmt_Project.createProject","offset":0}}
```

按 hasMore 逐页查签名。available 表示宿主暴露函数，mode 为 read、write 或 restricted。写模式限制覆盖未归为只读的调用。系统模块只开放 Environment、Math 和 Unit。仅传 JSON 位置参数，跳过可选参数用 `{"$undefined":true}`。回调、文件、原生实例和二进制结果需要专用适配，禁止拼接脚本。离线查构建产物 `extension/build/pro-api-catalog.json`。原生操作直接影响当前文档，使用明确授权的副本，写前核工程和文档，保存后重新打开验收。订单数据、删除、发布和对外共享须另有明确授权。

## 在线工程

1. 用 apiCall 调用 sys_Environment.isOnlineMode、dmt_Team.getCurrentTeamInfo 和 dmt_Project.getAllProjectsUuid 核对环境、归属和重名风险。无团队参数默认个人空间。
2. 仅在受托新建时使用下例，替换名称和本次唯一请求号。团队、文件夹按 SDK 签名补齐。

```json
{"session":"SESSION","method":"apiCall","args":{"path":"dmt_Project.createProject","args":["项目名称"],"requestId":"REQUEST"}}
```

3. 核对 projectId、verified 和 info。新建工程无初始文档。用 dmt_Project.openProject 打开时，位置参数第一项及 projectId 均为目标 UUID。重新枚举窗口、核对工程。需要配对板时调用 online_call 的 createProjectBoard，传 projectId 和新 requestId，逐项核对 Board、PCB、原理图和图页。
4. 其他原生写入在 apiCall 的 args 对象中传 requestId 和当前 projectId，pcb、sch、pnl 再传 documentId。保留请求和回读。插件仅在当前激活周期拒绝重复原生写入编号。异常、断线、返回 undefined 或 verified 为 false 时先核工程树和实际对象，不自动重发。
