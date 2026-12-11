# 在 Windows 重跑 ChatElectra 的三个案例

手机上可先看 [4 分 42 秒中文演示与字幕](demo/README.md)。电脑上按本文操作可在嘉立创 EDA 专业版生成自己的工程、板号和验收记录。

- **A · 两层 MCU 布局布线。** 比较 8 个串阻整理前后的位置、16 个目标网的铜，以及重开后的全板 DRC。[布局前](../tests/cases/mcu-2l/before.png) · [布线后](../tests/cases/mcu-2l/after.png) · [结果](../tests/cases/mcu-2l/run.json)
- **B · 四层控制转接板改位。** 44 个器件从配套原理图导入 PCB。看 UART 接口在东北、东南两种出线要求下如何移动和换线。视频里的 B 使用较小的四器件夹具，下面链接的是完整板。[原理图](../tests/cases/eco-4l/bank/schematic.png) · [源板](../tests/cases/eco-4l/bank/source-board.png) · [东北结果](../tests/cases/eco-4l/bank/north-east.png) · [东南结果](../tests/cases/eco-4l/bank/south-east.png) · [模型运行和回读](../tests/cases/eco-4l/bank/README.md)
- **C · 识别不可布通的连接。** 两层闭合锁铜将 KEY_IN 的两个焊盘隔开，可查看每层四个阻隔对象及恢复后的板状态。截图与报告来自相同输入的两次运行。[封堵画布](demo/frames/c-sealed.png) · [不可达证据与恢复回执](evidence/blocked-channel.json)

## 1. 安装桌面端与开发工具

