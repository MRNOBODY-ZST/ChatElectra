# 通过 MCP 操作嘉立创 EDA 编辑器

ChatElectra 0.10.0 和工作台 1.13.0 在 Mac 版嘉立创 EDA 专业版 4.1.148.7025a4ca 上完成了离线实测。13 个新工具可以切换图页和预览、设置对象过滤与图层显示、启动等长工具，也可以按当前菜单名称查找命令。

[按页面查命令 CSV](evidence/editor-0100/commands.csv) · [实测记录 JSON](evidence/editor-0100/live.json) · [插件注册入口](../extension/src/index.ts) · [工作台工具定义](../companion/workbench_mcp.py)

## 选择连接

- 通过官方 MCP 或工作台，两种扩展都提供下表的 13 个方法。普通版与私有版使用同一个扩展 UUID。下方离线实测记录对应合并前的普通版构建。
- 仓库的 `chatelectra_online` 默认连接[本机 Agent](../.agents/skills/chatelectra-agent/SKILL.md)。私有版从 0.16.0 起，在 `online_sessions` 核对权限后以 `online_call` 调用下表的插件方法。只读连接提供目录、切页、预览、菜单搜索及三项过滤与图层检查。另六项需要目标窗口已授权工程操作。`runEditorCommand` 还需唯一的 `requestId`，请求结果未知时先回读。启用工程操作后，编辑命令可能直接修改当前文档。
- [普通版手动配对](../companion/ONLINE.md)在这 13 项中仅提供上述 7 项查询和导航。允许写入副本不会增加编辑器权限。

私有版调用示例

```json
{"name":"online_call","arguments":{"session":"<session>","method":"setPourVisibility","args":{"boardId":"<pcb>","visible":false}}}
```

如需在副本上实际修改走线，另用私有版的[量长、预览和补长](../.agents/skills/chatelectra-agent/references/length-tuning.md)。`pcbTuning` 负责查询和启动交互工具。

## 第一次调用普通版工作台

在仓库根目录执行以下命令。构建需要 Node.js 22 或更新版本，工作台需要 Python 3.11 或更新版本。

```sh
npm --prefix extension ci
npm --prefix extension run build
npm --prefix extension run smoke -- --discovery-only
```

扩展管理器导入 `extension/build/chatelectra-bridge-0.10.0.eext` 并启用。在目标窗口查看 ChatElectra 的桥接状态。官方 stdio 调用在本机未打开 WebSocket 外部交互权限的情况下已经验证。已运行的 Harness 需要重新加载项目配置才能看到新增工具。

项目的 Codex 和 Claude Code 配置通过 [启动脚本](../extension/scripts/start-mcp.mjs) 识别 Mac 应用内的 `LCEDA-Pro` 和本机 Python。非标准安装路径可设 `CHATELECTRA_LCEDA_CLI` 和 `CHATELECTRA_PYTHON`。本机官方 MCP 公布的工具名为 `LCEDA-Pro.help`、`LCEDA-Pro.discover`、`LCEDA-Pro.call`，工作台按实际名称调用。Windows 仍兼容小写名称。

1. 在 `chatelectra_workbench` 用 `list_visible_eda_sessions` 核对窗口的标题、路径和 session。
2. 调用 `list_editor_pages`，只传 `session`。记下 `projectId`、`pages` 和 `active`。未激活设计页时 `active` 可为 null。
3. 传 `session`、`projectId` 和目标 `documentId` 调用 `switch_editor_page`。PCB 编辑页的 `documentId` 就是后续板级工具需要的 `boardId`。原理图必须使用图页 UUID。
4. 先读目标状态，再指定要改变的字段。工具超时或返回未确认时，先检查当前页面与实际结果，避免再次切换或重复修改。

## 13 个工具

工作台每次都需要 `session`。使用官方 `invoke` 时，把 `session` 放在调用外层，其余参数作为一个对象传给 `external.chatElectra` 下的对应方法。以下各行只列业务参数。

