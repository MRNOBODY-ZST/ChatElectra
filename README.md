# ChatElectra

ChatElectra 是供 **Codex、Claude Code 等外部 AI Harness** 操作嘉立创 EDA 专业版的工程桥接插件。在 Harness 里提出任务，在 EDA 里查看板和检查结果。插件本地读取工程、执行板级操作并返回 JSON。模型选择、对话上下文与工具调度由 Harness 负责。

## 从安装到第一次调用

1. 在 Windows 安装并打开嘉立创 EDA 专业版。本版本针对 **4.1.128** 开发，终端应能找到 `lceda-pro`。用 `lceda-pro doctor | Out-String` 检查客户端连接。
2. 用 Node.js 22 或更新版本构建插件。在仓库根目录运行以下命令。

   ```powershell
   npm --prefix extension ci
   npm --prefix extension run build
   ```

3. 在桌面客户端的**扩展管理器**里选择**导入**，打开 `extension/build/chatelectra-bridge-0.1.0.eext` 并启用。不同编辑器版本的管理器入口有差别，官方指南列出了“高级”菜单和旧版本“设置 → 扩展”两条路径。导入后可用菜单 **ChatElectra → 桥接状态** 激活并检查接口。[嘉立创官方扩展指南](https://prodocs.lceda.cn/cn/api/guide/how-to-start.html)
4. 在本仓库启动 Harness。**Codex** 对可信项目加载 `.codex/config.toml`，可用 `codex mcp get lceda --json` 核对。**Claude Code** 加载 `.mcp.json`，按客户端提示允许项目 MCP 后，用 `claude mcp get lceda` 核对连接。两个配置都启动 `lceda-pro --mcp stdio`。在已有会话里新增配置时，重新打开项目会话以加载。[Codex MCP](https://developers.openai.com/codex/mcp) · [Claude Code MCP](https://code.claude.com/docs/en/mcp)
5. 在 EDA 打开要操作的 PCB 标签页。用 `lceda-pro session list | Out-String` 找到**与该工程匹配**的 session。多个编辑器间的 session 和 PCB UUID 各自独立。

在项目根目录，可用下列命令检查从传输到板数据的不同环节。把尖括号占位符替换为本机实际的值。

```powershell
node extension/scripts/smoke-mcp.mjs
node extension/scripts/smoke-mcp.mjs --session <session-id> --info-only
node extension/scripts/smoke-mcp.mjs --session <session-id> --board <pcb-uuid>
```

第一条只验证官方 MCP 握手及工具发现。第二条通过插件读取版本，可用于还没打开板的会话。第一次读板还不知道 PCB UUID 时，使用 `--session <session-id>` 单独运行，检查返回的 `boardId`。

## 在 Harness 里操作

可以直接给 Codex 或 Claude Code 一条这样的指令：

> 通过 lceda MCP 连接我指定的工程会话，先检查 ChatElectra 版本，读取当前 PCB。列出层数、网络数和我选中的图元，再运行 DRC。如果有违规，显示涉及对象和位置。这次只做检查。

官方服务器在 MCP 层提供 `lceda-pro.help`、`lceda-pro.discover` 和 `lceda-pro.call`。插件用 `eda.sys_ExternalApi.register` 在编辑器中注册 **`external.chatElectra`**。每个板级操作通过一次官方 `invoke` 调用。下面是供 Harness 发送给 `lceda-pro.call` 的实际参数形状。

```json
{
  "path": "invoke",
  "input": {
    "session": "<session-id>",
    "code": "return await external.chatElectra.inspectBoard(__CLI__.args);",
    "args": { "limit": 20 },
    "timeout": 30000
  }
}
```

先解析工具返回文本中的 JSON，检查 `ok` 并读取 `data`。CLI 的相应字段是 `value`。查询注册方法可用 `lceda-pro doc external --session <session-id> --class-name chatElectra`。若裸编辑器报告 `COMMAND_SPACE_NOT_READY`，可通过 `invoke` 调用 `eda.sys_Help.help('external','chatElectra','inspectBoard')` 核对元数据，或直接调用 `external.chatElectra.bridgeInfo()`。[官方 CLI 与 MCP](https://prodocs.lceda.cn/cn/api/guide/cli.html) · [上层接口注册](https://prodocs.lceda.cn/cn/api/reference/pro-api.sys_externalapi.register.html)

| 方法 | 参数与效果 |
|---|---|
| `bridgeInfo` | 无需打开 PCB，返回宿主版本、协议版本、方法清单。 |
| `inspectBoard` | 首次请求可传 `{limit:20}`，返回 `boardId`、铜层、器件/网/线段/过孔统计和一页对象。续页带 `boardId, offset, limit`。坐标单位 mil。 |
| `inspectSelection` | `boardId, offset?, limit?`。批量读取工程师在目标 PCB 选中的对象，包括网络和锁定属性。 |
| `inspectNet` | `boardId, net, limit?, cursor?, ratlineCursor?`。返回指定网络的几何、锁定状态、直线/弧线/折线/过孔统计、飞线和计算状态。两个分页游标分别来自 geometry 和 ratlines。 |
| `locateObject` | `boardId, id`。将目标标签页的视口缩放到图元，保留已有选区。 |
| `runDrc` | `boardId, limit?`。运行完整详细检查，返回 `state, failedItems, totalCount, checkedAt` 和明细。续页传 `boardId, expectedCheckedAt, offset, limit` 读取同一次报告。 |
| `routeCopy` | `boardId, nets, requestId`。会在当前工程树**新增独立 PCB 副本**，将其设为活动页，在副本上向常规原生路由器提交明确指定的网络。要求网络清单非空且无重复。 |
| `routeStatus` | `jobId`。读取本会话创建的作业进度、错误与副本 ID。 |
| `cancelRoute` | `jobId`。在目标副本上请求取消作业，返回宿主确认状态，保留副本供检查。 |

**一次副本布线。** 先检查源板并保存所需改动。用源板 UUID、真实网名和唯一 `requestId` 调用 `routeCopy`。宿主从已保存版本复制 PCB，插件在启动路由前还会比较源画布和副本的原生记录。若看到 `COPY_DIFFERS`，先核对源板是否有未保存改动，再核对返回的副本。结果为 `failed` 或 `unknown` 时检查 `error` 及已知 `copyId`，避免重复创建。收到作业号后用 `routeStatus` 查询。调用超时时，在**同一会话、同一扩展实例**内复用原 requestId。重启编辑器或重新加载插件会清空内存记录，此时应人工核对已有副本。作业结束后，在返回的副本上重新读取目标网、保护铜和 DRC。`verified:false` 表示工程品质尚需验证。副本是同一工程内的另一个 PCB 文档。

## 架构、性能与开发

```text
Codex / Claude Code
  -> 嘉立创官方 MCP（本地 stdio，常驻进程）
     -> lceda-pro.call / invoke（显式 editor session）
        -> external.chatElectra（参数、板身份、分页、作业管理）
           -> LCEDA 原生 PCB API（板数据、视口、DRC、路由器）
```

扩展本身无需 API Key、Python 后端、监听端口或模型依赖。按需获取的数据会经 MCP 进入 Harness 上下文；Harness 所选模型及其数据设置决定后续处理。stdio 把命令启动成本摊到会话内。读板聚合独立宿主查询，只向模型传摘要与限量明细。按网检查在编辑器内过滤，DRC 翻页复用宿主已计算结果。在真实板上，路由器和 DRC 的算法耗时与传输耗时应分别统计。

在本机 **JLCEDA Pro 4.1.128.eafc08c8** 的独立空编辑器中，读取同一轻量命名接口，预热后交替各测 12 次。每次新启 CLI 的中位数 **595.2 ms**，常驻官方 MCP 的中位数 **53.1 ms**。这个测试衡量调用开销。实际板规模、DRC 和布线质量需要板级测量。

**本机工程验收。** 从最终格式的归档中读取编译入口，在独立的隐藏编辑器会话中激活，然后从另一个客户端通过官方 MCP 调用。两层交叉线测试板返回 2 个网络、2 根铜线和 3 项 DRC 违规。另一块测试板的目标网络有 2 个焊盘，初始有 1 根约 700 mil 的飞线。副本作业结束后，目标飞线数为 0，新增一根铜线。回源检查时原飞线仍在，非目标铜和锁线的 ID、端点及锁定状态均与原值一致。重复提交同一个 requestId 返回同一副本、同一个作业。这个案例只覆盖所述条件。上述验收中的归档入口通过 CLI 在隔离会话加载，桌面扩展管理器的导入与菜单启动需在安装时核对。

| 源文件 | 开发职责 |
|---|---|
| `extension/src/index.ts` | 注册外部接口、声明帮助、输入校验和菜单状态。 |
| `board-context.ts`、`host.ts`、`net.ts` | 检查活动板身份，适配宿主读板、选区、视口、网络和 DRC。 |
| `routing.ts` | 复制 PCB、核对源与副本、限定网络、管理作业和幂等请求。 |
| `extension/scripts/` | 从白名单文件打包、标准 MCP 握手测试、真实宿主集成验收。 |

```powershell
npm --prefix extension test
npm --prefix extension run build
npm --prefix extension run test:live
npm --prefix extension run test:live -- --routing
```

开发新能力时，先冻结输入、目标板和成功断言，再实现一个可独立验证的工程动作，最后用自建板通过外部接口回读。下一步优先在有焊盘和板框的回归板上核验布线前后铜几何，再扩展局部布局和保护区差异。长期产品范围与赛程见[项目计划书](docs/ChatElectra_Project_Plan.md)。该计划书中的内置 AI 面板方案已在本实现中调整为外部 Harness。
