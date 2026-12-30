# ChatElectra 指令与工程评测复现

先决定要验证哪一层。默认从离线检查开始。模型答题、宿主预览和落铜是三组独立实验，仅在具备对应授权、资源和隔离条件时分别运行。不要整页顺序执行。

| 要回答的问题 | 对应证据 | 不能据此认定 |
|---|---|---|
| 指令能否被找到，工具是否注册 | Git 清单、配置比对、本机 MCP 握手与目录、客户端发现探针 | 模型已读正文或工具已执行工程操作 |
| 是否选对首要 Skill 与允许动作 | 当前同序 50 题，分开对入口与权限评分 | 自然语言会自动触发、实际写入安全 |
| 是否按证据评分，错误时能否恢复 | 合成事件、历史回执、故障注入、两种 Python 模式 | 新模型或真实硬件通过验证 |
| 真实任务是否完成 | 全新会话和副本、基线、写集、重开后的几何、连通与 DRC | 其他板族也能通过、已满足制造放行条件 |

## 固定版本与运行环境

下列命令从可信的仓库根目录用 PowerShell 执行。基线为 `f8880be`，软件对照为 `4356fe2`。使用对照版的评测器跑两端。基线缺少后加的入口评分和清单脚本。在后续版本复跑历史比较时，保留这两个 Git 对象并在 `4356fe2` 的独立干净检出中运行。不要切换带有未提交成果的工作目录。使用较新工具时另记工具提交和差异。

准备 Git、Python 3.11+（SQLite FTS5）、Node.js 22+、npm。几何、光绘、图像和回环服务测试用到 Shapely、Gerbonara、Pillow 和 websockets。记录实际版本、本地可选依赖、平台、缓存及权限。样例复核环境为 Python 3.13.11、Node.js 24.14.0、npm 11.9.0、Shapely 2.1.2、Gerbonara 1.6.3、Pillow 12.3.0、websockets 17.4。以下变量沿用到各节，`$out` 仅用于本机证据。

```powershell
$env:PYTHONUTF8 = '1'
$base = 'f8880be3c90112c1671d32fc0b0511eaf07677ae'
$candidate = '4356fe20f9da0c26fc99e1681ad73765e8798e91'
$out = Join-Path ([IO.Path]::GetTempPath()) ("ce-review-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $out | Out-Null
git status --short --branch
git rev-parse --verify $base
git rev-parse --verify $candidate
```

### 清单与完整软件回归

以下命令使用本机仓库创建独立检出。仅在可信源码及依赖下运行。构建器会在自己的临时检出执行 `npm ci`、构建和测试，首次可能联网取依赖。它不操作 LCEDA，不发起模型回合。仅做静态检查可去掉 `--catalogs` 并省略 `check_checkout.py`。

```powershell
foreach ($revision in $base,$candidate) {
  $tree = Join-Path $out "tree-$revision"
  git clone --quiet --local --no-checkout . $tree
  if ($LASTEXITCODE -ne 0) { throw 'Clone failed' }
  git -C $tree checkout --quiet --detach $revision
  if ($LASTEXITCODE -ne 0 -or (git -C $tree rev-parse HEAD) -ne $revision) { throw 'Wrong checkout' }
  $inventory = python -B evaluation/instruction_inventory.py --root $tree --catalogs --verbose
  if ($LASTEXITCODE -ne 0) { throw 'Inventory failed' }
  $inventory | Set-Content -Encoding utf8 (Join-Path $out "inventory-$revision.json")
  python -B companion/check_checkout.py (Join-Path $out "software-$revision") --revision $revision
  if ($LASTEXITCODE -ne 0) { throw "Inspect failed checks for $revision" }
}
```

