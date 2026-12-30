# ChatElectra 工程验收辅助程序

工作台 1.13.0 新增 13 个[编辑器工具](../docs/LCEDA-Editor-API.md)。在可见窗口用 `list_editor_pages` 读取图页，用 `list_editor_commands` 搜索当前菜单。铺铜显隐、图层、过滤和等长工具各有专用接口。

在仓库根目录运行。实机案例需要 Python 3.11+、Node.js 22+、构建好的扩展和可连接的 LCEDA Pro。`run` 为自制夹具打开独立的隐藏编辑器，在运行目录保存输入、日志和验收报告。本地 SQLite 记录运行 ID、状态、开始与结束时间，以及成功报告的 SHA-256 或故障原因。A、B 另存原生工程和画面。C 回读恢复后的板并保存隔断证据，再清理临时工程。

首次在 Windows 安装时，可按步骤核对官方系统库、桌面插件与 CLI 连接，运行案例并按报告的 UUID 在工程树打开对应 PCB。[从零复现 A、B、C](../docs/windows-reproduction.md)

## 在自己的 PCB 工程使用 Codex 或 Claude Code

保留一份本机 ChatElectra checkout 并安装对应版本的 EDA 扩展。在 PowerShell 将以下两个路径换成实际位置。项目接入器需要 Python 3.11+。先用 `plan` 查看将创建或更新的文件，`install` 后在原 PCB 工程目录直接启动 AI 客户端。

```powershell
$integration = 'D:\Tools\ChatElectra\companion\project.py'
$boardProject = 'D:\Boards\传感器主板'
python $integration plan $boardProject
python $integration install $boardProject
Set-Location -LiteralPath $boardProject
codex
# 在另一个终端或退出 Codex 后，也可从同一目录启动
claude
```

接入器将三个服务加到项目的 `.codex/config.toml` 与 `.mcp.json`。官方 `lceda` 运行本机 LCEDA CLI 的 `--mcp stdio`。知识与工作台服务使用安装时的 Python 和 checkout 内脚本的绝对路径。LCEDA CLI 未加入 PATH 时，在 `plan` 和 `install` 后附 `--lceda 'C:\Program Files\lceda-pro\lceda-pro.exe'`。工作台启动子规划器时也使用这个可执行文件。

