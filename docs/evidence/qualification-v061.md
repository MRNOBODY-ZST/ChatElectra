# ChatElectra 0.6.1 冻结包的三次 Codex 实机验收

LCEDA Pro 4.1.128 从同一个安装包在新工程中完成 A、B、C 三案，每案运行一次。SQLite 共记录 3 次通过。A 建板和布线、B 建板和重开、C 隔断诊断共五次加载，实际读到的 EEXT SHA-256 均为 `03b283261580ba985fddd604355127c5390776698b4cd6a039d7f4d1a0f08fce`。独立检出冻结版本 `08f1ed291fb7b62b298b68a81574bb03b70b1f9b` 后执行 `npm ci`、TypeScript 检查、构建及 321 项插件测试。三案启动时工作树均为干净状态，每次独立复验均核对了 97 个控制程序文件。模型配置为 `gpt-6.2-astra`，工具版本为 codex-cli 0.175.0、Node 24.14.0 和 Python 3.13.11。[三个运行 ID、模型决策与逐项回读](qualification-v061.json)

| 案例 | 模型操作与宿主行为 | 保存或恢复后的观测 |
| --- | --- | --- |
| A · 两层 MCU | Codex 依次选 0 mil（1 处冲突）、选 -45 mil（0 处冲突）。通过布局检查后，宿主移动 8 只串阻，求解 16 个目标网 | 飞线 16 → 0，目标铜 43 段、6,074.265 mil，新增目标过孔 0。DRC 33 → 0。制造导出核对 25 件和 4 个非金属化孔 |
| B · 四层接口改版 | 东北、东南两次决策均读取源板 J1、J2、R1、R2，再给出 J2、R1、R2 的新坐标与四个 UART 网络。两个方案各去掉 4 段旧线并写入 8 段替换线，新增过孔 0 | 改位后的 13、12 项 DRC 均降至 0。新会话重开源板和两个终板，逐板检查 44 件、88 个焊盘、42 条两端铜链，全部 43 网均为零飞线 |
| C · 双层铜环隔断 | 控制器提供本次测得的闭环和端点证书，Codex 指出两层八条锁铜并选择 `stop-and-restore` | KEY_IN 新增铜 0，飞线 1 → 1。恢复后的源板设计摘要与运行前相同，原有 4 项 DRC 逐条一致 |

A 的源板包含 32 项断连和 1 项 `Import Changes / Netlist Error`。源 PCB 属于有原理图的 Physical Board，默认生成的布局、布线副本有独立 PCB 身份。计入布线改善的 16 个网络均有两端物理铜链回读。消失的网表错误缺少原理图修复证据。B 的两个终板也按独立 PCB 保存，本次逐脚对照源原理图的 88 个焊盘。[工程内保存的关联与 DRC 分类](qualification-v061.json)

## 阶段耗时

同一实机证据包还保留了 Codex 的 token 用量。A 两次决策合计输入 37,296（其中缓存 16,768）、输出 21。B 两次合计输入 112,492（缓存 107,520）、输出 652。C 输入 18,091（缓存 16,768）、输出 294。账单金额没有记录。要从原始报告重算，在仓库根目录运行 `python evaluation/replay_model_usage.py <证据ZIP路径> docs/evidence/qualification-v061.json`。[逐回合计数](model-usage-v061.json)

单位为秒。整例时间取 companion 运行日志。用同一台机器另起一个进程，从启动到退出测量 `verify --compare-sources`，列于最后一栏。[时间戳、原件哈希与模型用时](qualification-v061-timing.json)

| 案例 | 启动至建板测量边界 | 边界至 EDA 操作和本次验收结束 | 整例合计 | 另行离线复验 |
| --- | ---: | ---: | ---: | ---: |
| A · 两层 MCU | 37.280 | 91.635 | 128.915 | 0.094 |
| B · 四层接口改版 | 59.194 | 245.502 | 304.696 | 0.093 |
| C · 双层铜环隔断 | 0.111 | 46.477 | 46.588 | 0.091 |

