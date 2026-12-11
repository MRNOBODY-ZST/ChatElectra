# ChatElectra 开发交接 · 2026-12-11

**接手起点**　产品与实验的代码基线是 `main@d317342`。本轮开发已暂停。下一位 Agent 恢复开发时，优先处理 TinyFPGA-BX 的第二内层电源面：三个铺铜区的时间戳修正后，工程冷开为零飞线，但强制重铺后再次断连。原版、失败回执、待验证候选均已保留，足以从这里接着做。[项目蓝图](ChatElectra_Project_Blueprint.md) · [项目计划第 10 章与验收条目](ChatElectra_Project_Plan.md) · [开发约定](../AGENTS.md)

## 先拿到正确的工作现场

| 你从哪里接手 | 怎么开始 |
|---|---|
| 作者原工作目录 | 进入 `%USERPROFILE%\Desktop\ChatElectra`，运行 `git status --short --branch`、`git log -15 --oneline`、`git diff -- companion`。这里有通过本机复算、尚未提交的文件，清单见下文。 |
| 从 GitHub 新检出 | 使用公开仓库的 `main`，以 `git merge-base --is-ancestor d317342 HEAD` 核对是否包含交接基线。公开预览标签 `v0.8.0` 指向较早的 `7ca3789`，适合复建发布包。工作台 1.11.0、定位基准与后续电源面研究均在该标签之后。[公开仓库](https://github.com/MRNOBODY-ZST/ChatElectra) |
| 换机器且需要继续未提交实验 | 从原机带走 `%USERPROFILE%\Documents\ChatElectra\Handoff-20261211\ChatElectra-WIP-d317342.zip`。先解压到独立目录，用 `SHA256.json` 核对 12 个文件，再按相对路径与 checkout 比较。包内包含两份已跟踪工作台文件的完整工作副本，遇到后续改动请合并差异。`local-input/` 存放尚待实测的分区候选及上游许可。这是本地交接附件。 |

交接包大小 **289,938 字节**，SHA-256 为 `4414bc9e981160b4beb14b955a2eaf6143c286fa23e5794fe0f5d477c48487d3`。在 PowerShell 运行 `Get-FileHash -Algorithm SHA256 <交接包路径>` 即可核对。它尤其用于恢复重铺检查器所需的 `zone-paired/`，以及原先只存放在临时目录的候选板文件。

## 产品控制链路与版本

用户在 Codex 或 Claude Code 提出任务，需要在嘉立创 EDA 的可见窗口里看到操作。工程动作通过工作台或官方 stdio MCP 进入 `external.chatElectra.*`，插件在目标窗口内调用 `eda.*` SDK。官方程序 `lceda-pro --mcp stdio` 提供传输和窗口管理；日常看板、改板按插件接口执行。历史实验中还有直接使用 CLI 或 headless 的夹具，引用结果时要注明宿主模式。[工作台操作说明](../companion/README.md) · [官方 MCP 传输实现](../extension/scripts/official-mcp.mjs)

| 版本 | 已经验证的能力 |
|---|---|
| 插件 **0.6.1**，稳定版 | LCEDA Pro **4.1.128** 上同一 EEXT 完成 Codex A/B/C 三案。在作者机器上，常规安装的 0.6.1 也在可见 TinyFPGA 窗口建立了带原理图的副本，补回 1 段 LED 顶层铜，保存重开后 LED 飞线 1→0、全板 DRC 21→19，原记录和锁定对象变化均为 0。[三例验收](evidence/qualification-v061.md) · [可见补线](evidence/visible-led/README.md) |
| 插件 **0.7.0**，导航预览 | 可从工程首页列 Board、打开指定 PCB、按图元中心定点缩放。已在独立可见窗口加载预览包入口验证。[导航回执](evidence/visible-navigation-070.json) |
| 插件 **0.8.0**，建板预览 | 在本地目录创建 EPRJ3 工程、首块配对 Board，再加第二块 Board。冷开后两块 PCB、各自的原理图与 P1 页身份一致。实机在隔离命名空间运行发布包入口，常规安装仍是 0.6.1。发布 EEXT 的 SHA-256 为 `ffa6737a9d2dfffacff0a8173e8bd3491197f38f3781d289ae5cd34387c45fb1`。[发布包](https://github.com/MRNOBODY-ZST/ChatElectra/releases/tag/v0.8.0) · [实机回执](evidence/visible-project-creation-080.json) |
| 工作台 **1.11.0**，已提交 | `locate_board_object` 返回定位确认，`show_board_object` 返回图像，`capture_board_view` 将宿主原生图像直接交给 Harness。工作树另有 **1.12.0 草稿**，增加两项 KiCad 离线文件工具。[工作台入口](../companion/workbench_mcp.py) |

**重新连接时**，先用 `list_visible_eda_sessions({})` 根据工程路径选窗口，读 `bridgeInfo()` 和 `inspect_active_board({session})`。若 0.7.0+ 的窗口停在工程首页，从 `list_project_boards` 取工程与 PCB UUID，再用 `open_project_board` 激活。后续查询和写入都绑定这次实际读到的 UUID。原机的两个演示工程位于 `%USERPROFILE%\Documents\ChatElectra\TinyFPGA-BX-LED-20261211-141351\` 与 `ChatElectra-Workbench-20261211071258306\`（同一父目录）。历史 session ID 会失效。另开可见实验工程时使用 `headless:false`，结束时核实路径，只关闭本次创建的测试会话。[首次连接与建板](../companion/README.md)

## 改哪里，如何验

| 任务 | 实现入口与验证方式 |
|---|---|
| 改宿主插件或板级写入 | TypeScript 注册入口在 `extension/src/index.ts`。建板看 `project-creation.ts`，导航看 `project-navigation.ts`，布线和副本看 `route-path.ts`、`routing.ts`、`board-copy.ts`。目标网、层、源板和可写范围由预览确定，同一写意图重试复用 requestId。原生求解在保存前审查完整写集，再核对副本连通、逐项 DRC 和保护对象。[插件入口](../extension/src/index.ts) · [副本验收 Skill](../.agents/skills/review-route-copy/SKILL.md) |
| 改 Harness 命名工具或自动规划 | Python 工作台在 `companion/workbench_mcp.py`。Node 适配器在 `extension/scripts/`，单网入口是 `plan-selected-net.mjs`，多网入口是 `multi-net.mjs`。测试分成接口参数、几何求解、真实插件回读三层。新增工程动作应同时检查板号错配与重试行为。[布线 Skill](../.agents/skills/route-selected-nets/SKILL.md) · [工程接入与重放](../companion/README.md) |
| 增加 Skill 或知识 | 两个 Harness 的入口分别在 `.agents/skills/` 和 `.claude/skills/`。知识卡、证据与检索开发题位于 `knowledge/{cards,evidence,queries}.json`，检索使用 SQLite FTS5/BM25 和本地稀疏向量。当前 **12 个任务 Skill、75 张卡、66 份来源、204 处引文**。混合检索首位 104/111、前五 111/111，另有 13/13 道无证据题返回空。新增卡需有适用范围、固定来源和查询题，模型自主选 Skill 的表现另用真实 Harness 检查。[知识库与命令](../knowledge/README.md) · [Skill 发现评测](../evaluation/skill-discovery/README.md) |

## 可以引用的验收结果

- **三个项目案例。** 0.6.1 同包各跑一次。A 的 25 件 MCU 板连通 16 个目标网，DRC 33→0，其中有一项原理图网表提示随复制范围变化；B 的 44 件四层板完成两种接口改位，重开后各有 43 网零飞线、零 DRC；C 识别两层共八段锁铜，恢复原设计及原有四项 DRC。两个冻结的六板评测各为 **0/54** 整例通过。后续同板的局部补线成绩另行保留。[A/B/C 实机报告](evidence/qualification-v061.md) · [六板工程回归](../evaluation/holdout-v2/README.md)
- **G5 定位性能。** A2 上同一组 120 个图元，0.6.1 经完整工作台调用取得文本确认的 p95 为 **710.04 ms**。0.7.0 经已连接的官方 MCP 取得倍率定位应答的 p95 为 **57.36 ms**，收到首张匹配目标像素的截图为 **1221.76 ms**。这些数字的计时起止不同。显示器刷新及人眼可见时刻尚待测量。[逐目标样本、反例与计时定义](evidence/a-visible-locate-070/README.md)
- **视觉识读。** Codex 与 Claude Code 分别通过工具取得同一张冻结的宿主 PNG。Codex 读对三项但出现两个未分类错误事件，Claude 读对两项。两者均未通过预先冻结的严格判据。板级电气判断仍须查图元、网络和 DRC。[题面、参考图、模型回执](../evaluation/visible-board-reading/README.md)
- **制造保真。** Qwiic Twist 的显式铜盘外径已核对 110/110 项。与原厂拼板的 59 孔对齐后，J7 六个编程触点底面各多开约 0.586 mm² 阻焊窗，四个支柱孔的双面环形开窗缺失。后续制造验收要继续分别核对铜、钻孔、阻焊及最终光绘。[原厂及 KiCad 制造图对照](../evaluation/qwiic-twist-drills/mask-review/README.md)

## 当前技术阻塞：TinyFPGA-BX 电源面

以下三次观测的输入不同。判断一次改进是否完成时，须同时查看**可编辑母区**（`POUR`）和**已算出的填充**（`POURED`）。

| 输入或操作 | 实际结果 |
|---|---|
| 原始 KiCad 格式 4 板，三个 zone 都是 `tstamp 0` | 宿主只保存 In1.Cu 的 GND，冷开有两条 `+3V3` 飞线。单独调换三个区的顺序仍然如此。原板上 U1.C6、C8、H8 的扇出与过孔均有可复算的接触证据。[原板铜路](../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/power-plane/README.md) |
| 只把三个时间戳改为 1、2、3 | 初次导入读到 GND、+3V3、+1V2 三份填充。与真实原理图配对的工程在冷开与异地解包后均读到 44 个共同器件 UID、224 个逻辑端点、231 个物理焊盘，全板飞线 2→0，DRC 19→16。源 `+3V3` 的两个母轮廓分别为 5 和 12 顶点，宿主只保留第二个，虽然缓存中的 1,438 个填充顶点仍与源对得上。[三臂对照及逐顶点证据](../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/zone-import/README.md) |
| 对上述配对工程的独立副本强制重铺 In2.Cu、保存、再冷开 | `+3V3` 填充图形面积 **389.431922→6.128418 mm²**，重新出现 U1.C6–C8 飞线，完整 DRC **16→18**，新增两项均是对应焊盘的 No Connection。面积来自原生填充图形，制造光绘和实物供电仍是单独的验证项。[强制重铺失败回执与复算](../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/zone-refill/README.md) |

## 暂停处的文件与下一步

1. **先归档已验证的配对工程。** 两个未跟踪脚本是 `evaluation/probe-tinyfpga-zone-pair.mjs` 和 `evaluation/probe_tinyfpga_zone_pair.py`。在 `evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/` 下，`zone-paired/` 和 `zone-paired-2/` 的 ZIP、报告、冷开与移址回执四件均逐字节相同。交接包保留 `zone-paired/` 一份，ZIP 的 SHA-256 为 `9df13e5bf68f663d43b4dce0b4bd3d2fac076feb4bfddeb7cd17e525ddf120ce`。交接时 `--verify` 已通过。恢复时可先从干净 checkout 加入这一份和验证器，核对工程许可、离线负例和重放文档，单独提交。仅克隆当前远端会缺少这个 ZIP，已提交的重铺复算也会读它。
2. **收尾工作台 1.12.0 草稿。** 改动为 `companion/kicad_zone_import.py`、`test_kicad_zone_import.py`、`workbench_mcp.py` 和该目录的 README。`preview_kicad_zone_import` 显示偏移、网、层、多轮廓风险，`prepare_kicad_zone_copy` 按源 SHA 在新路径生成候选。此板三个变更偏移为 222169、258154、299098，得到与实机对照相同的候选摘要 `ff035484845ba9c5467881636437420e67da757baf270328db872b6b276c8ad5`。五项专项测试和工作台 stdio 调用已通过；就绪后按独立功能提交。给用户的结果需保留“待验证重铺”的提示。
3. **验证可编辑的分区方案。** 新候选把带孔的 `+3V3` 母区拆成两个同网简单区。原机临时位置是 `%TEMP%\ce-plane-edit-urblubxd\split.kicad_pcb`，交接包另存 `local-input/split.kicad_pcb`，SHA-256 为 `b7f7c21aa34e4b39eb3176a987d6ffce529ea0f736453950e90330a1c8fa9839`。**此候选尚无 LCEDA 重铺回执。** 先复核源区并集及接缝，再导入独立的可见工程，记录两个分区的宿主 ID、层和边界。强制重铺 In2.Cu、保存、冷开，核验三处供电扇出、接缝两侧实际铜连通性、非目标几何及完整 DRC。保留重铺前后制造图以核查接缝铜隙和与 `+1V2` 的净距。把候选生成方法纳入版本控制后，其他人才能从冻结源板重建该输入。
4. **回写计划与验收表。** 当前计划书和 PDF 有时间更早的知识库统计，赛事表的部分 G5 描述也早于可见窗口实验。采用上文对应回执更新数字与测试口径。两名独立硬件工程师的盲评、新用户独立 Windows 安装复现、打样及充电电流／温升等台架测量，均需要相应参与者。用户最后确认比赛尚未立项，正式目标、权重和提交回执以赛事账号为准。[赛事证据表](contest-evidence.md) · [盲评包](../evaluation/blind-review/README.md) · [独立 Windows 复现](windows-reproduction.md) · [竞赛填报草案](contest-entry.md)

## 第一轮复验命令

以下从仓库根目录运行。需要 Node 22+、Python 3.11+、SQLite FTS5，画布像素复算还需 Pillow。新 checkout 先运行 `npm --prefix extension ci`。这组命令使用冻结文件，可在 EDA 关闭时执行。

```powershell
git status --short --branch
npm --prefix extension test
python -m unittest discover -s companion
python -m unittest discover -s knowledge
python knowledge/evaluate.py
python docs/evidence/visible-led/verify.py
node evaluation/profile-visible-locate.mjs --verify docs/evidence/a-visible-locate-070
node evaluation/profile-workbench-locate.mjs --verify docs/evidence/a-visible-locate-070/workbench-061.json
python evaluation/review_tinyfpga_zone_import.py
```

在原工作目录或补齐交接包以后，再执行以下三条。交接时当前工作树共通过 **358 项扩展测试、102 项辅助程序测试、22 项知识库测试**；其中 102 项含 5 项未提交的 KiCad 预检测试。上述定位基准、LED 回执、三区对照，以及下面的配对归档和重铺回执均已在交接时离线复算。

```powershell
$paired = 'evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/zone-paired'
python evaluation/probe_tinyfpga_zone_pair.py --verify $paired
python evaluation/review_tinyfpga_zone_refill.py
python -m unittest discover -s companion -p test_kicad_zone_import.py
```
