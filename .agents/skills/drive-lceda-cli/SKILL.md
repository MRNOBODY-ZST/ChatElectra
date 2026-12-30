---
name: drive-lceda-cli
description: 查嘉立创 EDA 专业版 CLI 与 stdio MCP 调用、会话、扩展注册、导出及超时。核 get*OrderUrl 生成订单数据的权限。板级验收用对应专项。
---

# 使用嘉立创 EDA 专业版官方 CLI

读板、截图、飞线、摆件及布线副本优先用[工作台与 ChatElectra](references/workbench.md)的绑定和验收流程。原生 API 用于补齐插件未覆盖的动作。画铜和验线前先看[布线风格](../pcb-routing-style/SKILL.md)。

## 绑定会话与 API

1. 先核 `tools/list` 的实际名称和大小写。Mac 4.1.148 可返回 `LCEDA-Pro.*`，不要靠重试写入探测。项目 stdio MCP 用 `lceda-pro.discover({query})` 找命令，`lceda-pro.help({path})` 查本机签名，`lceda-pro.call({path,input})` 调用。以当前版本为准。
2. 查 `doctor.connected` 和 `session.list`，按 `origin/path/title` 选中会话，每次带 `sessionId`，重核工程、文档 UUID。用 `open` 新开可见窗口时设 `headless:false`。未经明确要求，不关闭或中止 `origin=user` 会话。仅清理自己创建且已持久化、不需保留的窗口。
3. 在 Mac 上首次启动隐藏测试前记录宿主进程与会话。结束时按[隐藏窗口清理](references/lceda-cli.md#mac-隐藏窗口清理)复查，避免只关测试窗口，留下没有可见窗口的后台进程。
4. `doc.api` 传 `className/methodName`，按返回的 `callPath` 调用，如 `eda.pcb_Drc.check`。插件接口用 `doc.external`，传 `session` 和 `className:"chatElectra"`。

`invoke` 输入示例：

```json
{"session":"<id>","code":"return await external.chatElectra.inspectBoard(__CLI__.args);","args":{"boardId":"<PCB-UUID>"}}
```

每次都是独立异步函数体。用对象 `args` 传数据，返回可序列化值，长代码用 `codeFile`。`ok:true` 仅表明代码执行完，另验 `value`。超时后代码可能仍在运行，**先查作业和实物，避免重复写入**。

## 写入、等待与复核

| 下一步 | 在代码里调用 |
|---|---|
| 读磁盘上的工程文件、关闭工程 | `await eda.sch_SourceDocument.waitForPersistReady({ projectId })` |
| 原理图批量写完，读网表、跑 DRC 或截图 | `await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 })` |
| 刚创建或打开工程，要读工程树 | `await eda.dmt_Project.waitForReady()` |
| 刚打开一个文档，要操作这个标签页 | `await eda.dmt_EditorControl.waitForDocumentReady(tabId)` |

`waitForAllDocsConsistent` 仅对活动原理图适用，PCB 返回 `ok:false, timeout:false` 时改核 PCB 作业状态。打开工程后仍须 `openDocument` 并等目标标签就绪。`startAutoRouting` 返回 `jobId`，轮询 `getAutoJobStatus`，核 `state`、`partial` 和 `error`。`completed` 仍可能只完成部分网络。仅完整结束后按[副本验收](../review-route-copy/SKILL.md)核写集，再决定是否保存。回报实际会话、工程与文档、API、对象回读或 DRC、未验证项。

- 原理图坐标单位 10 mil，PCB 为 mil，层 1 顶层、11 板框。不要并发手改 `.eprj3`。
- 本地副本重开后，可用 `python -B .agents/skills/drive-lceda-cli/scripts/check_saved_lines.py board.epcb2 readback.json` 只读核对铜层直线。回执的 `initial` 放同板 `inspectBoard` 结果，`region` 放同一区域覆盖整板的 `inspectRegion` 所有分页。逐 ID 比对网、层、锁定、宽度、两端，浮点容差 1e-9 mil。退出 0 为直线匹配，1 为差异，2 为资料或格式需复核。弧线、焊盘、铜区及连通性另验。4.1.128 的本地样本中，无尾竖线的末记录直接追加换行后，重开漏读该线。保留原始字节，用副本复核。
- 圆形非镀孔与直线的 `safeClearance` 数值可疑时，用[只读标度核对](references/drc-scale.md)比较同板几何和规则。保留原始告警。
- `saveFileToFileSystem` 只写 `eda.sys_FileSystem.getProjectsPaths()` 允许的目录，使用正斜杠。重名会返回 `false`，改用新路径。`get*OrderUrl` 会生成真实订单数据，先确认用户授权。
- [CLI 参考](references/lceda-cli.md)按需查第 12 节文件读写、第 16 节扩展构建与 `eda.sys_ExternalApi.register`、第 17 节故障排查。导入 [extension](../../../extension) 构建的 `.eext` 后用 `bridgeInfo()` 核对版本。

## 出处

嘉立创 EDA 专业版官方文档：[命令行客户端](https://prodocs.lceda.cn/cn/api/guide/cli.html) · [For AI](https://prodocs.lceda.cn/docs/cli-for-ai.md) · [扩展开发](https://prodocs.lceda.cn/cn/api/guide/how-to-start.html) · [register](https://prodocs.lceda.cn/cn/api/reference/pro-api.sys_externalapi.register.html)。整理于 2026-12-11，对照本机 JLCEDA Pro 4.1.128。这些网页没有固定版本号，所以没有进入带哈希的知识库。
