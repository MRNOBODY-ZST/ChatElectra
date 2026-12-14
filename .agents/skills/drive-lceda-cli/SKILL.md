---
name: drive-lceda-cli
description: 通过嘉立创 EDA 专业版官方 CLI 或其 stdio MCP 操作编辑器：管理会话、用 invoke 执行扩展 API、查 API 与 external 接口文档、写入后选对等待接口、导出文件，以及开发扩展并用 SYS_ExternalApi.register 注册上层接口。适用于 ChatElectra 插件没有覆盖的操作，或排查 CLI 连接、超时、返回值问题。
---

# 使用嘉立创 EDA 专业版官方 CLI

## 这个 Skill 做什么

教你直接使用官方 `lceda-pro` 命令行（或它的 MCP 形式），在编辑器里执行扩展 API。

完整的命令、API 分类、等待接口、文件格式和故障表在 [references/lceda-cli.md](references/lceda-cli.md)。本文件只讲必须先知道的规则和固定流程。

通过 CLI 规划或验收 PCB 走线时，先读[通用布线风格](../pcb-routing-style/SKILL.md)。按坐标直接创建铜线和整板批量绘制也要复查实际几何。

## 什么时候用，什么时候不用

| 要做的事 | 用什么 |
|---|---|
| 读板、诊断飞线、布线副本、摆放、截图 | **先用 ChatElectra**：`external.chatElectra.*` 和工作台工具，见 [工程说明](../../../README.md)。它们带了绑定、回读和验收 |
| ChatElectra 没有的操作：建原理图、放器件、导出 Gerber/BOM、查某个原生 API | 本 Skill |
| CLI 连不上、超时、返回 `ok:true` 但没效果 | 本 Skill 的故障表 |
| 给 ChatElectra 插件增加一个新接口 | 本 Skill 的“扩展开发”一节 |

## 五条必须记住的规则

1. **本机客户端说了算。** 官方网页和本 Skill 都可能落后于安装的版本。命令用 `help` 查，API 签名用 `doc api` 查，不要凭记忆或照抄示例。
2. **`ok:true` 只表示代码跑完。** 还要检查 `value` 里的业务结果。在自己的代码里校验，不对就 `throw`。
3. **不要关用户的窗口。** `session list` 里 `origin` 为 `user` 的会话属于用户，可能有未保存的编辑。没有明确要求不要 `close` 或 `abort`。
4. **超时不会中断代码。** CLI 放弃等待后编辑器里的代码可能还在跑。超时后先查状态，不要立刻重发有副作用的调用。
5. **写入后要等对的东西。** 四种等待接口各管一件事，见下面第 4 步。不要用固定延时代替。

## 第 1 步：确认连接和会话

在 Harness 里使用项目配置的官方 stdio MCP，它有三个工具：

| 工具 | 用途 |
|---|---|
| `lceda-pro.help({path?})` | 列出命令，或看某个命令的输入结构 |
| `lceda-pro.discover({query})` | 按关键词搜命令 |
| `lceda-pro.call({path, input})` | 执行命令 |

先探测，再列会话：

```json
{ "path": "doctor" }
{ "path": "session.list" }
```

`doctor` 的 `connected` 为 `false` 表示没有编辑器在运行。`session.list` 的每一项有 `sessionId`、`origin`、`path`、`title`，用它们辨认目标窗口，后续每次调用都带上这个 `sessionId`。

需要自己开窗口时用 `open`。用户想在桌面上看着操作时传 `headless:false`。自己开的窗口用完后 `session.close` 并带 `destroy:true`。

## 第 2 步：先查文档，再写代码

三步渐进查询：

```json
{ "path": "doc.api" }
{ "path": "doc.api", "input": { "className": "PCB_Drc" } }
{ "path": "doc.api", "input": { "className": "PCB_Drc", "methodName": "check" } }
```

返回里的 `callPath` 是这个类在 `eda` 对象上的属性名。`PCB_Drc` 的 `callPath` 是 `pcb_Drc`，调用写成 `eda.pcb_Drc.check(...)`。

扩展注册的接口（包括 ChatElectra）用 `doc.external` 查，它需要会话：

```json
{ "path": "doc.external", "input": { "session": "<id>", "className": "chatElectra" } }
```

## 第 3 步：用 invoke 执行

```json
{ "path": "invoke",
  "input": { "session": "<id>",
             "code": "return await eda.dmt_Project.getCurrentProjectInfo();",
             "timeout": 30000 } }
```

写代码的规则：

