# OSHWHub 画板训练

[当前交接](../progress/NEXT.md) · [覆盖清单](../../docs/PCB-Training-Coverage.md) · [任务清单](TODO.md) · [选题表](projects.md)

## 在 Mac 上接手 M2C7 之后的训练

**Mac Lite 中的 PROMPT.md 是历史快照。** 接手先读本页，核当前委托和仓库版本，再参考包内恢复步骤。示例里的安装、训练、推送、项目写入或监控授权都不能移作当前授权。仅恢复时停在只读核验。获准另开批次后，按现版[阶段计划](PLAN.md)、[单批任务书](REROUTE.md)及[每轮主 Skill 同步](../SKILL-TRANSFER.md)执行。旧包中“先入库再提交”的顺序已失效。新案例先提交正式方法和同名凭据，校验与入库均用 `--current` 复核现版。旧包的版本号、计数及下一题仅用于比对历史基线。

切到包含本文件和[轻量迁移包](ChatElectra-Mac-Lite.zip)的 `codex/self-study-20261225` 分支，保留完整 Git 历史。交接基线为 `b9504301171bddd14041895135b1b1601cfd75c3`。在仓库根目录用 macOS 终端运行以下命令，校验[压缩包摘要](ChatElectra-Mac-Lite.zip.sha256)和解压后的文件。

```sh
(
  set -eu
  git merge-base --is-ancestor b9504301171bddd14041895135b1b1601cfd75c3 HEAD
  cd training/oshwhub-study
  shasum -a 256 -c ChatElectra-Mac-Lite.zip.sha256
  mkdir -p "$HOME/Downloads"
  unpack="$(mktemp -d "$HOME/Downloads/ChatElectra.XXXXXXXX")"
  unzip -q ChatElectra-Mac-Lite.zip -d "$unpack"
  cd "$unpack/ChatElectra-Mac"
  shasum -a 256 -c SHA256SUMS.txt
  printf '%s\n' "$PWD"
)
```

在仓库根目录查阅输出目录里 `PROMPT.md` 的恢复段落。将任务书中的 `HANDOFF` 设为刚才打印的实际目录，跳过重复克隆。先审阅 `restore_knowledge.py`，用仓库外的 Python 虚拟环境执行恢复。完整恢复应读回 22 篇当前案例、27 个修订和 146 个项目知识片段。只用 `lessons/` 的当前文件重建会遗漏历史版本。已有库不一致时保留原库，另选空路径。若工作树已有更新案例，先在交接基线的独立工作树核验旧库，避免回退新内容。

包中只有任务书、启动说明、脱敏案例修订、恢复脚本和校验清单。私有工程、截图和密钥留在本机。仅恢复环境无需启动训练。获委托继续时，先查有无后续活动批次，保留 M2C7 的结项结果。

## 连续训练与知识库

当前连续系列按[阶段计划](PLAN.md)依次练固定布局复布、固定框打乱重排和自主板框，使用[单批任务书](REROUTE.md)。下方的 W01 等历史练习保留独立进度。先查[候选经验](../../.agents/skills/learn-routing-style/references/oshwhub-lessons.md)，评审按当前问题查本地案例。按板族记录跨板验证，原始证据留在本机。每轮把脱敏复盘放到 `lessons/`，案例文件名去掉 `.md` 就是文档 ID。按[每轮主 Skill 同步](../SKILL-TRANSFER.md)同时在 `transfers/` 留同名凭据。普通设计直接从正式 Skill 读实操方法。

以下命令在仓库根目录运行。第一条只读核对所有现有案例。第二条按主题检索。新工作树或索引缺失时，最后一条可把列出的已核案例写入当前工作树使用的本机知识库。相同文档 ID 保留修订历史。

```powershell
python -X utf8 training/tools/oshwhub_lessons.py
python -X utf8 knowledge/kb.py search "定位槽 间距" --scope project:oshwhub-routing --mode hybrid
python -X utf8 training/tools/oshwhub_lessons.py --sync 20261226t154048z-k7p3
```

## Goal

能从一份功能说明画出可读的原理图和可改动的 PCB。拿同一组焊盘和同一组限制解释，哪几毫米、哪个转向或哪个孔，是因为前面哪一处选择造成的。每次保留被否决的方案及证据。练习不下单、不上电，第三方工程、下载附件、个人信息和私有副本留在本机。

## Plan

1. **S，读文字画图。** 单独登记已知的器件和此前见过的 BOM 信息。先核封装、脚序和数据手册，在嘉立创独立工程画图并重开核网表，冻结后才解读原图。对比页与区块的边界、总线可追踪性、线宽和间距、极性、未接脚、型号和备选。报价按相同日期、币种、数量档和装配口径，缺价单列。
2. **P，先摆再布。** 冻结输入网表与接口方向，归一化层数和机械限制。只取参考外形作为空间预算，先摆功能组，随走线试探收紧边界。保存至少两种试排和选用理由。以每组器件实际焊盘量端点距离、行列偏差、节距、接地与可用通道。布线碰壁时允许回到摆件，保留前后图和代价。重铺、保存、重开再验。
3. **固定布局复布。** 从原板只读归档派生本地副本，核对网表、固定端子、铺铜定义和规则，区分保护的结构铜和可清除的走线、过孔及填充结果。复布前后核对同一批端点、器件位姿与板框。逐网比线长、转折、换层和回流，区分信号孔、地孔与功率孔。若只完成一个局部，明确列出未布区域。
4. **复盘与迁移。** 将可复算的几何问题交给检测脚本。单个布局上的结果只作案例，另一板族复验并保留反例。独立 A/B/C 需隔离和同预算，原板、重画、修订三稿不能充作三个独立样本。把退步和未验证项写入每轮记录与 Skill 复盘。

分解高难度板时先选择一个能封闭验证的功能组，保留与其余页的接口、时序和供电约束。进度按同源板族去重，局部结果不计为整板完成。
