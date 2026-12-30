# ChatElectra 工程评测

[L0–L8 硬件设计 Benchmark](AgenticPCBDesignBenchmark/README.md) 支持从题面复现原理图，也可从工程副本开始测试 PCB 设计。按板选题请查看[评分细则](AgenticPCBDesignBenchmark/Scoring.md)。临时成绩和运行记录可放在 `AgenticPCBDesignBenchmark/runs/`，该目录已由 Git 忽略。

[本地基线和人工打分](BENCH.md)可一次运行检索、DDR4 合成判例和几何微任务，并用历史板图生成两套新盲码。

20 个几何微任务和六个上游板族的输入、预算、预期断言先于运行冻结在提交 `21802e1`。数据分成合成几何回归、源板导入准备、完整 LCEDA 原生验证三种证据，分别统计。

[PCB 复布与工程证据回归](PCB-BENCH.md)从 10 个 LCEDA 归档版本提取 89 个同端点几何问题，比较寻路器，另核宿主 DRC、差分路径、参考铜、去耦、盘中孔和人工对照。

## 微任务

在仓库根目录运行 `npm --prefix extension ci`，然后运行 `node evaluation/microtasks.mjs`。五类各四个，覆盖焊盘逃逸、绕障、拥塞、局部改版和正确停止。独立检查器重算端点、整段边界、线长、铜边净距与不同网的连续线段距离。改版是求解输入的前后对比；宿主文档的写入与重开由实机套件检验。本次内存回放 20/20 通过。[冻结的问题与预算](microtasks-v1.json) · [逐题结果](microtasks-run.json)

## 六个独立板族

输入来自六个不同的上游项目，每个家族只取一个版本。首次运行先下载固定修订并核对板文件和许可文件的 SHA-256。下载缓存可由 `--cache-dir` 指定。重复运行可以离线使用同一缓存。[来源清单与任务协议](holdout-v1.json)

```powershell
python evaluation/holdout.py --fetch
python evaluation/holdout.py
python evaluation/holdout.py --export ./holdout-masked
python -m unittest discover -s evaluation
```

| 工程 | 铜层 | 冻结网络 | 源板走线记录 | 许可 |
|---|---:|---|---:|---|
| SparkFun Qwiic Twist 旋转编码器 | 2 | ENCODER_A | 241 | CC-BY-SA-4.0 |
| SparkFun 双向电平转换 | 2 | TX_LV | 66 | CC-BY-SA-3.0 |
| Adafruit BMP280 气压传感器 | 2 | CS | 158 | CC-BY-SA-3.0 |
| Adafruit Si5351A 时钟发生器 | 2 | SDA_5V | 102 | CC-BY-SA-3.0 |
| TinyFPGA BX 开发板 | 4 | LED | 822 | CERN-OHL-1.2 |
| Olimex ESP32-PoE 以太网开发板 | 2 | /ESP_EN | 2882 | Apache-2.0 |

脚本在指定网上选取一段直铜，要求其两个端点均能与该网同层其他已保留的铜段端点重合，然后按最长、端点坐标和图层排序。只从原始文件移除该段记录，其他文件字节保留。报告列出原始和遮盖后的哈希、有效端点、参考长度、线宽、层、许可和来源。原始连通铜只供验证；传给求解器的输入使用遮盖后的板。每个划分仅测有限区域的一次局部修复，线段数供了解规模。铜密度、总面积和工作量需由后续原生检查另测。[六板实测输入报告](holdout-preflight.json)

本轮已验证六个源文件、六份许可和六个遮盖输入。通过 `python evaluation/import_live.py` 可在独立 LCEDA 隐藏工程逐一复验官方本地导入，需要已运行的专业版 4.1.128、可用的 `lceda-pro` 和上述源板缓存。脚本使用 `importProjectByProjectFile` 的 `ImportDocument` 选项，仅在临时目录生成离线 .eprj3，并用各自的隐藏会话重开。可用 `--board mosfet-translator` 只测一板。

已成功重开 12 份原板与遮盖板。6/6 的铜层数量、器件位号集合、带网名焊盘的网名/器件/引脚三元组、过孔数量均匹配；目标网实际各减少且只减少所遮盖的一段铜。五份含独立板级丝印文本的原件分别有 19、17、14、86、37 条，其文本和所在丝印面均在宿主查到。Qwiic 的源文件在所查类别中没有独立文本。丝印形状、字形位置、孔径、叠层与规则细节尚需逐项核对。两份 KiCad 板的 `getAllNetsName` 把部分字符串转成大写，而焊盘 API 仍回报与原件一致的网名；比较器把全网名清单登记为不匹配。使用时应结合焊盘和稳定对象映射检测大小写碰撞。[12 份实机导入报告](holdout-native-import.json)

原生 R0、固定策略 R1、Harness R2 每板各三次，共计 54 个原生路线比较槽位。`holdout-preflight.json` 的零次运行只表示该源板准备报告未传入任何原生运行记录。已有铜端点的补接、完整 DRC 和保护对象仍需按相同标准逐次计入成绩。