| 工作台工具 | 插件方法 | 参数与回读 |
|---|---|---|
| `list_editor_pages` | `listEditorPages` | 可选 `projectId`。返回工程图页、可核对归属的标签、分屏和活动页 |
| `switch_editor_page` | `switchEditorPage` | `projectId` 加 `documentId`、`tabId`、`direction` 三选一。方向为 `next` 或 `previous`，按分屏顺序循环 |
| `open_pcb_preview` | `openPcbPreview` | `projectId`、`boardId`、`mode` 取 `2d` 或 `3d`。用源板 UUID 切回编辑画布 |
| `inspect_pcb_filters` | `inspectPcbFilters` | `boardId`。返回各类对象支持的 `visible` 和 `selectable` 维度 |
| `set_pcb_filters` | `setPcbFilters` | `boardId`、`filters`。各项指定 `key` 和至少一个可用维度。回读 `changes` 和最终状态 |
| `set_pour_visibility` | `setPourVisibility` | `boardId`、`visible`。独立检查 `pourDisplay.outline`、`pourDisplay.filled` 和原可选状态 |
| `inspect_schematic_filters` | `inspectSchematicFilters` | `projectId`、`documentId`。检查 `panelSynced` 和 17 项选择过滤 |
| `set_schematic_filters` | `setSchematicFilters` | `projectId`、`documentId`、`filters`。每项为 `key` 和 `selectable`。同一窗口内所有原理图页共享 |
| `inspect_pcb_layers` | `inspectPcbLayers` | `boardId`。返回活动层和已启用的可切换层，包括显隐和锁定状态 |
| `set_pcb_layers` | `setPcbLayers` | `boardId` 加 `activeLayerId` 或 `layers`，也可一起给。各项为 `id` 和 `visible`。回读活动层、显隐和锁定状态 |
| `pcb_tuning` | `pcbTuning` | `boardId`、`action`。按下节指定 `nets` 或 `settings` |
| `list_editor_commands` | `listEditorCommands` | `projectId`、`documentId`。可选 `query`、`offset`、`limit`，每页最多 100 条。按 `hasMore` 和 `nextOffset` 翻页 |
| `run_editor_command` | `runEditorCommand` | `projectId`、`documentId`、精确 `command`。当 `requiresConfirmation` 为真，核对范围并获准后，`confirm` 必须等于同一个命令 ID |

### 隐藏铺铜，保留导线可选

下例每个对象分别是一次工作台工具调用。换成当前窗口回读的标识。先记下 `POUR` 的原值，恢复时传原值。显示变化不触发重铺。过滤可能清空选区，器件显隐可能连带属性与丝印。检查 `changes` 可看到实际联动。

```json
[
  {"name":"inspect_pcb_filters","arguments":{"session":"<session>","boardId":"<pcb>"}},
  {"name":"set_pour_visibility","arguments":{"session":"<session>","boardId":"<pcb>","visible":false}},
  {"name":"set_pcb_filters","arguments":{"session":"<session>","boardId":"<pcb>","filters":[{"key":"TRACK","selectable":true},{"key":"VIA","selectable":false}]}},
  {"name":"set_pcb_layers","arguments":{"session":"<session>","boardId":"<pcb>","activeLayerId":2,"layers":[{"id":3,"visible":false}]}}
]
```

这里的 2 和 3 是测试板的底层和顶层丝印。其他工程先读层表。图层切换或过滤可更新 `LAYER`、`PRIMITIVE` 等展示记录，宿主可能同步到文件。只改显示也应得到目标文档的操作授权。

### 核查与启动差分等长

```json
[
  {"name":"pcb_tuning","arguments":{"session":"<session>","boardId":"<pcb>","action":"inspect","nets":["USB_P","USB_N"]}},
  {"name":"pcb_tuning","arguments":{"session":"<session>","boardId":"<pcb>","action":"differential","settings":{"corner":"line45","singleSide":true,"gapMil":40,"minAmplitudeMil":10,"additionalLengthMil":20}}}
]
```

- `inspect` 查询已定义的差分对、等长组以及附加网名。返回 `differenceMil`、`spreadMil` 和整网长度。缺失或重复的网长记为 null。多分支整网长度不能直接用作指定两焊盘间的电气时延。
- `single` 和 `differential` 分别启动单线与差分等长。`routeDifferential` 启动差分布线。省略 `settings` 沿用宿主设置。上例的数值仅供接口测试。
- 提供 `settings` 时需给出转角 `line45`、`line90` 或 `arc90`，单双侧 `singleSide`，相邻折返段间隙 `gapMil` 和最小振幅 `minAmplitudeMil`。折返间隙与 P/N 耦合间距分别控制。可再给出附加长度 `additionalLengthMil` 或目标总长 `targetLengthMil`，二者互斥。
- 进入 `drawing` 后仍需在画布点选目标走线，按 Tab 检查参数并完成交互。`cancel` 退出当前绘制工具，也可能影响手动启动的其他工具，不撤销已落下的导线。
- `toolVerified` 核对前端命令和场景。单线和差分等长的回读命令同为 `draw(snake_track)`，无法据此区分两种模式或独立核实每个数值。`settingsVerified` 与 `geometryVerified` 均为 false。调节后重新查询网长，检查实际路径、差分约束、飞线和 DRC。

### 搜索菜单和工具栏

```json
[
  {"name":"list_editor_commands","arguments":{"session":"<session>","projectId":"<project>","documentId":"<pcb>","query":"差分对等长"}},
  {"name":"run_editor_command","arguments":{"session":"<session>","projectId":"<project>","documentId":"<pcb>","command":"diffPairEqualLengthTuning"}}
]
```