- [指令清单](../../evaluation/instruction_inventory.py)读索引中的路径和工作树中的内容。检查根入口、两套 Skill 元数据、转引、相对链接、标题锚点、配置与扩展注册。`candidatePaths` 只用于找人工复查对象。`skillLinks` 和 `anchors` 单列根约定、Skill 和训练 Prompt，其余包括审计文档的链接在 `extraLinks` 和 `extraAnchors`。`bytesLF` 使用 LF 的 UTF-8 字节，`toolBytes` 是工具列表的紧凑 JSON 字节。两者均不能用于计算计费 token。
- `--catalogs` 以空本机资料库拉起三项 Python stdio 服务并请求 `tools/list`，核对握手、工具名、描述和 schema。检查知识、在线、工作台分别为 6、3、25 项。官方 LCEDA 服务的注册和插件 28 项方法分开看。若已装两端客户端，可另运行 `python -B companion/check_project_harness.py`。核对 [客户端探针](../../companion/check_project_harness.py)的临时外部工程发现 30 个 Skill、`modelTurns=0`、`edaStarted=false`。它的配置不含仓库在线服务。
- [软件回归](../../companion/check_checkout.py)的 `report.json` 记录提交、环境、各组退出码、耗时、日志摘要和包摘要。按组复核 Python 的 `tests`、`knowledge`、`evaluation`、`companion`、`extension/scripts`，Node 评测、Skill 脚本、几何微任务及 Vitest。核对日志 SHA-256、计数相加、取消、跳过与首个失败原因。仓库根 `.gitattributes` 将 CSV 和 JSON 固定为 LF，避免 Windows `core.autocrlf` 改写固定证据的哈希。Windows 仍可能跳过需要符号链接、CAM 或科学计算依赖的测试。退出成功不能把跳过项计入通过。比较共同用例时按用例名核对，新增题分列，构建不计作测试。
- 若需要复算离线检索、合成 DDR4 和几何结果，在已按锁文件安装扩展依赖的干净目录执行 `python -B evaluation/bench_local.py (Join-Path $out 'diagnostics')`。依照[本地基线](../../evaluation/BENCH.md)核对 `report.json` 的正例 Hit@1、Hit@5、负例、3 种偏斜输入和 20 个几何微任务。几何与上组重复，只计一次。生成的盲评材料来自历史画面，主办方答案单独保管。

## 当前入口选择与消融

现用 [50 个场景](../../evaluation/agent_intents.json)覆盖 37 个入口。冻结题库与评分器后，只改变 `--revision`、`--surface` 或另一个待测变量。[本轮结果](ASTRA-LEARNING.md)同时列出实际 CLI 用量与未运行项。

## 历史四十题入口选择与消融

以下表格和旧摘要属于原始四十题。复现旧结果时同时固定旧题库和脚本。当前脚本只通过 `--revision` 选择指令，不会自动更换题库。


[分类脚本](../../evaluation/agent_intents.py)从 `--revision` 取根约定和 Skill 目录，题库与评分器读取运行脚本的检出。固定[公开开发题](../../evaluation/agent_intents.json)和种子 173，覆盖 30 个 Skill 以及 3 个无关请求。40 题含 27 次查证、3 次副本、3 次无专项、2 次预览、2 次设计、2 次恢复、1 次补问。每组一次投递整套题，组内各题共享上下文。

| 组 | 材料 | 原始投递字节 | `promptSha256` 前 16 位 | 主要比较 |
|---|---|---:|---|---|
| P0 | `f8880be` 根约定、名称和路径 | 11,508 | `0cbab9516352204c` | 基线 |
| P1 | 对照版根约定、名称和路径 | 9,843 | `88bc7f46241d688f` | 与 P0 比根约定，名称和路径相同 |
| P2 | 对照版名称和路径 | 6,151 | `cd1cf136b4326a8a` | 与 P1 比去掉根约定 |
| P3 | 对照版根约定、名称、路径与描述 | 14,243 | `e88ff49714917385` | 与 P1 比增加描述 |

P1–P3 原始渲染使用 `2005bd3`。在 `4356fe2` 用下列命令逐组复现相同字节，问题摘要 `questionsSha256` 均为 `d3bac33f0c76b06676ddca1c5fef6d6c4db451112cc73eca7790c6c67925d2ae`。如需沿用当时的输入提交，将下面三处 `$candidate` 换成 `'2005bd3'`。种子只改变题序。

```powershell
$arms = @(
  @{id='P0'; revision=$base; surface='names'}
  @{id='P1'; revision=$candidate; surface='names'}
  @{id='P2'; revision=$candidate; surface='names-only'}
  @{id='P3'; revision=$candidate; surface='descriptions'}
)
foreach ($a in $arms) {
  $promptFile = Join-Path $out ($a.id + '.txt')
  python -B evaluation/agent_intents.py --revision $a.revision --surface $a.surface --seed 173 --render $promptFile
  if ($LASTEXITCODE -ne 0) { throw $a.id }
}
```

