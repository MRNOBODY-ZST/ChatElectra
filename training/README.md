# 原理图与 PCB 训练交接

[完整执行 Prompt](PROMPT.md) · [训练计划](../docs/PCB-Training-Plan.md) · [选题库](../docs/PCB-Training-Sources.md) · [Skill 对照实验](../docs/PCB-Training-Plan.md#skill-对照实验) · [每轮自动同步](../docs/PCB-Training-Plan.md#每轮自动同步)

[按 36 块 Benchmark 题板浏览 OSHWHub 项目](../docs/PCB-Training-OSHWHub.md)。表中列出相关评分项、公开证据和缺口。已有训练历史时先读最新进度和[覆盖清单](../docs/PCB-Training-Coverage.md)，按能力缺口选题。

## 启动前先确认训练系列

正式轮和 self-study 查正式指针。OSHWHub 连续系列另读[单批任务书](oshwhub-study/REROUTE.md)，不续写正式指针。两者都按[每轮主 Skill 同步](SKILL-TRANSFER.md)核实正式设计入口。当前分支有新方法而 main 尚未包含时保留本地成果，不能回退到缺少校验器的版本。以下示例只有用户实际发给执行者且包含对应授权时才生效。

## 给下一位 Agent

首次启动或按原余额续做时，发送下面这段。

```text
请在 https://github.com/MRNOBODY-ZST/ChatElectra 安全更新到最新 main，读取并执行 training/PROMPT.md。优先恢复已有进度，按其中的预算自主训练。我授权每轮将脱敏进度、Skill 复盘及验证通过的相关改进推送到该仓库 main，不上传原始工程。现在开始。
```

如果上批已经用完，并希望另开一批，改发下面这段。

```text
请安全更新 https://github.com/MRNOBODY-ZST/ChatElectra 到最新 main，执行 training/PROMPT.md，先复核最新交接、活动题和未决写入。确认上批已用完且已收尾后，我授权新开一批，最多 3 题或 120 分钟，先到即止。若仍未覆盖，优先按 OSHWHub 对照表练 OH-12、OH-13、OH-14，按最新进度跳过已做项目。每轮把脱敏进度、Skill 复盘和验证通过的相关改进推送到该仓库 main，不上传原始工程。只开这一批。
```

默认每批最多 3 题或 120 分钟，先到即收尾。旧批次按余额续做。已明确授权连续多批时，核验远端后可自动续批。只续做既有未完题的新批次填 `cases_started=0`，沿用 `run_id`，交接轮号继续递增。新环境先复算 L3 Run04 和 Run05，过孔钻孔触盘数应分别为 8 和 0。它们用于校准。仅在全无历史时从 OH-00 的 RGB 支路开始。正式盲测由评审者另交匿名题面，解题者不能看到本仓库的参考答案。

## 如何判断上次做到哪里

- 第一轮发布后查看 `training/progress/NEXT.md` 和它链接的 JSON、Skill 复盘。用 `git log -1 -- training/progress/NEXT.md` 查发布提交。首轮之前没有指针。已在别处开始但尚未推送时，先核对原工作区。
- [记录工具](record_round.py)将脱敏摘要逐条与开题基线、已提交的主 Skill 正文及链接核对，按全局轮号生成三份文件。已有方法适用时复用并写明理由。新检查方法须当轮进入实操页，通用默认修改另按 Plan 验证。
- [同步工具](sync_round.py)默认只预览。有执行及推送授权时由 Agent 在每轮末尾调用 `--publish`，核对远端、本轮文件和额外已审提交，再推送并回读。无后台作业。权限不足、远端冲突或回执未知时先保留成果并核对 Git。
- 私有原始进度在 `training/runs/`，仍被 Git 忽略。换机时根据[存档与接续](../docs/PCB-Training-Plan.md#换机器或账号)单独移交获准使用的必要工程和本地状态。不得共享登录凭据。

## 离线交接包

[下载 ZIP](https://github.com/MRNOBODY-ZST/ChatElectra/blob/main/training/PCB-Training-Kit.zip) · [SHA-256](https://github.com/MRNOBODY-ZST/ChatElectra/blob/main/training/PCB-Training-Kit.zip.sha256)

同目录下载这两个文件，执行 `shasum -a 256 -c PCB-Training-Kit.zip.sha256`。解压到独立空目录，读 `ChatElectra-Training/START-HERE.md`。该文件注明快照对应的 Git 修订。离线单题初始化仅作演示，不恢复真实批次或推送。最新 Prompt 和进度始终以获授权的完整仓库为准。

维护交接包时先提交计划、Prompt、Skill 和脚本，再在完整仓库根目录执行以下命令。脚本按 HEAD 白名单构建到仓库外，不自动替换发布文件。确认摘要、解压校准和测试结果后，才将 ZIP 及校验文件一起更新到 `training/`。普通训练轮次只同步记录与改进，不重复打包。

```sh
dest=$(mktemp -d)
python3 training/build_kit.py "$dest"
(cd "$dest" && shasum -a 256 -c PCB-Training-Kit.zip.sha256)
```
