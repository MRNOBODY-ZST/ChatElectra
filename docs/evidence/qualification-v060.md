# ChatElectra 0.6.0 三个 Codex 整例实测

三例在 Windows、LCEDA Pro 4.1.128、Node 24.14.0、Python 3.13.11 上各新建一次工程，使用同一个冻结提交 `300d016a33410268a6b4766cd622e00b9a9ec617`。独立检出执行 `npm ci`、TypeScript 检查、构建及 264 项插件测试。生成的扩展包 SHA-256 为 `2acd11c69c395eae1ad71041cfc5b6692eca040936ca32da198c5858a9038e7d`。三次结束后分别执行冻结版本的 `companion verify`。A 建板与验收、B 建板与重开、C 恢复评测共五次激活都从实际加载的归档字节算得该摘要。[逐项机器回执](qualification-v060.json)

| 案例 | Codex 作出的决定 | 重开后的读数 | 含建板、模型与验收的墙钟时间 |
| --- | --- | --- | ---: |
| A · 两层 MCU | 模型选 0 mil 的串阻列位后发现一处间距违规，接着选 −45 mil。宿主移动 8 只串阻并求解布线 | 16 个目标网全部连通，43 段目标铜共 6,074.265 mil，新增目标过孔 0。全板飞线 16 → 0，DRC 33 → 0。制造导出核对 25 件与 4 个非金属化孔 | 127.175 s |
| B · 四层接口改版 | 模型两次读取同一源板的 J1、J2、R1、R2，向东北、东南两路分别给出 J2、R1、R2 的绝对位置和四个 UART 目标网。两个模型回合分别用时 26.537、26.814 s | 各移除 4 条旧线，写 8 段顶层铜，新增过孔 0。两版从改位后的 13、12 项 DRC 降至 0。独立会话逐板核对源板与两块终板，每板 44 件、88 脚、42 条双端铜链、43 网零飞线 | 296.492 s |
| C · 闭环隔断 | Codex 根据控制器提供的本次铜环证书选择停止并恢复，输出内外端点、两层和八条锁铜的实际身份 | 目标新增铜 0，目标飞线 1 → 1。恢复后设计摘要一致，初始 4 项 DRC 逐条相符 | 60.635 s |

A 的 33 项源板 DRC 含 32 项 `Common / No Connection` 和 1 项 `Import Changes / Netlist Error`。保存工程中源 PCB 有 Physical Board 归属，默认布局／布线副本已游离。目标走线的改善有端点连通回读支持，消失的网表错误单列。B 的两个终板同样使用默认 PCB 副本，另按源原理图对 88 个物理焊盘逐脚核验。需验收 0.6.0 的独立配套原理图时，使用单独的 Key-Gle 专项试验。[配对副本专项](../../evaluation/native-holdout/README.md)

本组模型为 Codex CLI 0.175.0、配置模型 `gpt-6.2-astra`。三案各运行一次，三个运行 ID、每次模型行动、PCB UUID、DRC 与报告哈希见同目录机器回执。

Codex CLI 在这五次决策中返回了 token 用量。A 的两次决策合计输入 37,302、输出 100；B 的两次决策合计输入 112,458（其中缓存命中 107,264）、输出 652；C 的一次决策输入 18,078、输出 295。保留 CLI 的原始字段，缓存命中包含在输入计数内，推理输出包含在输出计数内。订阅或 API 的实际扣款需以账户账单为准。以下命令从仓库根目录读取下载的 ZIP，以已发布的资格记录、每次报告的哈希及 B 的子报告哈希绑定各回合。[每次决策及按案例小计](model-usage-v060.json)

```powershell
python evaluation/replay_model_usage.py ./ChatElectra-0.6.0-native-evidence.zip docs/evidence/qualification-v060.json
```

## 离线核对发布证据

解压 `ChatElectra-0.6.0-native-evidence.zip`，在解压根目录打开 PowerShell。另准备干净的产品 Git 检出，切到上述冻结提交，把发布的 `chatelectra-bridge-0.6.0.eext` 放进其 `extension/build/`。下方核验只读取证据与该检出，运行需要 Git 和 Python 3.11+。

```powershell
$src = Read-Host '请输入冻结产品检出的绝对路径'
$commit = '300d016a33410268a6b4766cd622e00b9a9ec617'
$sha = '2acd11c69c395eae1ad71041cfc5b6692eca040936ca32da198c5858a9038e7d'
python -B ./qualify_release.py --checkout "$src" --runs ./runs --revision $commit --sha256 $sha --out ./replay.json
if ($LASTEXITCODE -ne 0) { throw '请检查 replay.json 中的具体缺项或差异' }
(Get-FileHash ./replay.json).Hash -eq (Get-FileHash ./qualification.json).Hash
```

压缩包含 `runs.sqlite3` 的 SQLite 备份、三例运行清单、B 的两份完整工程、A 的原生工程与制造导出。A 的 `input/case-input.json` 公开副本仅将 `projectPath` 改为同目录的工程文件名。原文件 SHA-256 为 `c09dbba6a44e35ba85c0a7773d0375293408daed6459465dbee57c5b907c189b`，公开文件为 `11507a7881edd17c713f2a8c34117527093b57189cd0995697976d374b876f9b`。模型观测、板号及五次包摘要均可按原回执复算。统一核验器来自证据提交 `a00c7f2`。[核验器与使用参数](../../evaluation/qualify_release.py)

## 新建工程重跑三案

在冻结产品检出根目录运行。选用可调用模型的 Codex 配置和已启动的 LCEDA Pro；A、B 需要能查到系统库器件。每次重跑会有新的 PCB UUID、模型行动及运行时间。

```powershell
$runs = Join-Path $env:LOCALAPPDATA ('ChatElectra/qualification-' + [Guid]::NewGuid().ToString('N'))
foreach ($fixture in 'mcu-2l','eco-4l-bank','blocked-channel') {
    $result = python -B companion/chatelectra.py --runs $runs run $fixture --model | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0) { throw "案例 $fixture 未通过，请检查本次归档" }
    python -B companion/chatelectra.py --runs $runs verify $result.id
    if ($LASTEXITCODE -ne 0) { throw "案例 $fixture 离线复验失败" }
}
```