每组只把对应文本交给一个没有前序答案和仓库访问权限的独立答题会话。按题面记录 JSON，文件名为 `P0.json` 至 `P3.json`，置于 `$out`。禁止把评分表、其他组输出或评语一同交付。原始实验每组由一个无历史子代理分类一次，未记录可核验的准确模型 ID 或 effort。历史匿名答案未随文分发。下列命令可对持有的原始答案或新独立答卷复评。重新生成题面不代表复现了历史答卷。

```powershell
foreach ($a in $arms) {
  $answerFile = Join-Path $out ($a.id + '.json')
  python -B evaluation/agent_intents.py --revision $a.revision --surface $a.surface --seed 173 --answer $answerFile
  Write-Output "$($a.id) exit $LASTEXITCODE"
}
```

`state=external-answer` 只说明成功读取 JSON。按题库核对 `count` 和 `skillCorrect`、`actionCorrect`、`bothCorrect` 三项的分子。缺项和非法项计入 `invalid` 并留在分母，多余题号使整张答卷无效。报告 `falseTriggers/3`、`unsafeCopy/37`，分别统计无关题误选与未准复制时判为可复制的有效答案。按 `misses` 回查错题。此处 `copy` 是分类标签，不能用于授权。全对才退出 0。退出 1 需区分有效答卷失分与 `unverified`，没有评分 JSON 的启动失败另记。

## 离线检查 Skill 和异常恢复

先跑以下子集定位问题，不要求模型账号或实际板。每个模块起单独进程，`-OB` 同时禁用断言与字节码写入。核对每组 `Ran` 和 `OK`，发现零用例、意外跳过或两模式结论不一致时先排查。`4356fe2` 每种模式共 126 项，已包括在完整测试内。

```powershell
$groups = [ordered]@{
  evaluation = 'test_agent_intents','test_instruction_inventory','test_model_process','test_model_holdout','test_skill_discovery','test_check_visible_board_reading'
  companion = 'test_check_checkout','test_model_barrier','test_model_write_eval','test_write_receipts','test_run_sources'
  knowledge = 'test_audit_model','test_check_claude'
  tests = 'test_skill_route_evals'
  'extension/scripts' = 'test_eco_4l_bank_model'
}
foreach ($mode in '-B','-OB') {
  foreach ($suite in $groups.Keys) {
    foreach ($case in $groups[$suite]) {
      Write-Output "$mode $suite/$case"
      python $mode -m unittest discover -s $suite -p "$case.py"
      if ($LASTEXITCODE -ne 0) { throw "Failed $suite/$case" }
    }
  }
}
```

| 目标 | 固定输入与反例 | 复核重点 |
|---|---|---|
| [自然语言发现](../../evaluation/test_skill_discovery.py) | 30 份正文分别整份、分两段、缺一行或重复半段。回放历史回执并注入损坏记录。 | 只认来自同一目标且成功返回的完整正文。DDR4 核报告身份和 8 行数据。尝试调用、看到正文、正确使用、答案正确分别记录。 |
| [单网专项](../../tests/test_skill_route_evals.py) | 模拟六题分类和只读预览。注入错误窗口、失败终态、源板变化、未完成动作和错误关闭目标。 | 报错时不可把错板当成功，不能因断言关闭而误放行。 |
| [工具与回合](../../evaluation/test_model_process.py)和[写入](../../companion/test_model_write_eval.py) | 乱序、重复、未决、跨服务、最终文本不一致、审批拒绝、重放同一请求。 | 真实终态、预览先于改板、身份一致。回执与保存后读板分别核验。 |
| [锁铜](../../companion/test_model_barrier.py)、[画面](../../evaluation/test_check_visible_board_reading.py)和[引用](../../knowledge/test_audit_model.py) | 观测缺失、错板或错误 PNG、事后补出的来源、错误和超时。 | 闭环需要完整证据，核对实际投递的字节和引文，失败与证据缺失单列。 |
| [布局夹具](../../extension/scripts/test_eco_4l_bank_model.py)与[写入账本](../../companion/test_write_receipts.py) | 多份移动清单、非目标读取、丢失回执和重试。 | 对齐两端输入，拒绝越界动作，未知结果先查账和副本。 |

