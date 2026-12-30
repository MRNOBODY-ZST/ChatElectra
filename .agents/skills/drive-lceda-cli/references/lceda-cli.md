# 嘉立创 EDA 专业版官方 CLI、MCP 与扩展开发：要点整理

这是三份官方文档的中文整理，按“要做什么”组织。

| 官方文档 | 地址 |
|---|---|
| 命令行客户端 CLI | <https://prodocs.lceda.cn/cn/api/guide/cli.html> |
| For AI：命令行客户端（英文，面向 Agent） | <https://prodocs.lceda.cn/docs/cli-for-ai.md> |
| 扩展开发：如何开始 | <https://prodocs.lceda.cn/cn/api/guide/how-to-start.html> |
| `SYS_ExternalApi.register()` | <https://prodocs.lceda.cn/cn/api/reference/pro-api.sys_externalapi.register.html> |

整理日期 2026-12-11，对照本机安装的 **JLCEDA Pro 4.1.128**。

**最重要的一条**：官方文档自己声明它可能落后于已安装的客户端。命令名、选项、API 签名、文件字段都会随版本变化。**以本机 `lceda-pro --help` 和 `doc` 命令族的输出为准**，本文件只帮你知道该去查什么。

## 目录

1. [三个概念](#1-三个概念)
2. [返回值怎么读](#2-返回值怎么读)
3. [命令速查](#3-命令速查)
4. [会话管理](#4-会话管理)
5. [invoke：在编辑器里执行代码](#5-invoke在编辑器里执行代码)
6. [查 API 文档](#6-查-api-文档)
7. [写入之后要等什么](#7-写入之后要等什么)
8. [坐标、单位与角度](#8-坐标单位与角度)
9. [常用 API 分类](#9-常用-api-分类)
10. [画原理图](#10-画原理图)
11. [做 PCB 与自动布线](#11-做-pcb-与自动布线)
12. [导出与文件读写](#12-导出与文件读写)
13. [下单接口](#13-下单接口)
14. [直接写工程文件](#14-直接写工程文件)
15. [作为 MCP 服务器](#15-作为-mcp-服务器)
16. [扩展开发与 register](#16-扩展开发与-register)
17. [故障排查](#17-故障排查)

## 1. 三个概念

| 概念 | 含义 |
|---|---|
| **会话（session）** | 一个编辑器窗口就是一个会话。`open` 创建会话并返回 `sessionId`。用户自己在界面里打开的窗口也是会话。 |
| **调用（invoke）** | 在指定会话里执行一段 JavaScript，可以调用全部扩展 API。 |
| **桥接服务** | 客户端进程提供的本地服务，`lceda-pro` 命令通过它与编辑器通信。同一时刻只有一个桥接生效。 |

- 只有**桌面客户端**支持，版本 V4.1.70 及以上。浏览器和在线版不支持。
- `lceda-pro` 这一个可执行文件既启动图形界面，也提供命令行。Windows 默认在 `C:\Program Files\lceda-pro\lceda-pro.exe`。
- `--help`、`doctor`、`doc api`、`doc format`、`format validate` 不需要编辑器在运行。其余命令需要。

## 2. 返回值怎么读

所有命令返回同一种 JSON：

```json
{ "ok": true, "value": {}, "logs": [], "durationMs": 12 }
```

失败时：

```json
{ "ok": false, "error": { "code": "EXECUTION_ERROR", "message": "..." } }
```

两层检查，缺一不可：

1. 顶层 `ok`：命令有没有执行成功。
2. 对 `invoke`，`ok:true` **只表示 JavaScript 跑完了**，不表示里面的操作成功。还要看 `value` 里的业务结果。官方建议在自己的代码里校验结果，不满足就主动 `throw`，让失败体现在顶层。

## 3. 命令速查

| 目的 | 命令 |
|---|---|
| 看全部命令 | `lceda-pro --help` |
| 模糊搜索命令 | `lceda-pro --search <关键词>` |
| 看某个命令的用法 | `lceda-pro <command> --help` |
| 探测编辑器是否在运行 | `lceda-pro doctor` |
| 打开窗口 | `lceda-pro open [--path <工程>] [--headless <bool>]` |
| 列出会话 | `lceda-pro session list` |
| 关闭会话 | `lceda-pro session close --session <id> [--destroy]` |
| 强制结束会话 | `lceda-pro session abort --session <id>` |
| 查询、切换运行模式 | `lceda-pro mode query`、`lceda-pro mode switch --target <offline\|half_offline>` |
| 执行 JS | `lceda-pro invoke --session <id> --code "…" [--args '<json>'] [--timeout <ms>]` |
| 从文件执行 JS | `lceda-pro invoke --session <id> --code-file <文件>` |
| 列出会话已知的扩展 | `lceda-pro functions --session <id>` |
| 列出 API 类 | `lceda-pro doc api` |
| 看类的方法 | `lceda-pro doc api --class-name <类>` |
| 看方法签名 | `lceda-pro doc api --class-name <类> --method-name <方法>` |
| 看扩展注册的接口 | `lceda-pro doc external --session <id> [--class-name <组>] [--method-name <接口>]` |
| 看文件格式类型 | `lceda-pro doc format [--class-name <类型>]` |
| 校验生成的工程文件 | `lceda-pro format validate --file <文件> [--lenient]` |
| 作为 MCP 服务器 | `lceda-pro --mcp stdio` 或 `lceda-pro --mcp http --port 3030 …` |

`doctor` 的关键字段：`connected` 为 `false` 表示没有编辑器在运行；`versionMatch` 为 `false` 时重启编辑器，仍不行就升级客户端。

**PowerShell 抓不到本程序的标准输出**。`$x = & lceda-pro --help` 和 `& lceda-pro --help > out.txt` 都得到空内容。用 Git Bash，或在 PowerShell 里接 `| Out-String`，或用 `Start-Process -Wait -RedirectStandardOutput`。

## 4. 会话管理

```bash
lceda-pro open                                   # 空编辑器，可见窗口
lceda-pro open --path "C:/…/MyBoard/MyBoard.eprj3"   # 打开工程
lceda-pro open --headless true                   # 隐藏窗口
lceda-pro session list
```

`open` 返回 `sessionId`、`renderId`、`path`、`headless`。`session list` 的每一项有 `sessionId`、`status`、`headless`、`origin`（`cli` 或 `user`）、`path`、`title`。

规则：

- **打开工程不会打开里面的图页。** 操作文档层图元或自动布线之前，要先 `DMT_EditorControl.openDocument()` 打开目标原理图页或 PCB，再等 `waitForDocumentReady()`。
- `session close` 对 CLI 打开的可见窗口只结束会话、保留窗口；加 `--destroy` 才连窗口一起关。脚本里循环 `open` 时每次都要 `--destroy`，否则每次泄漏一个完整的编辑器窗口。
- **用户自己打开的会话属于用户。** 关闭它会销毁窗口，里面可能有未保存的编辑。除非用户明确要求，不要 `close` 或 `abort` 用户的会话。`origin` 字段是 `user` 的就是这种。
- `session abort` 是最后手段，会丢失未保存的编辑。
- `.eprj3` 文件夹工程与编辑器双向同步：编辑器保存后磁盘立即更新，磁盘上的修改编辑器也会重新读入。

### Mac 隐藏窗口清理

专业版 4.1.148 上，关闭最后一个离线测试会话后，测试启动的 `--owner` 进程可能仍在运行。此时 `doctor` 可以显示 `connected=true`，但从访达打开应用没有出现窗口。单独看到 `connected=true` 或 `resultChannel=null` 都不足以判断需要退出。

1. 启动测试前记录 EDA 进程和已有会话，保存每次 `open` 返回的 `sessionId`。只关闭本次创建且无需保留的测试窗口。
2. 重新检查进程、`doctor` 和 `session list`。仅当进程可确认为本次测试启动、所有会话都属于本次测试且均已关闭、没有其他调用或在途作业时，才可用同一可执行文件的 `stop` 正常退出后台宿主。`stop` 影响整个应用。存在用户窗口、既有宿主或归属不明时保留进程。
3. 如需恢复桌面窗口，待该宿主正常退出后用 `open '/Applications/嘉立创EDA(专业版).app'` 启动。核对 `doctor` 和 `session list`，确认目标标题、`status=alive` 和 `headless=false`。不要通过切换全局模式或清除配置排障。

### 运行模式与工程存储

先查 `open --help`。Mac 4.1.148 本地临时工程可用 `open --headless true --mode offline --path <工程>`，仅作用于该测试会话。隐藏窗口默认仍继承宿主运行模式，在线模式可能将文件路径交给在线导入流程。核返回的窗口、模式和实际工程。旧版没有单会话选项时先查 `mode query`，仅在已确认的本地模式测试。不要自动切换全局模式。

工程存储目录：半离线、全离线模式下数据目录在 `%USERPROFILE%\Documents\LCEDA-Pro`，其中 `config.json` 的 `APP_PROJECT_DIR` 是工程目录列表。`SYS_FileSystem` 系列接口**只能读写这些目录及其子目录**，脚本里用 `eda.sys_FileSystem.getProjectsPaths()` 获取。

## 5. invoke：在编辑器里执行代码

```bash
lceda-pro invoke --session <id> --code "return 1 + 1"
lceda-pro invoke --session <id> --args '{"designator":"R1"}' --code 'return __CLI__.args.designator'
lceda-pro invoke --session <id> --code-file probe.js
```

| 选项 | 说明 |
|---|---|
| `--session` | 会话 ID，必填 |
| `--code` | 代码片段。超过操作系统命令行长度限制（Windows 约 32 KB）时，CLI 启动前就失败，报 `ENAMETOOLONG`，没有 JSON 返回 |
| `--code-file` | 从文件读代码，`-` 表示标准输入。较长或生成的代码都用它 |
| `--args` | JSON **对象**，代码里用 `__CLI__.args` 读取。不是对象会报 `INVALID_ARGS`；省略时 `__CLI__.args` 是 `undefined` |
| `--timeout` | 毫秒，1 到 86400000，默认 60000 |
| `--ext-uuid` | 扩展 ID，默认 `eda`（编辑器内置，拥有完整权限）。只有调用其他扩展注册的函数时才需要指定 |

代码约定：

- 代码是一个**异步函数体**。用 `return` 返回结果，可以直接用 `await`。返回值会被序列化成 JSON。
- **每次 invoke 都是全新的函数体，变量不会保留到下一次调用。** 需要的上下文每次重新取，或用 `--args` 传进去。
- 路径统一用正斜杠：`C:/Users/…`。
- **超时不会中断代码。** 到时后 CLI 返回 `REQUEST_TIMEOUT` 并停止等待，编辑器里的代码可能还在跑，迟到的结果被丢弃。所以超时后不要立刻重发会产生副作用的调用，先查状态。
- 器件数量多时分批调用，每批 20 到 25 个。

## 6. 查 API 文档

扩展 API 有几百个类。文档按“先列类、再看方法、最后看签名”三步查，不要凭记忆写签名。

```bash
lceda-pro doc api                                              # 全部类
lceda-pro doc api --class-name DMT_Project                     # 这个类的方法
lceda-pro doc api --class-name DMT_Project --method-name createProject   # 完整签名
lceda-pro doc api --class-name EPCB_LayerId                    # 枚举的取值
```

- 类、接口、对象类型、枚举共用一个入口，`--class-name` 都接受。
- 返回里的 `callPath` 是这个类在 `eda` 对象上的属性名。`DMT_Project` 的 `callPath` 是 `dmt_Project`，所以调用写成 `eda.dmt_Project.createProject(...)`。
- 每个方法都附带可直接运行的示例代码，官方说这是了解用法最快的途径。
- 官方网页上的示例可能过时。网页与 `doc api` 不一致时信 `doc api`。

类名前缀：

| 前缀 | 领域 |
|---|---|
| `DMT_` | 文档树、工程、板、原理图、PCB、编辑器控制 |
| `SCH_` | 原理图图元、DRC、网表、制造数据 |
| `PCB_` | PCB 图元、DRC、制造数据、层、网络 |
| `LIB_` | 器件库 |
| `SYS_` | 文件系统、对话框、窗口、设置、环境、消息总线 |
| `E*_` | 枚举 |

扩展注册的接口用 `doc external` 查，它需要一个会话：

```bash
lceda-pro doc external --session <id>                          # 有哪些组
lceda-pro doc external --session <id> --class-name chatElectra # 这个组的接口
```

## 7. 写入之后要等什么

写入是异步的。返回 `ok` 只表示变更进了队列，不表示已经落盘，也不表示画布已经更新。有**四种不同的等待接口**，按下一步依赖什么来选，不要混用，也不要用固定延时代替。

| 下一步要做什么 | 等待接口 |
|---|---|
| 读磁盘上的 `.eprj3` 文件、关闭工程、交给其他进程 | `await eda.sch_SourceDocument.waitForPersistReady({ projectId })` |
| 读网表、跑 DRC、区域查询、截图（依赖画布重建） | `await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 })` |
| `createProject`、`openProject` 之后读工程树 | `await eda.dmt_Project.waitForReady()` |
| `openDocument` 之后操作这个标签页 | `await eda.dmt_EditorControl.waitForDocumentReady(tabId)` |

细节：

- 落盘链和画布链相互独立。等了其中一个不代表另一个完成。
- 先批量写，再统一等一次。每写一步就等一次只会加重负担。
- `waitForAllDocsConsistent` **只在原理图编辑器处于激活状态时可用**。PCB 编辑器激活时它返回 `ok:false`、`timeout:false`、耗时 0，意思是“不可用”，不是“超时”。
- `waitForPersistReady` 的 `timeoutMs` 默认 30000，最大 120000。返回 `PERSIST_TIMEOUT` 可以加大超时重试；`PERSIST_FAILED` 是真失败；云工程返回 `{ notApplicable: true }`，算成功。
- 不想阻塞时用 `getPersistState({ projectId })` 轮询：`pendingDocs` 为空且 `pendingManifest` 为 `false` 表示空闲。
- 网表、DRC、区域查询通常约一秒后刷新。写完马上读到旧快照不等于写入失败，等一下再读。

## 8. 坐标、单位与角度

| 领域 | 约定 |
|---|---|
| 原理图 | 单位 **10 mil**。原点在图纸左下角，Y 轴向上。A4 是 1170 × 825 |
| PCB | 单位 **mil**。`layerId` 1 是顶层，11 是板框层 |
| 角度 | API 以逆时针为正。原理图**文件**里 `COMPONENT.rotation` = (360 − API 角度) % 360。PCB 的 `COMPONENT.angle` 与 API 角度同向 |

层 ID 的完整取值用 `lceda-pro doc api --class-name EPCB_LayerId` 查。

## 9. 常用 API 分类

| 领域 | 类 | 常用方法 |
|---|---|---|
| 工程 | `DMT_Project` | `createProject` `openProject` `getCurrentProjectInfo` `waitForReady` |
| 板、图 | `DMT_Board` `DMT_Schematic` `DMT_Pcb` | `createBoard` `createSchematic` `getAllBoardsInfo` |
| 编辑器 | `DMT_EditorControl` | `openDocument` `waitForDocumentReady` `zoomToAllPrimitives` `getCurrentRenderedAreaImage` |
| 器件库 | `LIB_LibrariesList` `LIB_Device` | `getSystemLibraryUuid` `search` |
| 原理图 Source | `SCH_SourcePrimitiveComponent` `SCH_SourcePrimitiveWire` `SCH_SourcePin` | `add` `addNetFlag` `update` `remove` `get` `getGeometry` |
| 原理图文档层 | `SCH_PrimitiveComponent` `SCH_PrimitiveWire` | `create` `createNetFlag` `modify` `getAllPinsByPrimitiveId` |
| 原理图检查与导出 | `SCH_Drc` `SCH_ManufactureData` | `check` `getNetlistFile` `getBomFile` `getPngFile` |
| 原理图文档 | `SCH_Document` `SCH_SourceDocument` | `save` `waitForAllDocsConsistent` `waitForPersistReady` `getPersistState` |
| PCB 图元 | `PCB_PrimitiveComponent` `PCB_PrimitiveLine` `PCB_PrimitivePolyline` | `create` `modify` |
| PCB 文档 | `PCB_Document` | `save` `importChanges` `startAutoRouting` `getAutoJobStatus` `getAutoJobLog` `cancelAutoJob` `zoomToBoardOutline` |
| PCB 检查与导出 | `PCB_Drc` `PCB_ManufactureData` `PCB_Net` | `check` `checkDetailed` `getGerberFile` `get3DFile` `getAllNetsName` |
| 文件 | `SYS_FileSystem` | `saveFileToFileSystem` `readFileFromFileSystem` `listFilesOfFileSystem` `deleteFileInFileSystem` `getProjectsPaths` |
| 环境 | `SYS_Environment` | `isClient` `isHalfOfflineMode` `getEditorCurrentVersion` |
| 上层接口 | `SYS_ExternalApi` | `register` |

这张表只告诉你去哪个类里找。用之前逐个用 `doc api` 确认签名。

## 10. 画原理图

两套 API，官方推荐第一套：

| | Source 类（`SCH_Source*`） | 文档层类（`SCH_Primitive*`） |
|---|---|---|
| 要不要先打开图页 | 不要，按名字定位 | 要，作用于当前打开的文档 |
| 速度 | 快，不触发重绘 | 慢，依赖渲染 |
| 导线端点 | **不合并、不吸附**，端点必须与引脚坐标完全一致 | 相邻线段会被编辑器自动合并 |
| 定位参数 | 每次调用都传 `projectId`、`schematicName`、`pageName` | 当前文档 |

Source 层没有“当前页”的概念。`pageName` 是图页的**名字**，不是 UUID。这三个值从 `eda.dmt_Project.getCurrentProjectInfo()` 取。

基本流程：

1. `createProject` → `openProject` → `waitForReady` → `getCurrentProjectInfo`。
2. `LIB_Device.search()` 搜器件。半离线模式下系统库完整可用，带立创商城编号、封装和 3D 模型。
3. `sch_SourcePrimitiveComponent.add({...ctx, libraryUuid, name, x, y, designator, rotation, mirror})` 放器件。
4. `sch_SourcePin.getGeometry({...ctx, primitiveId})` 读引脚连接点。**引脚坐标只能读回，不要自己推算。**
5. `sch_SourcePrimitiveComponent.addNetFlag(...)` 放电源、地标识，类型有 `Power`、`Ground`、`AnalogGround`、`ProtectGround`。
6. `sch_SourcePrimitiveWire.add({...ctx, line:[x1,y1,x2,y2,…]})` 画导线。
7. `waitForPersistReady` 和 `waitForAllDocsConsistent`，然后 `sch_Drc.check`。

导线规则：

- 每一段必须水平或垂直。
- 端点必须精确落在引脚连接点上。
- T 形连接要先把已有导线拆成两段。导线只是从引脚上穿过不算连接。

放器件的注意点：

- `add` 的 `x`、`y` 是器件的**锚点**，不是本体中心。
- 不要在 `properties` 里传内部键（`Symbol`、`Device`、`Footprint`、`Unique ID` 等），会被拒绝。把 `get` 的结果写回前先去掉它们。
- 用文档层 API 时，官方推荐的顺序是 `create()` → 读属性快照 → 在同一次 `modify()` 里写回 `designator` 和 `otherProperty`。

原理图 DRC：`eda.sch_Drc.check(strict, userInterface, includeVerboseError)`。`strict` 目前统一传 `true`；`userInterface` 在脚本里传 `false`；第三个参数传 `true` 返回违规明细数组，传 `false` 只返回是否全部通过。

## 11. 做 PCB 与自动布线

流程：打开 PCB 并等就绪 → 画板框 → 从原理图导入变更 → 摆放器件 → 布线 → DRC。

```javascript
const tab = await eda.dmt_EditorControl.openDocument(pcbUuid);
await eda.dmt_EditorControl.waitForDocumentReady(tab);
// 板框层是 11
const poly = eda.pcb_MathPolygon.createPolygon([40, -340, 'L', 400, -340, 400, -120, 40, -120, 40, -340]);
await eda.pcb_PrimitivePolyline.create('', 11, poly, 10, false);
// 相当于界面里的“设计 - 导入变更”；force=true 跳过确认框
await eda.pcb_Document.importChanges(undefined, true);
```

- `importChanges` 只在 PCB 与原理图同属一个 Board 时有效。
- 器件位置要调用方自己算，再用 `PCB_PrimitiveComponent.create()` 或 `modify()` 放置。
- 先用 `getAll(...)` 读现状再增量修改，不要假设板子是空的。
- 批量修改可以用 `pcb_Document.beginCommandGroup` / `commitCommandGroup` / `rollbackCommandGroup`，失败时整批撤销。
- **PCB 和 DMT 的 Source 类在 `doc api` 里没有可调用签名**（标记为 alpha 或不在帮助命名空间里）。用之前必须在已安装客户端上确认，不要从文档抄签名。

**自动布线是作业模型**：`startAutoRouting` 立即返回 `{ jobId }`，然后轮询。

| 接口 | 返回 |
|---|---|
| `eda.pcb_Document.startAutoRouting(options)` | `{ jobId }` |
| `eda.pcb_Document.getAutoJobStatus(jobId)` | `state`（`queued`、`running`、`completed`、`canceled`、`failed`）、`progress`、`error`、`partial` |
| `eda.pcb_Document.getAutoJobLog(jobId)` | `{ logs, result, progress }` |
| `eda.pcb_Document.cancelAutoJob(jobId)` | 取消 |

- `state: 'completed'` 时核 `partial`、`error`、实际副本和写集。只完成部分网络时不保存。客户端超时不能推断宿主已取消，先用原作业 ID 查状态。
- 官方推荐极速引擎：`optimization: 2`（`EPCB_AutoRoutingOptimization.ULTRA_FAST`）。极速引擎下 `RoutingNets`、`cornerStyle`、`layers`、`ignoreNets` **不生效**，布线范围由 `engineConfig.classes` 和 `skipNets` 决定；层字段无效会在返回 `jobId` 之前报 `INVALID_PARAM`。
- 轮询的延时用 `eda.sys_Timer.setTimeoutTimer(名字, 毫秒, 回调)`。

PCB DRC：`eda.pcb_Drc.check(true, false, false)` 返回是否全部通过，不通过时 `eda.pcb_Drc.checkDetailed()` 返回明细。PCB DRC 除几何规则外还会做原理图与 PCB 的网表比对。

## 12. 导出与文件读写

导出接口返回 `File` 或 `Blob`。

| 要导出什么 | 接口 |
|---|---|
| 原理图网表 | `eda.sch_ManufactureData.getNetlistFile(名称, 'Protel2')` |
| BOM | `eda.sch_ManufactureData.getBomFile(名称, 'csv' \| 'xlsx')`，PCB 侧有同名接口 |
| 原理图整页 PNG | `eda.sch_ManufactureData.getPngFile(名称, { width })` |
| 当前画面截图 | `eda.dmt_EditorControl.getCurrentRenderedAreaImage(tabId)` |
| Gerber | `eda.pcb_ManufactureData.getGerberFile(名称)` |
| 贴片坐标 | `eda.pcb_ManufactureData.getPickAndPlaceFile(名称, 'csv')` |
| STEP | `eda.pcb_ManufactureData.get3DFile(名称, 'step', …)` |

方法名用 `doc api --class-name PCB_ManufactureData` 确认。

写文件：

```javascript
const ok = await eda.sys_FileSystem.saveFileToFileSystem('C:/…/projects/MyBoard/out/', file);
```

- `uri` 以 `/` 结尾表示目录，否则是完整文件名。
- **没有覆盖参数。** 目标文件已存在时拒绝写入并返回 `false`。重名改用新路径。仅明确授权删除该文件并核对 URI 后才可调用 `deleteFileInFileSystem(uri)`。
- **每次写入都要检查返回的布尔值**，`false` 就是没写。
- 路径必须在 `getProjectsPaths()` 返回的目录之内，否则写入被拒绝或看不到。

要把文件内容通过 JSON 带回来，先用 `FileReader.readAsDataURL` 转成 Base64。

保存：`await eda.sch_Document.save()` 和 `await eda.pcb_Document.save()`。

## 13. 下单接口

`pcb_ManufactureData` 和 `sch_ManufactureData` 上有一组返回下单页面地址的接口：`getPcbOrderUrl()`、`getComponentsOrderUrl()`、`getSmtComponentsOrderUrl()`、`getLayoutOrderUrl()`、`get3DShellOrderUrl()`。

官方说明：

- 它们静默运行：不弹对话框，跳过 DRC，自动通过确认，生成订单数据。返回地址，或在不满足下单条件时返回 `undefined`。编辑器不会自动打开页面。
- 它们会为当前板子生成**真实的订单数据**。调用 `get*OrderUrl` 前须获生成订单数据的明确授权。只读咨询和普通文件导出不调用。打开页面、提交和支付各按已有授权范围处理。
- 不要用 `place*Order` 系列接口：它们是交互式的、处于 beta，参数留作后续开发。
- 不想触及账号时，导出 Gerber、BOM、贴片坐标交给用户同样可行。

## 14. 直接写工程文件

`.eprj3` 是文件夹工程：

```text
MyBoard/
├── MyBoard.eprj3              工程索引与元数据
├── sch/<原理图名>/<图页名>.esch2   图页源码
├── sch/<原理图名>/<原理图名>.ecfg  设计规则与配置
├── pcb/<PCB名>.epcb2           PCB 源码
└── panel/<面板名>.epan2        面板源码
```

`.esch2`、`.epcb2`、`.epan2` 每行一条记录：

```text
{"type":"<类型>","ticket":<逻辑时钟>,"id":"<16位小写hex>"}||{<载荷>}|
```

外壳与载荷用 `||` 分隔，行尾是 `|` 加 LF（不是 CRLF）。

**官方的态度是不建议 AI 直接读写这些文件**：编辑器与它们双向同步，并发写盘可能与编辑器冲突并损坏工程。优先通过 API 操作。确实要直接写时：

- 工程骨架用 API 创建，不要手写索引文件。
- 符号、封装、器件这些库文档从编辑器的实际导出里采集，不要手写。
- 字段定义用 `lceda-pro doc format --class-name <类型>` 逐字段查。
- 三条规则：`partId` 指向 SYMBOL 文档里 PART 行的 id；`id` 用文档内唯一的随机 16 位小写十六进制；`ticket` 文档内唯一，且器件的 `ticket` 小于它自己属性的 `ticket`。
- 写盘前用 `lceda-pro format validate --file <文件>` 校验。
- 写盘后等编辑器重载，再复核对象数量、DRC 和截图。

## 15. 作为 MCP 服务器

```bash
lceda-pro --mcp stdio                                   # 本地客户端，Claude Code、Codex 用这个
lceda-pro --mcp http --port 3030 --token <token> --host 127.0.0.1 --cors <origin>
```

`--mcp http` 默认绑定 `127.0.0.1:3030`。要在本机之外可用，必须显式指定 `--host` 并设置 `--token`。没有 token 的开放端口会把编辑器暴露给任何能访问它的客户端。

MCP 层有三个工具：

| 工具 | 作用 |
|---|---|
| `lceda-pro.help({path?})` | 列出命令或看某个命令的输入结构。第一次用先调它 |
| `lceda-pro.discover({query})` | 按关键词搜命令 |
| `lceda-pro.call({path, input})` | 执行命令 |

`path` 是用点连接的命令路径，例如 `session.list`、`doc.api`、`doc.external`、`invoke`。`input` 的键是驼峰写法，例如 `className`、`methodName`、`codeFile`。`args` 在 MCP 下必须是对象，数组会被拒绝。

```json
{ "path": "invoke",
  "input": { "session": "<id>", "code": "return eda.sys_Environment.getEditorCurrentVersion();", "timeout": 30000 } }
```

工具返回的是 JSON 文本，先解析再按第 2 节检查 `ok` 和业务结果。

## 16. 扩展开发与 register

扩展是一个独立的 JavaScript 脚本，运行在自己的作用域里，全部在客户端本地执行。主线程里 DOM、外部请求、本地文件系统等浏览器 API 受限，要通过扩展 API 提供的接口访问。

**搭环境**：需要 Git 和 Node.js（不低于 20.5.0）。

```bash
npx github:easyeda/easyeda-api-sdk my-extension
# 或
git clone --depth=1 https://gitee.com/jlceda/easyeda-api-sdk.git my-extension
cd my-extension && npm install
npm run build          # 产物在 build/dist/ 下，后缀 .eext
```

路径里不要有空格和非 ASCII 字符。

**`extension.json` 的关键字段**：

| 字段 | 说明 |
|---|---|
| `name` | 小写字母、数字、中划线，5 到 30 个字符 |
| `uuid` | 留空时首次 `npm run build` 自动生成 |
| `displayName`、`description`、`publisher`、`license` | 展示信息 |
| `version` | 语义化版本 `major.minor.patch`，每次构建前按需修改 |
| `engines.eda` | 支持的编辑器版本范围 |
| `entry` | 入口，默认 `./dist/index` |
| `headerMenus` | 在 `home`、`sch`、`pcb` 三个场景下的顶部菜单，每个菜单项的 `registerFn` 指向入口里导出的函数 |

入口源码默认是 `src/index.ts`。`.edaignore` 控制打包时排除的内容，语法同 `.gitignore`。

**导入扩展只能由用户在界面里操作**：V3 是“顶部菜单 → 高级 → 扩展管理器 → 导入”，V2 是“设置 → 扩展 → 扩展管理器 → 导入扩展”。Agent 做不了这一步，要告诉用户去做。

**注册上层接口**：

```typescript
eda.sys_ExternalApi.register(
  namespace: string,                       // 命名空间，如 'component'
  apiName: string,                         // 接口名，如 'placeComponent'
  callFn: (...args: any[]) => any | Promise<any>,
  help?: ISYS_ExternalApiHelp              // 可选的帮助元数据
): void
```

注册后在 invoke 的代码里用 `external.<namespace>.<apiName>(…)` 调用。`help` 里可以写 `title`、`description`、`params`（每项 `name`、`type`、`description`、`required`）和 `returns`，供 `eda.sys_Help.help('external', namespace, apiName)` 和 `lceda-pro doc external` 查询。

ChatElectra 就是这样注册的：命名空间 `chatElectra`，所以调用写成 `external.chatElectra.inspectBoard(__CLI__.args)`。

## 17. 故障排查

| 现象 | 处理 |
|---|---|
| 找不到 `lceda-pro` 命令 | 用可执行文件的完整路径，或把安装目录加入 PATH |
| `doctor` 返回 `connected:false` 或超时 | 没有编辑器在运行。打开客户端，或用 `open` 创建会话 |
| `doctor` 返回 `versionMatch:false` | 重启编辑器；仍然如此就升级客户端 |
| `invoke` 返回 `ok:true` 但没有预期结果 | `ok` 只表示代码跑完。检查 `value`、会话 ID，确认工程和文档已打开 |
| 写文件被拒绝或找不到 | 路径在允许的根目录之外。查 `getProjectsPaths()`，写到 `projects/<工程>/` 下 |
| `invoke` 超时 | 加大 `--timeout`，把大操作拆小。CLI 放弃等待后代码仍在运行 |
| `--code` 启动就失败，报 `ENAMETOOLONG` | 代码超过命令行长度限制，改用 `--code-file` |
| 文件格式字段与示例对不上 | 示例可能过时，在已安装客户端上重查 `doc format --class-name <类型>` |
| 帮助输出与文档不一致 | 信本机 `--help` |
| PowerShell 里输出是空的 | 见第 3 节，改用 Git Bash 或 `| Out-String` |
| 裸编辑器报 `COMMAND_SPACE_NOT_READY` | 通过 `invoke` 调 `eda.sys_Help.help('external','chatElectra','inspectBoard')` 核对元数据，或直接调 `external.chatElectra.bridgeInfo()` |