在 Windows 安装嘉立创 EDA **专业版桌面客户端**，启动并打开一个编辑器窗口。本项目实测宿主为 **4.1.128**。命令行程序 `lceda-pro.exe` 随客户端安装。安装 Git for Windows、Node.js 22 或更新的版本（含 npm）、Python 3.11 或更新的版本（含 SQLite FTS5）。安装后新开 PowerShell。[嘉立创客户端下载](https://lceda.cn/page/download) · [官方 CLI 安装和诊断](https://prodocs.lceda.cn/cn/api/guide/cli.html) · [Git](https://git-scm.com/downloads/win) · [Node.js](https://nodejs.org/en/download) · [Python](https://www.python.org/downloads/windows/)

```powershell
git --version
node --version
npm.cmd --version
python --version
Get-Command lceda-pro | Select-Object Source
lceda-pro doctor | Out-String
lceda-pro mode query | Out-String
```

检查 `doctor` 的 `value.connected` 与 `value.versionMatch` 均为 `true`。若找不到命令，把实际含有 `lceda-pro.exe` 的安装目录加入 Windows 的 PATH，重新打开终端。本项目实测使用半离线模式。案例 A 会按型号和 LCSC 编码向系统库检索器件，例如 ATMEGA328P-AU / C14877。B 需要能查到 TSM-102-01-L-SV 和 0603WAF3300T5E。首次取库需要宿主能访问相应库数据。C 使用自己生成的焊盘和铜线，适合先做连通检查。

## 2. 取得源码，构建并启用插件

在准备放置项目的目录执行以下命令，后续命令均从仓库根目录运行。保留 `git rev-parse HEAD` 返回的提交号，便于他人复测。首次克隆和下载 npm 依赖需要网络。

```powershell
git clone --branch v0.6.1 https://github.com/MRNOBODY-ZST/ChatElectra.git
cd ChatElectra
git rev-parse HEAD
npm.cmd --prefix extension ci
npm.cmd --prefix extension run build
python companion/chatelectra.py doctor
```

直接使用发布版时，可下载并解压 `ChatElectra-0.6.1-install.zip`。自行构建时，最后一行是本次源码对应的 `.eext` 路径。在 EDA 的 **高级 → 扩展管理器 → 导入扩展** 选择该文件并启用。旧版可从“设置”进入扩展管理器。打开 **ChatElectra → 桥接状态**，核对版本。辅助程序 `doctor` 返回 `ok: true` 表明 Node、知识索引和官方 MCP 握手通过。要确认 GUI 插件已在自己的窗口内注册，再用下面的命令查找并填入该窗口的真实 session ID。[官方扩展安装说明](https://prodocs.lceda.cn/cn/api/guide/how-to-start.html)

```powershell
$sessions = (lceda-pro session list | Out-String | ConvertFrom-Json).value
$sessions | Where-Object { $_.status -eq 'alive' -and -not $_.headless } | Select-Object sessionId,title
$session = Read-Host '请输入与当前 EDA 窗口匹配的 sessionId'
node extension/scripts/smoke-mcp.mjs --session $session --info-only
```

返回 JSON 的 `bridge.name` 应为 `ChatElectra`，`bridge.version` 应与构建包一致。要读自己的板，在刚选的窗口中双击目标 PCB，让它成为活动页。用同一个 PowerShell 读取板号和图元计数。

```powershell
$boardCheck = node extension/scripts/smoke-mcp.mjs --session $session | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw $boardCheck.error }
$boardCheck.board | Select-Object boardId,counts
```

命令行报告中的 `board.boardId` 是当前 PCB 的 UUID。使用 Codex 或 Claude Code 时，可从受信的仓库目录启动客户端，让它向工作台 `inspect_active_board` 传同一个 `session`。该工具将 `boardId` 放在结果顶层，后续查询传回这个值即可绑定目标板。要在其他 PCB 项目目录启动客户端，可按接入说明安装项目配置。[在自己的工程接入 Harness](../companion/README.md)

下面三个默认案例可直接通过辅助程序运行，无需模型账户。它们自己新建工程与隐藏会话。如果该会话需要显式装入本地构建包，报告记录 `bridge.source = packaged-entry`。

若要在可见 PCB 中查看器件细节，先用 `eda.sys_Help.help('external','chatElectra','locateObject')` 核对所用开发版的帮助中含 `scaleRatio`，再从 `inspectBoard` 或 `inspectRegion` 取图元 ID。在同一会话调用 `external.chatElectra.locateObject({boardId, id, scaleRatio: 32})`，随后调用 `external.chatElectra.captureBoard({boardId})` 查看当前画面。比例按传入的有限正数交给宿主；4.1.128 的可见 LED 案例使用 32 拍到局部图。返回的 `nativeViewportBounds` 保留原生数值，该次边界中心读数为工程 mil 坐标的十分之一，请勿直接作为 `inspectRegion` 的 mil 范围。省略比例时沿用宿主区域定位，返回 `boardId`、`id` 和 `located`。[官方定点缩放](https://prodocs.lceda.cn/cn/api/reference/pro-api.dmt_editorcontrol.zoomto.html)

## 3. 先跑 C，练习核对运行记录

```powershell
$runs = Join-Path $env:LOCALAPPDATA 'ChatElectra\runs'
$c = python companion/chatelectra.py --runs $runs run blocked-channel | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'C 未完成，请检查刚打印的运行目录中的 stderr.log' }
$c | Select-Object id,status,directory
python companion/chatelectra.py --runs $runs verify $c.id
$proof = Get-Content -LiteralPath (Join-Path $c.directory 'report.json') -Encoding UTF8 -Raw | ConvertFrom-Json
$proof.certificate.status
$proof | Select-Object beforeRatlines,afterRatlines,targetNewCopper,restored,restoredDrcMatches
```

C 的 `passed` 要求证明为 `unreachable`、飞线 1 → 1、新增目标铜 0，同时锁铜、设计摘要和完整 DRC 恢复到初始状态。求解临时工程在结束时清理。想看原生画布时，用下列命令另建一个相同规格的源工程，生成的新板有自己的 UUID，打开方法见第 5 步。

```powershell
$cView = Join-Path $env:TEMP ('ChatElectra-C-' + [guid]::NewGuid().ToString('N'))
node extension/scripts/blocked-channel.mjs --export $cView
```

## 4. 重建 A 和 B，查看每次实际使用的板号

在同一个 PowerShell 依次运行。每次 `run` 会先打印本次运行目录，结束才返回 `status: passed`。后续 `verify` 可以在 EDA 关闭后执行，读取本机运行 ID 对应的归档与 SQLite 记录。

```powershell
$a = python companion/chatelectra.py --runs $runs run mcu-2l | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'A 未完成，请检查运行目录中的 stdout.log 和 stderr.log' }
python companion/chatelectra.py --runs $runs verify $a.id
$aReport = Get-Content -LiteralPath (Join-Path $a.directory 'report.json') -Encoding UTF8 -Raw | ConvertFrom-Json
$aReport | Select-Object sourceBoardId,routedBoardId,verifiedRefs,engineeringDrcPassed
```

A 的原生工程在本次运行目录的 `input/`，截图、Gerber ZIP、BOM 和贴片表在 `output/`。这块板用于测试已有 PCB 的局部改版，工程内附的原理图页为空。仓库实测有 25 个器件、8 个移动的串阻、16 个已连通的目标网，重开后整板 DRC 从 33 降至 0。源板计数中含一项 Import Changes / Netlist Error，PCB-only 副本不再报告这一项。要检查配套原理图与 PCB 的引脚映射，可使用 B 案例。[A 的输入、验收与制造导出](../tests/cases/mcu-2l/README.md) · [A 的逐轮 DRC 与原理图范围](../evaluation/claude-mcu/540eb29-1e8057ab/README.md)

```powershell
$b = python companion/chatelectra.py --runs $runs run eco-4l-bank | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'B 未完成，请检查运行目录中的 stdout.log 和 stderr.log' }
python companion/chatelectra.py --runs $runs verify $b.id
$bReport = Get-Content -LiteralPath (Join-Path $b.directory 'output\bank-report.json') -Encoding UTF8 -Raw | ConvertFrom-Json
$bReport | Select-Object sourceBoardId,partCount,terminalCount,netCount
$bReport.variants | ForEach-Object { [pscustomobject]@{direction=$_.alternate.name; board=$_.replacement.copyId} }
```

B 的原理图、源板、两个改位中间板和两块最终板在 `output/`，独立重开的工程副本在 `reopened/`。两轮均移动 J2、R1、R2，每轮换下 4 根旧线，写入 8 个顶层线段。辅助程序在新会话回读源板和两块最终板，逐板核对 44 个器件与 88 个焊盘、43 网零飞线及全板零 DRC。[B 的固定输入](../tests/cases/eco-4l/bank/contract.json)

### 使用 Codex 或 Claude Code 参与决策

前文默认命令按夹具输入运行。要复现模型决策，先在本机配置对应的 CLI，使它能够访问模型。当前控制器的 A、B、C 都支持 `--model`（默认 Codex），也可以显式选择 `--harness codex` 或 `--harness claude`。A 根据实测 DRC 选串阻列位。B 从同一源板分别决定东北和东南两组位姿。C 在锁铜隔断处根据所给证据决定是否停止和恢复。以下命令各自启动一次新的实机案例。[B 的 Codex 两次决策](../tests/cases/eco-4l/bank/model/bank-report.json) · [B 的 Claude 两次决策](../tests/cases/eco-4l/bank/claude/README.md)

```powershell
python companion/chatelectra.py --runs $runs run eco-4l-bank --model
python companion/chatelectra.py --runs $runs run mcu-2l --harness claude
python companion/chatelectra.py --runs $runs run eco-4l-bank --harness claude
python companion/chatelectra.py --runs $runs run blocked-channel --harness claude --evidence-mode verified-enclosure
```

最后一条复现 Claude 使用闭环验证工具的 C 案例。省略 `--evidence-mode` 时，Claude 在 C 中默认读取两网原始数据（`net-reads`），这是另一组实验。每次运行结束后，使用返回的 `id` 重跑 `verify`，按 `directory` 查看该次日志与报告。[C 的闭环工具回执](../evaluation/claude-enclosure-v060/README.md) · [C 的双网读取记录](../tests/cases/blocked-channel/claude/runs.json)

## 5. 在 EDA 中打开自己生成的工程

以下命令默认打开 B。查看 A 时把第一行改为 `$folder = Join-Path $a.directory 'input'`，看 C 时改为 `$folder = $cView`。先复制整个工程目录，保留 `.eprj3` 和它引用的 PCB、原理图等文件，原始归档仍可供 `verify` 核验。

```powershell
$folder = Join-Path $b.directory 'output'
$view = Join-Path $env:TEMP ('ChatElectra-view-' + [guid]::NewGuid().ToString('N'))
Copy-Item -LiteralPath $folder -Destination $view -Recurse
$entry = Get-ChildItem -LiteralPath $view -Filter *.eprj3 -File | Select-Object -First 1
$project = Get-Content -LiteralPath $entry.FullName -Encoding UTF8 -Raw | ConvertFrom-Json
$project.profile.pcbs.PSObject.Properties.Value | Select-Object title,uuid
lceda-pro open --path $entry.FullName | Out-String
```

在工程树中双击与报告 UUID 对应的 PCB 标题。看 B 的原理图时双击 **P1**。不同运行各自产生新的板号，比较某次布线前后的画面应使用同一次报告中的源板和最终板。若找不到先前的 ID，可用 `python companion/chatelectra.py --runs $runs list` 找回最近 30 次状态。失败时按运行目录打开 `stderr.log` 查看具体阶段，例如桌面端未连接、系统库查询无匹配或宿主响应超时。保留失败记录，再串行重跑相应案例即可生成新的独立运行。[辅助程序及日志格式](../companion/README.md)

## 从固定提交重新构建并运行软件测试

下面的命令适用于开发者和复现者。用一个新目录接收结果。程序从本地 Git 对象创建临时干净检出，按 lockfile 安装依赖，校验 TypeScript，构建扩展，然后运行插件测试、几何微任务、辅助程序和知识库的离线测试。首次安装 npm 依赖需要网络。Python 测试使用空的用户缓存，需要上游板文件的测试会在日志中列为跳过。

```powershell
$result = Join-Path $env:TEMP ('ChatElectra-check-' + [guid]::NewGuid().ToString('N'))
python companion/check_checkout.py $result --revision v0.6.1 --sha256 03b283261580ba985fddd604355127c5390776698b4cd6a039d7f4d1a0f08fce
```

该提交的扩展在 Windows 11、Node 24.14.0、Python 3.13.11 上重建，与 0.6.1 发布包逐字节一致。输出目录包含 `.eext`、每阶段原始日志、Skill 测试及 `report.json`。321 项扩展测试通过。三个 Codex 案例在干净的宿主测试修订 `08f1ed2` 上运行，五处实际加载均记录同一安装包 SHA-256。要离线复核实机 ZIP，请另检出该修订，并使用资格报告里的完整命令；发布标签还包含后续归档的材料。[本版实机验收](evidence/qualification-v061.md) · [正式安装包、第三方许可与校验和](https://github.com/MRNOBODY-ZST/ChatElectra/releases/tag/v0.6.1)

`--revision` 只决定临时检出的版本，当前工作目录仍处在原来的提交。`300d016` 的控制器仅在 C 提供 `--harness` 参数。前文的工作台 `inspect_active_board` 与 A、B、C 三个 Claude 命令在 `540eb29` 及当前主线均可使用。要重建自有版本，将 `--revision` 换为对应提交，并将 `--sha256` 换成该版本的已知包摘要或省略该参数。[Claude 案例 A 的控制器与宿主版本](../evaluation/claude-mcu/540eb29-1e8057ab/README.md)

## 记录一次独立复现

如果你在另一台电脑上试用，可以在项目 Issues 附上提交号、EDA 与插件版本、Node/Python 版本、使用的案例、是否启用模型与实际选择的 CLI。Claude 案例 C 另记 `--evidence-mode`。成功时附上每次 `verify` 返回的案例名、运行 ID 与 `reportHash`，并记录在工程树实际打开的 PCB 或原理图。失败时附上失败命令、具体阶段、相关错误行及重试结果。公开粘贴前可隐去 Windows 用户路径和账户信息。[提交使用反馈](https://github.com/MRNOBODY-ZST/ChatElectra/issues)