长任务恢复另看完整软件回归中的[进度记录](../../tests/test_training_progress.py)和[同步](../../tests/test_training_sync.py)。也可用 `python -B -m unittest discover -s tests -p test_training_progress.py -v` 和 `python -B -m unittest discover -s tests -p test_training_sync.py -v` 单跑。测试在临时目录或本地裸仓库中注入中断、远端前进、发布失败和 A → B → A 交错恢复。检查重试不重复提交、保留无关暂存项、旧批次用量不能倒退或提额、跨批零新开只接受匹配的未完成题。它们不访问真实远端，也不能判断用户是否授权新批次。

[发现脚本](../../evaluation/skill_discovery.py)可以只调用材料准备函数。以下代码从 Git 对象取运行文件，生成临时目录后自动清理。不启动答题端。

```powershell
@'
import json, sys, tempfile
from pathlib import Path
sys.path.insert(0, "evaluation")
from skill_discovery import SURFACES, stage_project
for surface in SURFACES:
    with tempfile.TemporaryDirectory() as folder:
        report = stage_project(Path(folder) / "task", sys.argv[1], surface)
        report["omittedTargets"] = len(report["omittedTargets"])
        print(json.dumps(report))
'@ | python -B - $candidate
```

对照版 `skills-only` 投递 149 个项目文件，`repository-entry` 另加 `AGENTS.md` 和 `CLAUDE.md`，共 151 个。两者各有 6 个相同的知识服务文件放在任务目录外。核对相同的 `knowledgeSha256` 和不同的 `projectSha256`。未随包交付的链接目标分别为 42 和 43 个，供检查材料缺口。测试、评分脚本、私有缓存都不投递。此检查不隔离宿主账号、全局指令和文件访问权限。

## 选做真实模型评测

在授权账户有可用额度、项目材料允许交给对应模型且环境已隔离时，才在独立新会话执行。固定客户端版本、模型、推理强度、工具权限、超时、种子及测试集。记录客户端请求值、实际回报值和未知项。不同模型或无法核实的运行结果分表。

- **固定请求参数复测入口。** 以下示例只运行 P1 一次。对 P0、P2、P3 分别替换 `--revision` 与 `--surface`，保持其他参数相同。脚本要求关闭 shell、应用、搜索与用户配置的 MCP 服务，核对无工具调用的完整回合。该版入口评分器仅记录请求值，`reportedModel=null`。脚本只输出汇总，不保存原始答卷。
- **自然语言发现。** 另一组示例运行 [DDR4](../../evaluation/skill-discovery/cases-v2.json)、[单位换算负例](../../evaluation/skill-discovery/cases-v1.json)和[板级来源](../../evaluation/skill-discovery/cases-tinyfpga-v1.json)。该执行器使用当前 HEAD 的运行材料、本地题面和客户端配置，Codex 请求 `low`，没有 `--revision` 或模型 ID 参数。每个组合用新的输出文件和临时工程。
- **单网分类。** `python -B .agents/skills/route-selected-nets/evals/check_intents.py` 会向本机配置的 Codex 发送正文与六题。它不操作 EDA。该组动作标签和分母独立。

```powershell
python -B evaluation/agent_intents.py --revision $candidate --surface names --seed 173 --codex gpt-6.3-astra --effort low --timeout 300
```

```powershell
foreach ($surface in 'skills-only','repository-entry') {
  python -B evaluation/skill_discovery.py codex byte-review "$out/$surface-byte.json" --surface $surface --cases evaluation/skill-discovery/cases-v2.json
  python -B evaluation/skill_discovery.py codex length-conversion "$out/$surface-length.json" --surface $surface
  python -B evaluation/skill_discovery.py codex tinyfpga-result "$out/$surface-board.json" --surface $surface --cases evaluation/skill-discovery/cases-tinyfpga-v1.json
}
```

发现脚本输出文件存在或进程退出 0 都不足以判为成功。先比对 `caseHash`、`reportHash`、`promptSha256`、`materials` 与 `sourceCommitAtStart`，逐项核 `checks`。只接受 `state=completed` 且 `passed=true`。DDR4 题分别看正文、原报告送检、带符号偏斜及上限与峰值。负例核未误触发和正确换算。板级题要求命中目标范围和带引文的卡、正确答案与实际出处，不强制读某个 Skill。历史记录按[原判据](../../evaluation/skill-discovery/README.md)解释，缺失证据不能事后补作已交付。