### 原生试验怎样计数

每次用相同的板哈希、区域、网名和原始层，预算 120 秒、最多两个候选和一次重规划。查询 `python evaluation/holdout.py --results runs.json` 汇总观察到的运行。原生试验每完成一次，保存工具轨迹、源副本身份、真实飞线、许可写集和完整 DRC 对照，生成一份可回查的报告。结果数组的每项记录 `board`、`mode`、`trial`（1–3）、`maskedSha256`、`wallSeconds`、`status`（passed、failed、timeout 或 unsupported）。成功项还需 `candidates`、`replans`、`evidenceFile`（相对 runs.json）、`evidenceSha256`。证据文件须绑定相同的 board/mode/trial/maskedSha256，提供不同的 `sourceBoardId` 和 `copyBoardId`，并记录 `nativeFidelity`、`reopenedConnected`、`noNewDrc`、`protectedRecords` 四个已完成的原生检查结果。

汇总器核对报告哈希、归属及预算，以计划、已观察、通过、三次全过和未跑分别记数。给定上游工程在某个引擎无法表达的任务使用 `unsupported` 并保留明细。对外评价原生通过率时，需另行审阅报告中的原生输出和验证过程，汇总器只核对记录的关联与完整性。按新合格模型或新算法重复试验应使用独立运行目录；已公布的六个家族不参与后续调参。

### 2026-12-10 首轮 54 个槽位

六个板族各测三次、三种模式，按冻结的完整判据 **0/54 通过**。18 个 R2 记录各含一次真实 Codex 工具调用。该轮使用 LCEDA Pro 4.1.128、ChatElectra 0.4.0、Codex CLI 0.175.0，模型配置为 `gpt-6.2-astra`。[逐槽位输入指纹、状态和原始回执索引](holdout-runs-v1.json)

| 模式 | 实测 | 通过 | 宿主、调用或验收失败 | 不支持该输入 | 已封存用时范围 |
|---|---:|---:|---:|---:|---:|
| R0 原生 | 18 | 0 | 18 | 0 | 19.85–81.78 秒 |
| R1 确定性 | 18 | 0 | 0 | 18 | 17.37–22.12 秒 |
| R2 Harness | 18 | 0 | 6 | 12 | 48.48–60.35 秒 |

R0 有 12 次作业状态为 `unknown`，其余 6 次到轮询次数上限仍为 `running`。这 6 次后续状态未知。R1 的 18 次与 R2 的 12 次在局部规划入口返回 `unsupported-board-outline`。另 6 次 R2 来自 MOSFET 和 Si5351，遮盖后目标网的宿主飞线数仍为零。评测器在没有飞线坐标时给定的窗口左界为负，Workbench 转发给 Node 时触发了参数解析错误。首轮没有一例取得满足条件的落铜、完整 DRC 与保护对象回读。六个输入均有未核对的制造层叠、局部规则优先级和原始图元细节，因此完整保真门槛仍未满足。此组结果限定在补接既有铜段任务。

试验将每个遮盖文件导入独立的临时本地工程，为板级导入结果附加空原理图容器以运行桥接。导入器在不同临时工程复用了 PCB UUID。回查时使用遮盖文件哈希、板族、模式和试验号共同定位。计时为原生进程内的读板至最后观测耗时，源文件转换时间另计。三个板族的 R2 批次曾遇到子进程或打开画布超时，部分运行在写出回执前中断；续跑保留已有的回执，只重新执行未存档的槽位。表格中的“实测”以已封存的槽位为分母。

```powershell
python evaluation/holdout.py --results evaluation/holdout-runs-v1.json
python evaluation/run_native.py --board qwiic-twist --mode R0-native --mode R1-deterministic --mode R2-harness --out ./holdout-qwiic-new
```

第一条命令重新校验 54 份回执的字节哈希、板指纹、模式、试验号、状态和时间。第二条在新目录重跑一个板族的 9 个槽位；中断后附加 `--resume` 可继续同一目录。

修复 Workbench 负坐标参数转发后，MOSFET 的独立 R2 复验一次到达真实规划器。模型收到 `unsupported-board-outline` 并返回空副本 ID。该次单列用于验证修复，首轮指标沿用原来的 54 个槽位。[修复后单次模型回执](negative-window-regression/mosfet-translator-R2-harness-1.json)

原生轮询改用 120 秒预算后，对 TinyFPGA BX 单独重跑了一次 R0。到期时作业仍回报 `running`，进度为 9。向同一作业发送取消后，宿主回报 `canceled`、`saved: false`，共耗时 120.312 秒。首轮的六个轮询截止记录继续保持其当时的实际状态。[原生取消回执](native-poll-regression/tinyfpga-bx-R0-native-1.json)

要区分导入时已证实的差异、尚未核验的物理量和某次未产生的修复，可按板和槽读取独立离线清单。文档同时说明新系列如何从原始工程资料核对完整语义、掩码恢复、重开连通性、保护对象与完整 DRC。[导入保真与修复复核](FIDELITY.md)