- 代码是一个异步函数体。用 `return` 返回，可以直接 `await`。返回值必须能序列化成 JSON。
- **每次调用互相独立**，变量不保留。需要的上下文每次重新取。
- 参数放在 `args`（必须是对象），代码里用 `__CLI__.args` 读，不要把数据拼进代码字符串。
- 长代码用 `codeFile`，不要塞进 `code`。
- 文件路径用正斜杠。
- 默认超时 60000 ms，耗时操作显式加大。

调用 ChatElectra 的接口也是这个形式：

```json
{ "path": "invoke",
  "input": { "session": "<id>",
             "code": "return await external.chatElectra.inspectBoard(__CLI__.args);",
             "args": { "boardId": "<PCB-UUID>" } } }
```

## 第 4 步：写入之后等待

按**下一步要做什么**选等待接口：

| 下一步 | 在代码里调用 |
|---|---|
| 读磁盘上的工程文件、关闭工程 | `await eda.sch_SourceDocument.waitForPersistReady({ projectId })` |
| 读网表、跑 DRC、区域查询、截图 | `await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 })` |
| 刚创建或打开工程，要读工程树 | `await eda.dmt_Project.waitForReady()` |
| 刚打开一个文档，要操作这个标签页 | `await eda.dmt_EditorControl.waitForDocumentReady(tabId)` |

注意：

- 先批量写完，再统一等一次。
- `waitForAllDocsConsistent` 只在**原理图**编辑器激活时可用。PCB 激活时它立刻返回 `ok:false`、`timeout:false`，这表示“不适用”，不是失败。
- 打开工程不等于打开图页。操作文档层图元或自动布线前，先 `openDocument` 再 `waitForDocumentReady`。

## 第 5 步：验证并回报

每次修改之后至少做一项回读：读回对象、跑 DRC（`eda.sch_Drc.check(true,false,true)` 或 `eda.pcb_Drc.check(true,false,false)`）、或截图。

回报时写明：

1. 用的是哪个 `sessionId`、哪个工程路径、哪个文档。
2. 调用了哪些 API，签名是从 `doc api` 确认的。
3. 回读或 DRC 的实际结果。
4. 没有验证的部分。

## 几件容易踩的事

- **单位**：原理图是 10 mil，PCB 是 mil。PCB `layerId` 1 是顶层，11 是板框层。
- **写文件不覆盖**：`saveFileToFileSystem` 遇到已存在的文件返回 `false`。每次检查返回值；要重写先删除或换目录。路径必须在 `eda.sys_FileSystem.getProjectsPaths()` 返回的目录内。
- **自动布线是作业**：`startAutoRouting` 返回 `jobId`，轮询 `getAutoJobStatus`。只有 `completed` 才提交结果。在本项目里优先走 ChatElectra 的 `routeCopy` 和原生布线验收流程，不要直接在源板上跑。
- **下单接口会生成真实订单数据**：`get*OrderUrl` 系列调用前必须得到用户确认。
- **不要手改 `.eprj3` 工程文件**：编辑器与磁盘双向同步，并发写盘可能损坏工程。优先用 API。
- **PowerShell 抓不到 `lceda-pro` 的标准输出**：命令行下用 Git Bash，或接 `| Out-String`。

## 扩展开发

要给插件加接口时：

1. 环境：Node.js 不低于 20.5.0。`npm install`，`npm run build`，产物是 `build/dist/` 下的 `.eext`。
2. 在入口代码里注册：

   ```typescript
   eda.sys_ExternalApi.register('chatElectra', 'myApi', async (args) => { /* … */ }, {
     title: '…', description: '…',
     params: [{ name: 'args', type: 'object', description: '…', required: true }],
     returns: { type: 'object', description: '…' },
   });
   ```

3. 注册后用 `external.chatElectra.myApi(…)` 调用，用 `doc.external` 查帮助。
4. **导入 `.eext` 只能由用户在界面里做**（高级 → 扩展管理器 → 导入）。构建完成后告诉用户去导入，再用 `external.chatElectra.bridgeInfo()` 核对版本。

本仓库的插件源码在 [extension](../../../extension)，改动按 [AGENTS.md](../../../AGENTS.md) 的约定提交。

## 出处

嘉立创 EDA 专业版官方文档：[命令行客户端](https://prodocs.lceda.cn/cn/api/guide/cli.html) · [For AI](https://prodocs.lceda.cn/docs/cli-for-ai.md) · [扩展开发](https://prodocs.lceda.cn/cn/api/guide/how-to-start.html) · [register](https://prodocs.lceda.cn/cn/api/reference/pro-api.sys_externalapi.register.html)。整理于 2026-12-11，对照本机 JLCEDA Pro 4.1.128。这些网页没有固定版本号，所以没有进入带哈希的知识库。