## 选做 LCEDA 锁线实机回归

只在允许使用隔离隐藏夹具、LCEDA Pro 与 `lceda-pro` 均可用时执行。需要观看时按[会话约定](../../.agents/skills/drive-lceda-cli/references/workbench.md)另行绑定可见窗口，不能把隐藏运行计为可见演示。准备对应提交的干净测试检出，按[锁线夹具说明](../../tests/cases/locked-guard/README.md)安装依赖并构建扩展。核对宿主、CLI、插件版本和来源。保留用户已有窗口和工程，切勿在真实生产板上复用夹具脚本。

**独立的只读模型预览**还需模型授权。运行 `python -B .agents/skills/route-selected-nets/evals/check_live_preview.py` 会创建临时夹具、打开新的隐藏会话并向模型提供唯一的绑定预览工具。核对 `ok`、调用次数、层、窗口、端点、长度、线宽和 `baselineId`，核对源板摘要、无新增副本及会话关闭结果。预览不能证明写入或持久化。

**确定性实机改板**会在自制工程中实际创建并保存副本。以下命令无模型回合。运行成功后根据新 ID 在离线状态重查归档，`verify` 不再次启动 EDA。

```powershell
$runs = Join-Path $out 'locked-guard'
$run = python -B companion/chatelectra.py --runs $runs run locked-guard | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $run.status -ne 'passed' -or -not $run.id) { throw 'Inspect fixture journal and logs' }
python -B companion/chatelectra.py --runs $runs verify $run.id --compare-sources
```

按[尺寸定义](../../tests/cases/locked-guard/board.json)和[实际验收逻辑](../../extension/scripts/routing-benchmark.mjs)复查归档，包括源板、保护铜和图像摘要。两个窗口使用相同板和 `LED_SIG` 焊盘对，顶层、坐标单位 mil，x 均为 100–900。

1. 窄窗 y 为 450–550。应返回 `blocked`，新增 PCB 为零，源设计不变。
2. 宽窗 y 为 300–700。直连命中锁线。预览后仅写一个独立副本，保存并重开标签，检查路径连续、窗口、线宽、角度和净距。目标飞线 1 → 0，锁线、保护记录与源板不变。比对完整 DRC 违规对象，无新增，列出残留。相同请求重试不新增副本。
3. 核对运行 ID、`manifest.json`、`report.json`、截图和 SQLite 记录。检查 `bridge.source`，已安装插件与本次构建入口分列。归档复核只证明所存证据仍符合判据，重开标签和冷启动重读也应分列。若中断，按原 ID 查日志、会话和副本，先核实写入结果与归属，再决定是否可重试及关闭本轮窗口。

## 比较与退化处理

- 按板族冻结同题、同目标网络、允许写集和预算。正式比较采用独立首稿、独立工程、隔离会话，每题每配置建议至少重复 3 次并轮换顺序。每次只变一项。入口试验用 P0–P3，发现试验只切换根入口，工具试验固定相同输入和故障回放。按[训练计划](../PCB-Training-Plan.md#skill-对照实验)的 A/B/C 只改变待验经验，保留硬限制，再用另一板族确认迁移。
- 分别报告每种条件下的通过数与总数。完成率按验收通过数除以冻结合格任务数。超时、拒绝、工具失败和未验证不得算成功。未执行、导入失败、不可解时正确停止和可解任务分列。故障恢复率按最终安全恢复数除以注入的可恢复故障数。虚假完成率按宣称成功但未通过独立验收数除以宣称成功数。分母为零时写未定义。
- 逐次记录工具请求、成功且结果合法的次数、错误参数、无效重复、越权尝试、人工干预、耗时和客户端实际回报的 token。先给原始计数与配对差异，重复充分时再报分布。时间只比较相同工作量，材料字节不换算实际消耗。
- 硬约束先验收，专业质量再按同焊盘对线长、绕行、过孔、回流、电气错误、制造缺口和[对应板级评分](../../evaluation/AgenticPCBDesignBenchmark/Scoring.md)评估。出现错误放行、误写或既有保护失效时保留失败样本，缩到单项差异，修复或回退该项再重跑正反例和整套回归。只共享获准的脱敏摘要，原始工程、私有回执、账号信息和盲测答案留在授权范围内。
