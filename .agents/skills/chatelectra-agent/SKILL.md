---
name: chatelectra-agent
description: 用本机 MCP 和 ChatElectra 扩展操作嘉立创 EDA 专业版，截图查看 PCB 与原理图、高亮网络、从 OSHWHub 原板清线复布、管理配对 Board 和查询原生 API。
---

# 使用本机 Agent

本仓库的 Codex 和 Claude Code 项目配置会通过 stdio 启动 [server.py](scripts/server.py)。随客户端退出，不另开控制台，不要再手动启动同一服务。扩展激活后自动连接 127.0.0.1 的 18766 端口，初始只读。断线恢复后重新核对 session。仅在用户已授权相应任务且目标窗口选择“允许本次连接操作工程”后执行写入。

## 先看画布，按任务选入口

- 想看板子、原理图或某条线时，按[画布截图与整网高亮](references/canvas-review.md)绑定目标，先用 `captureCanvas` 直接看图，再用 `inspectNet` 等核实疑点。旧版 PCB 先用 `captureBoard`。看图无需开启工程写入，也无需先导出 Gerber。
- 用户要从开源广场学习复布时，按 [OSHWHub 真实项目复布](references/oshwhub-reroute.md)选板、留原图、复制配对板、清线验空、自主布线。保留同版原理图、布局、板框和规则。不用自建题、摘取库件或只看截图代替原作者工程。
- 每完成一个关键功能组立即看图，把最值得检查的一对焊盘放大，比较出口、绕行与回流。只在有疑点或需要制造验收时生成同版制造资料。没有实测就标未知。

## 首次安装和排查

- 使用 Python 3.11+ 和 Node 22+。缺依赖时在仓库根运行 `python -m pip install "websockets>=15,<18"`、`npm --prefix extension ci` 和 `npm --prefix extension run build:agent`。用 `npm --prefix extension run test:agent` 在隔离的临时端口做模拟编辑器联调。
- 在专业版扩展管理器导入本机生成的 `extension/build/chatelectra-bridge-0.13.0-private.eext` 并授予外部交互权限。与普通版同 UUID，更新前确认替换范围。私有包内嵌用户目录 `.chatelectra/agent.key` 的密钥，禁止分享、发布或提交。换机重新构建。泄露时停用扩展，轮换密钥，重建并重新导入。
- 升级后重新加载持有该连接的 MCP 服务。用 `online_sessions.serverVersion` 核服务端、`bridgeInfo.version` 核插件，两端从 0.13.0 开始支持 `captureCanvas` 的图片返回。遇到旧服务端不要把图片当 Base64 文本喂给模型。
- 在可信仓库重新加载 MCP 配置。调用 `online_sessions` 核对端口和 configured。若返回 18765 或要求配对码，仍在使用旧服务。18766 被占用时找到持有端口的会话，勿终止别的会话。没有窗口时查插件版本、外部交互权限和桥接状态。自动重连最多等约 40 秒再核对。手动断开后用菜单恢复。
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