查询支持中文名、英文名、菜单路径、命令 ID。优先用具有状态回读的专用接口。通用入口会重新枚举当前菜单并检查绑定、可用性和确认字段。它沿用编辑器自己的参数，不接收 JavaScript、DOM 选择器、事件名或自定义消息。

`state: "dispatched"` 仅表示已向前端发出命令。按钮还可能依赖选区、弹窗和交互工具，执行端需核对实际结果。`effect: "edit"` 可能直接作用于当前文档、文件或剪贴板，**不会自动建副本**。需保留原图时先进入已获授权的副本。自动布线及保存仍按[原生作业复核](../.agents/skills/review-route-copy/SKILL.md)操作。

## 实机覆盖与未开放项

在全新解压的 [TinyFPGA-BX 测试工程](../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/TinyFPGA-BX-LCEDA.zip) 上，使用离线隐藏窗口，依次通过工作台 stdio、官方 stdio 和实际安装的 EEXT 调用了 13 个新工具。窗口重建后再次确认插件为 0.10.0，公开 41 个方法，工作台共 38 个工具。

| 当前页面 | 枚举命令数 | 其中允许调用 | 允许调用且需确认 |
|---|---:|---:|---:|
| PCB | 422 | 378 | 145 |
| 原理图 | 255 | 231 | 101 |
| 2D 预览 | 67 | 56 | 6 |
| 3D 预览 | 69 | 58 | 11 |
| 跨页面按命令 ID 去重 | 488 | 441 | 158 |

同一命令可出现在多个页面。统计包含已有 SDK 能力和已安装扩展的菜单项，仅表示当时能枚举及允许派发的范围。未逐个执行 441 条命令。独立弹窗内部按钮、只在特定选区出现的右键项、封装库和其他编辑器未做全量覆盖。CSV 中 `runnable=0` 可筛出未开放项，包含禁用按钮、整板清线、原生自动布线、保存、云端操作、下单、脚本和其他扩展回调。单独验证了脚本命令、错误活动图页和未确认旋转均被拒绝。

- PCB 读到 35 类过滤项和 32 个可切换层。隐藏再恢复铺铜时边框和填充同步，可选状态保持。导线、过孔、顶层丝印、活动层和原理图导线过滤均完成往返。
- 调节与差分布线分别观测到 `draw(snake_track)` 和 `draw(difftrack)`，退出后均为 `dropdrag`。未落铜。工作台实测前后用 [canvasRecords 和 canvasDigest](../extension/src/board-copy.ts) 比较 1,723 条规范化画布记录，摘要相同。此前的探索和显示切换可改变文件元数据，未主张原始文件逐字节相同。
- 原测试板没有对应的差分对和等长组定义。在另一次独立解压的工程中临时创建测试差分对与等长组，回读 USB_P 为 604.784905 mil，USB_N 为 613.700066 mil，两个接口计算的差值均为 8.915161 mil。未验收布线质量或制造结果。

## 客户端实现与兼容性

只读分析应用包 `Contents/Resources/app/assets` 下的构建产物，未改动应用包，仓库不包含厂商 JavaScript 或图标。对应的具体版本是 `pro-ui/4.1.148.dfed3a40`、`pro-pcb/4.1.122.009fecd2`、`pro-api/0.3.117.5bee4478`。

| 控件 | 本版本的实现与校验 |
|---|---|
| 页签和预览 | 使用 SDK 分屏树与活动文档核对。实测 2D 标签以 `3d-` 开头，3D 以 `2d-` 开头，按类型 12 和 15 判断 |
| PCB 过滤 | 通过 `getTabIdAndDocType` 核对画布，`applyFilter` 分开设置 checked 和 visible，`pcb/editor/getPrimitiveObj` 回读全表。`pcb/getFilterConfig` 再核实铺铜的两个显示字段 |
| 图层 | 本机 SDK 的活动层查询未提供可用结果。用原生图层记录核对 active、visible 和 locked，再通过 SDK 切换与显隐 |
| 原理图过滤 | 读取 `selectableObjMap.SCH`，点击对应选择框后逐项核对面板与状态。只开放选择过滤 |
| 等长 | 默认参数走 `equalLengthTuning`。显式参数走 `toggle` 的蛇形工具，长度由 mil 转为宿主内部单位。监听目标标签的 `enablePcbMenuItem` 并读取 `getPcbScene`，不触发保存全局调节偏好的消息 |
| 其他命令 | 从当前渲染的 React 菜单配置和工具栏提取命令，按活动模式、隐藏及禁用条件过滤，通过 `doCommand_ui` 派发 |

内部消息、React 结构和页面模式没有公开稳定性保证。换客户端版本后，先核对适配器的读取结果，再在临时工程测试写入和恢复。遇到 `EDITOR_UI_UNAVAILABLE`、`EDITOR_BUSY` 或状态未确认时，应先检查窗口、版本、弹窗、选区及实际状态。