接入器为每个仓库 Skill 生成两个轻量入口，分别放在工程的 `.agents/skills` 与 `.claude/skills`。入口指向 checkout 中的完整正文，指明脚本、相邻案例、用户输入与输出各自的根目录。可以在客户端中先提问「请用项目知识库查询 LCEDA Pro 网络类的线宽和间距，附出处」。知识检索可在 EDA 关闭时使用。首次读取实际 PCB 时，可直接对 Codex 或 Claude Code 说「列出我打开的 EDA 窗口」。工作台调用 `list_visible_eda_sessions({})`，返回每个可见窗口的 `session`、`projectPath` 和 `title`。按工程路径或窗口标题辨认目标；多项匹配时由用户指定。将选定的 `session` 传给 `inspect_active_board`，后续工程调用绑定返回的 `boardId`。Codex 要求信任项目才会加载工程设置，Claude Code 首次启用项目 MCP 时按客户端提示核对服务器命令。[Codex 项目配置](https://developers.openai.com/codex/config-basic) · [Codex Skills](https://developers.openai.com/codex/skills) · [Claude Code MCP](https://code.claude.com/docs/en/mcp) · [Claude Code Skills](https://code.claude.com/docs/en/skills)

更新 checkout 后再次运行 `install` 即可同步 Skill 列表与命令路径。配置含这台机器的绝对路径，团队其他成员应在各自的检出目录执行接入。同名但配置不同的服务、同名的私有 Skill 或被手工修改的受管理入口会在写入前报告所在文件。任一已存在的等价服务仍由用户管理。卸载时使用以下命令。

```powershell
python $integration remove $boardProject
```

本地 `.chatelectra-harness.json` 记录接入器拥有的条目和 Skill 入口摘要，保留它以支持更新和卸载。卸载只移除接入器写入的内容及其创建的空目录。若安装进程中断，再运行 `install` 或 `remove` 可先从本机临时事务恢复。恢复会保留期间加入的其他服务和备注。如果冲突落在同一个受管理条目，先按错误中的文件名核对该条目，再重试。全局 Harness 配置、登录状态和 PCB 文件均由原工具管理。

在当前板工程中加入自己的 Markdown 或带文本层的 PDF 时，给文档起一个包含工程师常用板名的标题。以下示例从上述 `$boardProject` 目录导入装配说明。

```powershell
$library = Join-Path (Split-Path (Split-Path $integration)) 'knowledge/local_library.py'
python $library import './装配说明.md' --scope project:fixture-r7 --id notes --title '珊瑚测量板 R7 装配说明'
```

现在可以从使用同一 ChatElectra 本机资料库的板工程询问“珊瑚测量板 R7 的 J5 卡扣朝哪边？请给出文档版本和出处”。`kb_scopes({"match":"珊瑚测量板"})` 会从当前文档标题或文档 ID 找到真实的 `project:` 范围。向 `kb_search` 传入该范围和实际问题，按命中结果的 `citations` 核对摘要与行号。对于 PDF，另有物理页码供 `kb_pdf_page` 回读。目录筛选只使用工程范围及当前文档的标题、ID。[资料库位置和版本回读方法](../knowledge/README.md)

已安装两个客户端时，可运行 `python companion/check_project_harness.py` 在临时工程复验原生发现。它从 Codex 读取三组 MCP 启动参数和工程 Skill 列表，从 Claude Code 读取工程命令、实际连接的知识库与工作台工具。知识库的独立查询回归使用 `python -m unittest discover -s companion -p test_project.py`。两项检查都可以在关闭 EDA 时运行。

## 在 ChatElectra 仓库运行验收案例

```powershell
npm.cmd --prefix extension ci
npm.cmd --prefix extension run build
python companion/chatelectra.py doctor
python companion/chatelectra.py run locked-guard
python companion/chatelectra.py run shared-corridor --native
python companion/chatelectra.py run blocked-channel
python companion/chatelectra.py run mcu-2l
python companion/chatelectra.py run eco-4l
python companion/chatelectra.py run eco-4l-bank
python companion/chatelectra.py list
$runId = Read-Host '请输入要复核的运行 ID'
python companion/chatelectra.py verify $runId
```

- `doctor` 探测 Node、SQLite 知识索引与官方 MCP 传输。先让工作台 `list_visible_eda_sessions({})` 列出可见窗口。需要诊断传输或版本时，用已选会话运行 `python companion/chatelectra.py doctor --session <sessionId>`，可只读检查该会话。结果的 `checks.eda.transport` 表示官方 MCP 能否执行查询，`plugin.actualVersion` 和 `expectedVersion` 分别来自运行中的插件和本次检出的扩展清单。遇到 `version-mismatch`，在该编辑器的扩展管理器中安装或启用对应版本的 EEXT。遇到 `pcb.status=NO_ACTIVE_PCB`，打开目标工程的 PCB 标签页并切到该页，再用相同的 sessionId 检查。插件版本与源码一致且成功读取活动板时退出码为 0，其他情况返回 1。若还要核对预期 PCB UUID，使用[绑定板号的 smoke 命令](../README.md#从安装到第一次调用)。
- `locked-guard` 验证单网绕开锁线与封堵窗口。 `shared-corridor` 在同一个副本上检查共享通道的两网，`--native` 额外建立一份原生路由对照副本。 `blocked-channel` 在双层 PCB 上验证锁定铜环的不可达证明与基线恢复。
- `verify` 离线复核归档的验收字段、夹具摘要、报告以及已记录的截图哈希。重新测量实际 PCB 可以再次运行 `run`，每次都有独立工程和运行 ID。
- 新运行在创建目录前采集 Git 修订、工作树是否干净，以及控制器目录中的 Python、JavaScript 和扩展 npm 清单的逐文件 SHA-256，随后将这些数据写入 `manifest.json`。用 `python companion/chatelectra.py verify $runId --compare-sources` 核对本机这些文件的实际字节，包括行尾。根文档的改动会影响工作树状态，只有被列入哈希范围的文件才影响逐文件核对。运行中工程师改文件、操作系统、模型服务和已安装的宿主包另查相应回执。早期运行可继续用普通 `verify`。
- Windows 默认把记录保存在当前用户的 `%LOCALAPPDATA%\ChatElectra\runs`。可在子命令前加 `--runs <目录>` 切换存储位置。强制结束进程后，可能保留 `running` 记录；按日志和宿主状态核对那一次运行。未完成的记录会保留用于排查。

[双层不可达案例](../tests/cases/blocked-channel/README.md) · [共享通道实机记录](../tests/cases/shared-corridor/run.json) · [单网实机记录](../docs/evidence/route-selected-nets.json)

## 四层 44 器件整板验收

`eco-4l-bank` 生成四层低速控制接口板，对 UART 接口的东北、东南两种改位分别执行局部换线。源板、两份布局中间板和两份布线结果都保存在本次运行的 `output/`。随后辅助程序将原生工程复制到 `reopened/`，用新的宿主会话检查源板和两份布线结果的实际位姿、同一原理图的 44 个器件身份和 88 个焊盘、43 个网的飞线以及全板 DRC。原四器件局部夹具仍使用 `run eco-4l`。[四层整板的输入与验收范围](../tests/cases/eco-4l/bank/README.md)

```powershell
python companion/chatelectra.py run eco-4l-bank
python companion/chatelectra.py run eco-4l-bank --model
python companion/chatelectra.py run eco-4l-bank --harness claude
$runId = Read-Host '请输入要复核的 B 运行 ID'
python companion/chatelectra.py verify $runId
```

默认按冻结的两组位移运行。用 `--model` 或 `--harness codex` 调用已配置的 Codex CLI，用 `--harness claude` 调用已配置的 Claude Code。两种模型各自从同一源板查询器件和焊盘，为东北、东南两次改位分别返回器件 ID、绝对坐标和四条受影响网络。两份决策分别保存在 `output/model-north-east.json`、`output/model-south-east.json`。Claude 案例在运行时核对工具调用和返回的配对 ID，以及工作台日志中的请求和完成事件。模型报告保留模型名、所请求的位号、工具返回的板与器件观测、最终动作。[Claude 双方向原始回执与离线重放](../tests/cases/eco-4l/bank/claude/README.md)

离线 `verify` 检查工程文件、截图与报告的 SHA-256，再核对两份换线记录和重开实测。模型模式还会校验模型动作。运行目录位于 `--runs` 指定的根目录下，子目录名为运行 ID，`run` 的 `directory` 字段返回其绝对路径。复制其中的 `output/` 到新目录后即可另行打开工程。

## 让 Harness 直接看到 EDA 画布

工作台 1.9.0 可以把插件捕获的原生 PNG 或 JPEG 作为 MCP 图像送回支持视觉的客户端。你可以说「看一下当前 PCB 画布，告诉我能读清哪些网名」或「把刚才新增的线放大给我看」。图像随工具结果发送给当前 Harness，另有 JSON 记录对应的板号、格式、字节数及 SHA-256。

| 工程操作 | 工作台工具与参数 |
|---|---|
| 查看 EDA 当前画面 | `capture_board_view({session,boardId})`。绑定活动 PCB，直接读取当前渲染。0.6.1 插件也支持。 |
| 从已打开工程的起始页选板 | `list_project_boards({session})`。用返回的 `projectId` 和 PCB 的 `boardId` 调用 `open_project_board({session,projectId,boardId})`，插件核对实际活动页。 |
| 定位一个图元，只需工程回执 | 工作台 1.11.0 的 `locate_board_object({session,boardId,id})` 按图元边界适配视口，保留选区，返回板号、ID 和 `located`。在 0.7.0+ 可传 `scaleRatio:32` 指定倍率，并取得 `nativeViewportBounds`。 |
| 放大并查看一个图元 | `show_board_object({session,boardId,id,scaleRatio:32})`。从写回执、选区或违规报告取得图元 ID。插件按对象中心移动视口，再捕获图像。 |

选板和定点缩放使用 0.7.0 起的插件接口。先用 `list_visible_eda_sessions` 找目标窗口，再读取该工程的目录或活动板。宿主返回的 `nativeViewportBounds` 使用原生坐标；布线和几何检查取图元回读的 mil 坐标。[0.7.0 可见窗口实测](../docs/evidence/visible-navigation-070.json)

在已安装的 0.6.1 插件上，省略倍率会请求宿主按图元包围框适配。`located:true` 表明宿主接受了指令，实际居中和画面变化需另行取图核对。在 0.6.1 传入倍率会先返回 `PLUGIN_FEATURE_UNAVAILABLE` 并标明所需版本。0.7.0 在一张已打开的 A2 板上用同一条官方连接定位 120 个图元，应答 p95 为 57.36 ms，首次收到匹配的画布截图 p95 为 1221.76 ms。此处计时从已握手的官方连接发送请求开始。[可见 A2 板的定位和截图基准](../docs/evidence/a-visible-locate-070/README.md)

### KiCad 旧板导入前核对铺铜区

可以问 Harness「检查这个 KiCad 板有哪些铺铜区使用了重复的零时间戳，哪些区有多个轮廓」。工作台 1.12.0 的 `preview_kicad_zone_import({sourcePath})` 读取本地绝对路径，报告网、层、轮廓数、填充数、字节偏移及候选 SHA-256。在文件格式 4 中遇到多个零时间戳的普通铜区时，`prepare_kicad_zone_copy({sourcePath,outputPath,sourceSha256})` 可在新路径写入副本，原始编号之外的所有字节保持原样。其他格式、非零时间戳冲突或可能涉及禁布区的输入会报告适用范围。两项操作在 EDA 关闭时也可用。

在 TinyFPGA-BX 上，生成文件的摘要与实机导入对照中的三字节修订完全相同。初次冷开时可以读回全部三个填充，但原生 `+3V3` 母区只保存了两个输入轮廓中的一个。要判断还能否编辑，在另一个 Board 副本重铺相应层、保存、冷重开，再对照母区、填充、飞线和完整 DRC。[输入与实机对照](../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/zone-import/README.md)

在独立终端可直接运行 `python companion/kicad_zone_import.py 我的板.kicad_pcb`。写入副本时加 `--output 导入副本.kicad_pcb --source-sha256 <预览的源摘要>`。

### 在可见窗口建工程和 Board

工作台 1.10.0 配合插件 0.8.0 可执行「在 D 盘的 Projects 目录创建电源测试工程，增加一块 Board 并把新 PCB 打开」。本机 Windows 半离线或全离线客户端需要可写的现有父目录，以及嘉立创扩展的外部交互权限。新工程包含一块空白 Board、PCB、原理图和 P1 页。工程名是单个合法目录名，同名工程由宿主拒绝覆盖。

1. 用 `list_visible_eda_sessions({})` 选定已加载新版扩展的窗口。在该 session 调用 `create_local_project({session,folderPath,name,requestId})`。插件在内存生成空白原生工程，通过宿主本地导入 API 创建 EPRJ3，返回工程路径和 UUID。
2. 将返回的 `projectPath` 交给 `open_local_project({projectPath})`。这是窗口启动步骤，由官方 MCP 执行。向返回的新 session 调用 `list_project_boards({session,projectId})`，核对 Board1 的 PCB 和原理图。
3. 在这个 session 调用 `create_project_board({session,projectId,requestId})`。插件调用 `eda.dmt_Board.createBoard()`，回读新 PCB、原理图和图页身份。以返回的 `boardId` 调用 `open_project_board({session,projectId,boardId})`，再用 `capture_board_view({session,boardId})` 看当前画布。

每次新的创建意图使用新的 requestId。在同一次插件激活期间重试沿用原标识。插件或编辑器重启后先检查目标目录或 Board 清单。此次 EDA 4.1.128 实测在仅供该窗口使用的命名空间加载预览安装包入口，另行冷开确认两块 Board 的配对与第二块 PCB 的活动标签。[原始回执](../docs/evidence/visible-project-creation-080.json) · [复现脚本](../evaluation/probe-visible-project-creation.mjs)

## 按 PCB 版本查询局部几何

先从指定的编辑器会话导出观察窗口，然后写入本地 SQLite。每份快照绑定工程、PCB、原生配置与几何的 revision，以及观察区域。导出前后 revision 不一致时丢弃结果。文件里包含该窗口的网名、对象身份和几何，应保存在选定的工程资料目录。示例窗口为 mil 坐标，运行时可改为目标区域。导出需要新的文件名。

```powershell
$session = Read-Host '请输入活动 PCB 所在的 sessionId'
$boardId = Read-Host '请输入活动 PCB 的 UUID'
$bounds = '100,300,900,700'
node extension/scripts/board-snapshot.mjs --session $session --board $boardId --bounds $bounds --out before.json
if ($LASTEXITCODE -ne 0) { throw '导出源板快照失败，请检查上述错误' }
$before = python companion/eir.py --db ./board.sqlite3 ingest ./before.json | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw '源板快照入库失败' }
python companion/eir.py --db ./board.sqlite3 query $before.snapshot --box '480,410,520,590'
$primitiveId = Read-Host '请输入要查的图元 ID'
python companion/eir.py --db ./board.sqlite3 query $before.snapshot --id $primitiveId
```

如果已有同工程的布线副本，在同一编辑器中将其设为活动 PCB，再用同一观察窗口导出并比较。

```powershell
$copyId = Read-Host '请输入活动副本的 PCB UUID'
node extension/scripts/board-snapshot.mjs --session $session --board $copyId --bounds $bounds --out after.json
if ($LASTEXITCODE -ne 0) { throw '导出副本快照失败，请检查上述错误' }
$after = python companion/eir.py --db ./board.sqlite3 ingest ./after.json | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw '副本快照入库失败' }
python companion/eir.py --db ./board.sqlite3 diff $before.snapshot $after.snapshot
```

几何索引用 SQLite 整数 R-tree：原生 mil 包围盒四舍六入、遇半至偶，换算成整数纳米，返回保留原始 mil 字段的记录。对象 ID、网名、锁定属性、层、原生焊盘号和坐标保留，底层对象沿用宿主的板坐标。面积查询返回包围盒相交候选。铜区等只有摘要的对象按摘要保存，实际回填与电气连通需回到宿主验证。差异只比较同工程、同一观察区域内对象，列出新增、消失、内容变化及受影响的原锁定对象。因移动而出窗口的对象亦会列为消失。

可用 `node extension/scripts/test-live-snapshot.mjs ./new-eir-case` 从隔离实板重放。0.3.0 在锁线夹具上从源板读出 4 个区域对象，落铜副本保存重开后读出 7 个。离线索引比较得到新增 3 段目标铜，其余对象与层映射保持一致。

要测已建索引的查询耗时，运行 `python companion/profile_index.py ./after.json --samples 120`。种子固定，抽取有效原生 ID，分别测精确查询与包围盒相交查询，返回有效样本数、实际不同 ID 数与 p50 / p95。七个对象的小窗口只代表热内存 SQLite 微基准，完整 A 板、首次读取、求解及 EDA 回读应分别测量。[本次小窗口数据](../docs/evidence/small-region-latency.json)

同一基准在 25 器件的 MCU 样板区域索引中读取了 641 个对象。120 次抽样覆盖 109 个不同对象，身份查询 p95 为 0.0119 ms，空间查询 p95 为 0.5154 ms。此计时从内存中的 SQLite 查询开始，含行解码。[A 板索引基准](../docs/evidence/mcu-index-latency.json)

## 从 Harness 直接调用工程工具

### 原生路由保存前的写集检查

对于宿主常规布线引擎，在源板调用 `capture_native_route_baseline`，再用同样的网与层执行官方 `routeCopy`。工作台 `review_native_route_copy` 检查求解作业和活动副本，短暂激活已打开的源板标签复核基线，再回到副本，逐个比较原生设计记录。基线内的 PCB 清单须显示该副本当时尚未存在。每次主动作业只需要一个基线，原始设计保存在 EDA 工程内。工作台仅在本机保存基线身份和摘要。

| 工作台调用 | 输入与结果 |
| --- | --- |
| `capture_native_route_baseline` | `session, boardId:源板, routeRequestId, nets, layers?`。返回 `baselineId` 和源板完整设计摘要。 |
| `review_native_route_copy` | `session, boardId:活动副本, jobId, baselineId, offset?, limit?, inspectTargetLine?`。返回 `in-scope`、`out-of-scope` 或 `unknown`，以及按网分组的完整计数、当前明细页和 `reviewId`。 |
| `save_reviewed_native_route_copy` | `session, boardId:活动副本, jobId, baselineId, reviewId, requestId`。在官方 MCP 的同一次编辑器调用中重读原板和副本，新鲜且在授权范围内才调用原生保存并再次比对设计摘要。用源板 UUID 和本次保存 requestId 调用 `route_copy_receipt` 可离线查看回执。 |

插件沿用已发布的 0.6.1。作业状态与取消继续使用原生桥的 `routeStatus`、`cancelRoute`。正常保存请用上表的工作台命令；低层 `saveRouteCopy` 仍执行旧的作业与焦点检查。图层未授权、既有记录变动或新增异网铜均会阻止工作台保存。贯通孔跨越的物理层要包含在本次授权内。单独的飞线、DRC、阻抗、与原理图的一致性及光绘各有独立验收。宿主没有原子的“比较摘要后保存”API；若保存期间出现编辑或焦点变化，回执会报告保存结果待核实。[分步操作与分页检查](../.agents/skills/review-route-copy/SKILL.md)

单网作业因新增异网直线被拒绝后，可带 `inspectTargetLine:true` 重新审阅。工作台以完整写集定位唯一获准的目标直线，用 SDK 从未保存副本取线，再与源板一根实时飞线的两个等宽直线端点比较，输出实际坐标、两端偏移量及带符号的线宽差，单位 mil。即便几何完全相同，间距、重铺、连通性及 DRC 仍待独立验收。多段、跨层、已有对象编辑或缺少锚线时返回 `targetLine.status=unknown`。这个选项不调用任何铜线写入接口。

### 工程观察与定向布线

项目级 `chatelectra_workbench` 使用 stdio，板操作经本地规划器和嘉立创官方 MCP。需要跟踪网络结构时，`inspect_route_net` 支持独立的几何和飞线游标。

| 工具 | 输入与返回 |
|---|---|
| `list_visible_eda_sessions` | 无参数。返回 `{sessions:[{session,projectPath,title}]}`。通过官方 MCP 的 `session.list` 读取所有 `status=alive` 且 `headless=false` 的窗口，涵盖手工打开和由官方工具打开的可见窗口。无匹配窗口时数组为空，宿主未提供路径或标题时相应字段为 `null`。调用本身只读。 |
| `inspect_active_board` | 首次传 `session`。返回当时的工程 UUID、PCB UUID、板名、铜层与计数、宿主和桥接版本。已知目标时加 `boardId`，若编辑器已切板则报错。两次宿主读取合并为一个官方 MCP 调用。 |
| `inspect_placement_group` | `session, boardId, refs`。一次从活动 PCB 读取最多 32 个不同位号的原生 ID、位姿、锁定状态、各焊盘的实际网名与中心。坐标单位为 mil，X 向右增大，Y 向上增大。 |
| `preview_routes` | `session, boardId, nets, layer, bounds, gridMil?, maxStates?, copyScope?`。nets 为 1–3 条普通网，bounds 为 mil 矩形。单网需连同原理图复制时，两步均传 `board-with-schematic`。其余默认 `pcb-only`。完整候选含 baselineId。 |
| `apply_route_copy` | 相同的规划参数，加 `baselineId, requestId`。在工程树内新建副本并回读。保存阶段看 `state, copyId, saved`，超时或部分完成时先核对已有副本。 |
| `inspect_route_net` | `session, boardId, net, cursor?, ratlineCursor?`。返回活动 PCB 上该网的几何、飞线、原始线段/过孔数和分页信息。 |
| `preview_route_copy_refill` | 在先前已保存的配对布线副本上传 `session, boardId, sourceBoardId, routeRequestId`。返回底层全部母区的 ID、所属网和重铺基线。此处 `boardId` 是副本 UUID。 |
| `apply_route_copy_refill` | 沿用重铺预览输入，再传本次的 `requestId`、预览的 `baselineId` 及完整 `frameIds`。宿主在该副本重铺整个底层并保存。返回各母区的填充、受保护记录核对与实际保存状态。 |
| `inspect_locked_enclosure` | `session, boardId, targetNet, guardNet`。在当前板核对两个目标焊盘和保护网锁铜。若全部可走层形成同投影的闭环，返回逐层图元 ID、端子内外位置和不可达证据。 |
| `review_pour_clearance` | `boardId, traceId, traceNet, pourNet` 加上 `session` 或 `captureId` 两者之一。可用 `additionalPourNets` 指定其他参考铺铜网。返回该底层直线到所列铺铜并集的边距上下界（nm、mil）、最近处证据与两张 Gerber 的 SHA-256。 |
| `preview_gap_pour_clearance` | `boardId, net, startId, endId, pourNet` 加上 `session` 或 `captureId` 两者之一。两个 ID 必须是当前一条底层飞线两端的既有等宽直线锚点。工具只读导出同一源 PCB 的两份 Gerber，返回投影候选到所列铺铜并集的净距区间、原生坐标与 Gerber 取整误差、规则矩阵状态和证据摘要。现场返回的 `designSha256` 绑定离线重放。 |
| `route_copy_receipt` | 传源板 `boardId, requestId`。即使 EDA 已关闭，也可取回此工作台保存的宿主回执，包括部分完成的副本。|

例如，先在 Harness 中说「打开刚才保存的 KEY1 配对副本，根据布线回执列出底层重铺会涉及的母区」。工作台会校验源板、当前副本与先前单网写入的对应关系。确认列出的区域均在本次工程修改范围后，再说「按这次预览重铺这些母区，并保存这个副本」。核对回复中的 `state`、`saved` 与实际填充。若要验证制造图，再重开同一路径的副本，查 KEY1 飞线和全板 DRC，执行 `review_pour_clearance`。关闭 EDA 后，用源 PCB UUID 和重铺请求 ID 仍可查询已落盘的操作回执。[操作 Skill](../.agents/skills/review-pour-clearance/SKILL.md)

在已打开的 25 器件 MCU 样板上，五次各自启动工作台、握手、发现工具并调用 `inspect_active_board`，耗时 736.7–753.8 ms。首次未给板号，随后四次按首次返回的 UUID 核对；额外一次给错板号按预期被拒。计时包含子进程退出，不含启动 EDA 与模型推理。运行 `node evaluation/profile-active-board.mjs <新的报告路径>` 可在临时工程复验。[完整计时与板身份](../docs/evidence/active-board-workbench-1.json)

例如在 Harness 中提问「底层 CS 的这段铜离 GND 铺铜最近是多少？按 8 mil 比较，留存制造图」。先按所选 session 和活动板 UUID 读取选择集，或通过 `inspect_route_net` 分页取得所选直线的精确 ID。现场向 `review_pour_clearance` 传以下参数，将两个身份占位符及线段 ID 换成实读值。

```json
{"session":"<session>","boardId":"<PCB UUID>","traceId":"<底层直线 ID>","traceNet":"CS","pourNet":"GND"}
```

例如 Key-Gle 的底层含 GND 和 VUSB 两种铺铜，可以传 `"pourNet":"GND","additionalPourNets":["VUSB"]`。同一组网名用于复算。工具核对原生填充清单是否完整覆盖请求的网集合，报告到两网铜形并集的最短距离；若要分别归因到某一个网，需该网独立的光绘证据。[Key-Gle 实机测量与工程规则](../evaluation/native-holdout/direct-gap.md)

活动 PCB 全程只读。本机会新增独立证据目录，工具声明了这一副作用。结果中的 `captureDir` 含 `native.json`、底层全对象与仅铺铜两张 GBL；`captureId` 标识该次采集。关掉 EDA 后，在相同四个对象参数中用 `captureId` 替换 `session`，可对原始文件校验哈希并重新计算。Windows 默认根目录是 `%LOCALAPPDATA%\ChatElectra\pour-captures`，其他系统使用 `$XDG_STATE_HOME/ChatElectra/pour-captures` 或 `~/.local/state/ChatElectra/pour-captures`。可在工作台进程环境中设置 `CHATELECTRA_POUR_CAPTURES` 指定根目录。每次现场调用生成新 ID。

`bounded` 给出这根铜线相对该网铺铜的区间，按 `lowerNm` 与 `upperNm` 比较工程阈值。多网实铜归属不清、实际填充缺失或宿主图形无法完整建模时返回 `unknown` 与具体原因。每次调用最多 210 秒；若在两张图已保存后的分析阶段超时，返回的 `captureId` 可用于离线重算。[操作步骤与适用范围](../.agents/skills/review-pour-clearance/SKILL.md) · [实板采集与离线对照](../evaluation/rule-regression/bmp280-user-pour-entry/README.md)

未落铜预览的 `nominalRuleReview` 只对同一采集窗口返回的标称 `Track` 对 `Copper/Plane Zone` 矩阵给出 `meets-nominal-matrix`、`below-nominal-matrix` 或 `indeterminate`。它记录规则哈希和所声明的铺铜网集合，`regionalAndManufacturingApplicability` 仍标为 `not-certified`。该结果不代表候选已写入、副本已连通或重新铺铜后的 DRC。[Key-Gle 源板回执](../evaluation/native-holdout/gap-pour-2/README.md)

工作台返回给 Harness 的测量文本限 8 KiB。底层有大量同网铺铜框时，`responseCompacted` 提示本次结果已缩短，`pourFrameCount` 给出参与测量的框数。可打开同一捕获的 `native.json`，从 `frames` 核对各框、网名、关联填充和路径，或用操作步骤中的离线 CLI 读取完整测量结果。

工作台在派发写入前将请求记入本机 SQLite。相同参数和 requestId 的重试返回已有结果。服务断线且未取得宿主回执时，返回 `outcome-unknown` 和 `saved:null`，同一请求保持单次派发。通过已有副本、网络和 DRC 对账后再决定后续操作。`no-local-record` 表示此本地库没有相应记录。原生 SDK 或其他机器发起的写入应在各自工程中检查。Windows 默认位置是 `%LOCALAPPDATA%\ChatElectra\write-receipts.sqlite3`，可用 `CHATELECTRA_RECEIPT_DB` 指定文件。

从全新的测试项目运行 `node extension/scripts/test-live-workbench.mjs` 可检查握手、写副本、终止并重启工作台、重取同一回执和重开读网。在源板 `4a741480e59d081a` 对应的本次实测中，副本 `efbcc380e96dda49` 保存后读回 3 段铜、目标网 0 飞线、全板 DRC 3 → 1，跨进程重试新增副本 0 个。

单独的 `node extension/scripts/test-model-write.mjs ./model-report.json` 使用实际 Codex 帐户在新建并绑定的夹具上尝试“预览、写入、读网”。本机 Codex CLI 0.175.0 的非交互 exec 完成了预览，但在服务收到写请求前，客户端由于无法打开交互批准界面取消了该调用。模型返回 saved=false，独立核对新增副本数为零、源板与 DRC 未变。常规交互 Harness 的批准提示由客户端管理。另一个真实模型实验已在 A 板运行了 DRC 驱动的候选选择与控制器写入。[非交互调用记录](../docs/evidence/harness-write-approval.json) · [模型指导的 A 板运行](../tests/cases/mcu-2l/model-run.json)

`mcu-2l` 在独立目录保留原生 MCU 工程及三个制造导出，可加 `--harness codex` 或 `--harness claude`，根据实际 DRC 选择串阻列位。 `eco-4l` 回放四器件接口的两个改位和旧铜替换，可加 `--native` 运行原生路由对照。两者的日志及报告同样可以用 `verify` 离线复核。
