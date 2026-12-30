# 在线工程与普通版手动配对

仓库默认的 `chatelectra_online` 连接[本机 Agent 私有版](../.agents/skills/chatelectra-agent/SKILL.md)，不生成配对码。本文介绍普通版的一次性配对。两个版本共享扩展 UUID，导入另一个版本会替换现有扩展。

## 先判断是否需要 WebSocket

桌面专业版的在线工程可以通过官方 MCP 读板。窗口没有本地文件路径时，按窗口标题和 session 选择，随后用工程 UUID 核对。遇到 NO_ACTIVE_PCB，先用工作台 list_project_boards 列出工程，调用 open_project_board 激活目标 PCB，再 inspect_active_board。工程首页和原理图标签都没有活动 PCB。

需要独立于官方 CLI 的连接时，0.9.0 增加本机 WebSocket。两条通道共用插件实例的参数校验、预览和写入锁。WebSocket 只接受列出的方法，不能执行任意 JavaScript。每个 MCP 客户端使用自己的随机本机端口，每个窗口一次只连接一个客户端。无需公网服务。

## 在本仓库使用

1. Python 3.11+ 环境执行 `python -m pip install "websockets>=15,<18"`。构建时在仓库根目录执行 `npm --prefix extension ci`、`npm --prefix extension run build`。
2. 在专业版扩展管理器导入 `extension/build/chatelectra-bridge-0.10.0.eext`，启用扩展和外部交互权限。通过 ChatElectra 的桥接状态确认版本。此功能使用 [SYS_WebSocket](https://prodocs.lceda.cn/cn/api/reference/pro-api.sys_websocket.html)。
3. 在客户端另配一个 stdio 服务。在仓库根运行 `node extension/scripts/start-mcp.mjs companion/online_mcp.py --board-only`，以此作为启动命令。重新加载并选中这个服务。对助手说“调用 online_pair，把配对码给我”。只在目标窗口的 ChatElectra 菜单选择“连接本机 MCP（只读）”，粘贴配对码。配对码 120 秒内一次有效，再次获取会替换未用码。
4. 告诉助手“用 online_sessions 找到刚配对的会话，调用 online_call 查看 bridgeInfo、listProjectBoards，核对工程，再打开我指定的 PCB 并读板”。以 online_sessions 的 methods 为该连接的授权范围。本版插件经 online_call 返回的 bridgeInfo 仅列出当前连接可用的方法和能力。通过官方 MCP 直接调用 bridgeInfo 可查看完整插件接口。
5. 用完点“断开本机 MCP”。插件状态显示上次配对状态，实时连接以 online_sessions 为准。客户端重启或连接丢失后重新配对。旧会话号不可转用，超时的写操作先核对副本，服务不会自动重放。

只读允许切换 PCB、定位、截图、检查 DRC 和预览。0.10.0 增加图页目录与切换、2D/3D 预览、过滤项和图层查询以及菜单搜索。即使允许副本写入，通用命令执行、调长、修改图层与过滤仍只通过[官方通道和工作台](../docs/LCEDA-Editor-API.md)调用。选择“允许副本写入”会额外开放 applyPlacementCopy、applyEcoRouteCopy、routePathCopy、routePathsCopy。这些操作可能同步到云端。写前确认目标器件或网络及范围，绑定 PCB UUID 并保留 requestId，写后独立回验。宿主原生自动布线、作业复核及保存继续走官方工作台流程。连接本机服务时工程结果会返回调用工具的 AI 客户端，按项目数据权限决定是否允许读取。

## 只装一个 MCP Server

手动配对服务可传入 `--board-only`，避免和已有知识服务重复。其他项目若只需要独立的 WebSocket 和知识库，可配置以下服务，替换为本机绝对路径。无需启动官方 CLI。现有外部项目安装器不会主动更改旧配置。

```toml
[mcp_servers.chatelectra_online]
command = "python"
args = ["C:/path/to/ChatElectra/companion/online_mcp.py"]
tool_timeout_sec = 200
```

不带参数时同时提供 kb_scopes、kb_search、kb_show、PDF 页回读和已有工程规则检查器。知识查询在本机执行，无需配对。WebSocket 在首次 online_pair 时才监听 127.0.0.1。客户端通过 stdio 调用，服务不提供公开 HTTP 接口。

## 复验和边界

构建后运行 `node extension/scripts/test-online.mjs`。它加载打包入口和模拟编辑器，连接真实 Python stdio 和 WebSocket，检查知识检索、只读权限、板号校验、截图、一次性码和旧会话失效。

2026-12-13 在专业版 4.1.128 桌面在线模式验证。通过官方 Harness 临时加载打包入口，隔离官方注册并用测试回调输入配对码。真实 SYS_WebSocket 读回 L0 两层空板和 36,983 字节截图，结束后断开。另用已安装 0.8.0 的官方通道核对了同一 PCB。未验证 0.9.0 手工导入后的菜单操作、浏览器网页版和在线写入。测试包 SHA-256 为 `BBB159DEAB631273D56907997C8636AF083610994AA6CF27E241637416E541F7`。

参考 [lceda_mcp_extension](https://github.com/jiangyiqi99/lceda_mcp_extension) 和 [lceda_mcp_server](https://github.com/jiangyiqi99/lceda_mcp_server) 的本机桥接方案。本插件和服务使用配套协议，不能与这两个项目混接。
