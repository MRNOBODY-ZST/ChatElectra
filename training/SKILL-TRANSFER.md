# 每轮怎样把经验带回实际设计

只在受托训练、首稿冻结后由评审侧收尾。**每个独立结论都要能从日常画板入口找到并复核。** 先核对开题时记录的 `git rev-parse HEAD`，复盘和发布共用该基线。中断时先保存私有状态、未决请求和恢复点。收尾失败只补缺项，不再写板或重开题。

## 哪些内容进入主 Skill

| 发现 | 本轮操作 |
|---|---|
| 新测法、漏检、反例、旧规则失效 | 在相应主 Skill 的正文或直接链接的参考页写触发条件、比较对象、测法、何时否决及如何复验。同步收窄或撤回错误判断。可计算项优先补工具和回归，把调用条件和结果解释写进实操页 |
| 单板效果、证据冲突 | 立即把能复核的部分写成条件检查或候选对照，列出可能退步的指标。原板坐标、个案阈值、预测与答案留在案例侧 |
| 既有方法已覆盖，或本次仅因缺料、权限、超时而暂停 | 引用实操页现有原文，注明本轮如何触发、何处受阻及下次复测。不得用“待验证”跳过已经明确的新方法 |
| 希望改变默认取舍 | 先按[对照实验](../docs/PCB-Training-Plan.md#skill-对照实验)验证另一独立板族、旧例回归和隔离对照。原厂硬约束另附资料版本与适用范围，不等实验才修正错误 |

按任务找正文。原理图与物料看[读图](../.agents/skills/review-imported-netlist/SKILL.md)，摆件看[试排](../.agents/skills/place-interface-group/SKILL.md)，走线与过孔看[布线](../.agents/skills/pcb-routing-style/SKILL.md)，供电与回地看[电源](../.agents/skills/design-power-supply/SKILL.md)，高速与 DDR 看[信号路径](../.agents/skills/review-highspeed-layout/SKILL.md)，收尾看[副本验收](../.agents/skills/review-route-copy/SKILL.md)。器件专项优先写在实际触发的入口。同一方法只维护一处，其他入口链接过去。评审证据留在学习页或本轮记录。

提交前按日常用户问题从主入口走一遍。用同一对端点或负例执行适用检查，记录旧版遗漏、新版输出和未验证项。核对没有同题答案、私人信息或未授权的工程内容。先提交已核的生产方法和相关测试，保留用户改动。

## 两种记录共用的 transfer 数组

每条含四个字符串。正式轮放在摘要顶层，独立案例放在同名凭据中。引用原文时选一段连续正文，避开标题、示例、链接语法和注释。

```json
{
  "transfer": [
    {
      "path": "design-power-supply/SKILL.md",
      "mode": "pending",
      "quote": "区分外设合计、单针能力和板上自耗",
      "reason": "仅核题面，未取得各负载峰值，沿用现行核算方法待复测"
    }
  ]
}
```

- `path` 从 `.agents/skills/` 起算，限非 `learn-*` 的 `名称/SKILL.md` 或同一入口直接链接的 `名称/references/文件.md`。主入口采用普通 Markdown 相对链接。仅用于训练的 `oshwhub-reroute.md` 和代码示例中的链接不算。每条 `quote`、`reason` 各至少八个文字或数字，解释本轮实际证据，勿照抄示例。
- `change` 引用基线没有、已提交的新正文。只改空白、标点或写学习日志不算。新增、修订、合并、收窄、精简都以这个模式列出结果。
- `remove` 引用已撤回的旧正文，另列仍然适用的 `change` 或 `retain` 方法。保留反例和恢复依据。
- `retain`、`pending` 分别表示复用、证据不足。原文在基线和当前提交中都须存在。若同时有新增或修正，逐条列入数组，整体决定用实际改动。
- [校验器](skill_transfer.py)核路径、正文和 Git 版本。它无法判断语义是否完整，评审须逐项对照发现与凭据，判断改动是否相关。未通过时保留原轮号、原稿及预算，查对应错误后修正再验。

## 正式轮及 self-study

续做以最近一次同 `run_id` 的正式 JSON 核对题号、板族、来源、赛道、级别与输入摘要。同批 `cases_started` 是累计值，未增加时只接受同一未完成题的续做。例如第 34 轮 T0022 的正式 `level` 是 `L3`，历史指针中的 `L4` 只是操作注记。恢复时按最新回执核当前对象和步骤，不改原始分级与历史记录。

按[每轮同步](../docs/PCB-Training-Plan.md#每轮自动同步)填写 `record_round.py --example`。用 `repo_commit` 锁定开题版本，有改动时基线应包含上一轮交接。先 `--check` 再写入，核对生成复盘中的主入口和原文。发布前 `sync_round.py` 再查实际提交，已审的前置提交逐个列入 `--include`。获授权才可在正式 main 上发布。没有发布授权就保留本地提交。历史三文件仍按原格式读取，不手改旧记录。

## OSHWHub 独立批次

不改正式轮指针，不向远端发布。设 `base` 为开题时的完整提交号，`id` 为本次脱敏案例文件名去掉扩展名。案例定稿后从仓库根运行以下只读命令。

```sh
python3 training/tools/oshwhub_lessons.py --draft-transfer "$base" "$id"
```

将输出保存到 `training/oshwhub-study/transfers/<id>.json`，填好数组。核对 `source_sha256` 对应 UTF-8、LF 的案例正文。与 `lessons/<id>.md` 一起本地提交。修订时沿用 ID 和原始记录，更新本次修订基线、摘要及方法。随后运行以下命令。

```sh
python3 training/tools/oshwhub_lessons.py --verify-transfer --current "$id"
python3 training/tools/oshwhub_lessons.py --sync --current "$id"
```

第一条只核凭据，第二条通过相同检查后才导入本机知识库并检索回读。新批次两条都带 `--current`，同时核签发版、当前 HEAD 和工作区。记录 `verified_commit`、`current_commit`、`sha256`、`methods` 和回读定位。缺凭据、案例摘要不符或方法无法从对应版本的主入口抵达时，不标结项。批量恢复老案例时不带 `--current`，按凭据签发版本核验，避免把已撤回的旧方法重新写进现版。只有与 `fdc2d07` 完全一致且其后未修改的历史案例可按 `legacy` 恢复。需完整 Git 历史，离线校准包不作正式交接。
