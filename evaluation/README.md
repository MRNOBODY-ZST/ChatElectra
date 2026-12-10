# ChatElectra 工程评测

20 个几何微任务和六个上游板族的输入、预算、预期断言先于运行冻结在提交 `21802e1`。数据分成合成几何回归、源板导入准备、完整 LCEDA 原生验证三种证据，分别统计。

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

本轮已验证六个源文件、六份许可和六个遮盖输入。输入为 EAGLE/KiCad，后续需在 LCEDA 中由原生副本确认导入保真，以及局部修改前后的全板 DRC、连通、锁定对象。当前自动规划器的普通双焊盘入口也需扩展到补接已有铜端点。原生 R0、固定策略 R1、Harness R2 每板各三次，当前 **0/54 个原生运行**。这六份输入可复用于该阶段，目前没有原生路线优劣结论。

### 原生试验怎样计数

每次用相同的板哈希、区域、网名和原始层，预算 120 秒、最多两个候选和一次重规划。查询 `python evaluation/holdout.py --results runs.json` 汇总观察到的运行。原生试验每完成一次，保存工具轨迹、源副本身份、真实飞线、许可写集和完整 DRC 对照，生成一份可回查的报告。结果数组的每项记录 `board`、`mode`、`trial`（1–3）、`maskedSha256`、`wallSeconds`、`status`（passed、failed、timeout 或 unsupported）。成功项还需 `candidates`、`replans`、`evidenceFile`（相对 runs.json）、`evidenceSha256`。证据文件须绑定相同的 board/mode/trial/maskedSha256，提供不同的 `sourceBoardId` 和 `copyBoardId`，并记录 `nativeFidelity`、`reopenedConnected`、`noNewDrc`、`protectedRecords` 四个已完成的原生检查结果。

汇总器核对报告哈希、归属及预算，以计划、已观察、通过、三次全过和未跑分别记数。给定上游工程在某个引擎无法表达的任务使用 `unsupported` 并保留明细。对外评价原生通过率时，需另行审阅报告中的原生输出和验证过程，汇总器只核对记录的关联与完整性。按新合格模型或新算法重复试验应使用独立运行目录；已公布的六个家族不参与后续调参。