- A 以种子会话关闭、生成 `input/case-input.json` 为边界，已完成系统库放置、保护铜和源飞线核对。后续两个模型调用共 41.606 秒，宿主路由作业调用至结束 4.248 秒。后续阶段还包含重开布线副本、核验和制造文件导出。
- B 以 `source-readback.json` 写盘为边界，包含从原理图导入、布置源板、读取基线 DRC 与飞线。东北和东南两次 ECO 的墙钟分别为 91.558、90.671 秒，其中模型分别占 28.460、26.699 秒。两方案报告写盘至新会话重开报告写盘又用 56.147 秒。
- C 以临时 PCB 文件的 NTFS 创建时间为边界，按文件头的 UUID 核实源板身份。该边界早于打开 EDA 会话与基线检查。后续阶段包含宿主加载、两层诊断、模型判断（21.871 秒）与恢复验证。三种建板边界分别对应各自工作流，时间只代表本组实测。

## 解压复算

从 0.6.1 Release 下载 `ChatElectra-0.6.1-native-evidence.zip` 与 `chatelectra-bridge-0.6.1.eext`。解压证据，在解压根目录打开 PowerShell。准备一个干净的产品检出，将上述 EEXT 放入检出的 `extension/build/`。如需下方的逐字节源码比对，使用与现场相同的 Windows 行尾，例如在新目录执行 `git clone -c core.autocrlf=true --no-checkout https://github.com/MRNOBODY-ZST/ChatElectra.git` 后切换到冻结提交。核验器只需 Git、Python 3.11+ 及下载的文件。[冻结代码](https://github.com/MRNOBODY-ZST/ChatElectra/tree/08f1ed291fb7b62b298b68a81574bb03b70b1f9b) · [下载发布件](https://github.com/MRNOBODY-ZST/ChatElectra/releases/tag/v0.6.1)

```powershell
$src = Read-Host '请输入已切换到冻结提交的产品检出绝对路径'
$commit = '08f1ed291fb7b62b298b68a81574bb03b70b1f9b'
$sha = '03b283261580ba985fddd604355127c5390776698b4cd6a039d7f4d1a0f08fce'
python -B ./qualify_release.py --checkout "$src" --runs ./runs --revision $commit --sha256 $sha --out ./replay.json
if ($LASTEXITCODE -ne 0) { throw '请查阅 replay.json 的具体缺项或差异' }
if ((Get-FileHash ./replay.json).Hash -ne (Get-FileHash ./qualification.json).Hash) { throw '资格回执不同' }
$receipts = Get-Content ./replay.json -Raw | ConvertFrom-Json
foreach ($entry in $receipts.attempts) {
    python -B "$src/companion/chatelectra.py" --runs ./runs verify $entry.runId --compare-sources
    if ($LASTEXITCODE -ne 0) { throw "运行 $($entry.runId) 的源码或证据不同" }
}
```

证据 ZIP 内含 SQLite 备份、三个模型运行清单、A 的原生工程和制造输出、B 的两份完整工程目录，以及 C 的控制器证书和恢复回执。公开版 A 的 `input/case-input.json` 将本机项目路径改为同目录工程文件名，该文件原件 SHA-256 为 `0df91f69122ede063eda7424a79865cb82e81f8ef89e1635a219662f3eeeb1db`，公开件为 `9c4ad1ff92af6d0d7372cb4a457cb7600a4e41b908553b08d9631a7457e9d0b7`。逐项回执中的板号、零件、几何、运行时间与安装包身份可直接对照原始观测。整组资格 JSON 的 SHA-256 为 `3eb4cb01c62afac74dd498197670742324a9f487ac3d47ebc35338a842a3dd16`。

## 用本地 EDA 和 Codex 重新运行

在冻结产品检出中安装扩展开发依赖（`extension/` 下执行 `npm ci`），使用可访问模型的 Codex CLI 和可查询系统器件库的 LCEDA Pro。以下命令从产品根目录运行，每次会新建工程和运行 ID，保存该次的实际决策与结果。

```powershell
$runs = Join-Path $env:LOCALAPPDATA ('ChatElectra/qualification-' + [Guid]::NewGuid().ToString('N'))
foreach ($fixture in 'mcu-2l','eco-4l-bank','blocked-channel') {
    $run = python -B companion/chatelectra.py --runs "$runs" run $fixture --model | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0) { throw "案例 $fixture 未通过，请查看本次日志" }
    python -B companion/chatelectra.py --runs "$runs" verify $run.id --compare-sources
    if ($LASTEXITCODE -ne 0) { throw "案例 $fixture 未通过离线复验" }
}
```
