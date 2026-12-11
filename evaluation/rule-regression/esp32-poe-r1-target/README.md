# ESP32-PoE Rev D 的 /ESP_EN 底层断口

冻结对照中，ESP32-PoE 的三次 R1 预览分别用时 21.703、20.866 和 21.944 秒，都在目标网的 `ambiguous-width-or-spacing` 停止。另一次只读复现在同一掩码上取得字段 `ruleIssue.field=track.rows`，底层 2 匹配到 0 行。此时规划器已读取该网规则和两根端点铜，尚未进入异网扫描。127 网的规模与 TinyFPGA-BX 早期触发的 64 网限制属于不同问题。[冻结对照](../../holdout-v2/esp32-poe-r1/runs.json) · [独立只读回执](esp32-poe-R1-deterministic-1.json)

宿主 4.1.128、正式插件 0.6.0，活动铜层为顶层 1 与底层 2。`/ESP_EN` 直接使用默认 Track、Via Size、Safe Spacing。宿主的 `Physics.Track.Default` 使用 mm，`form.status=1`，仅以键 1 返回 **6 / 6 / 100 mil** 的最小、标称和最大宽度。唯一有效间距矩阵对 Track、SMD Pad、TH Pad、Via 及板边分别返回 **6 mil**。目标断口两侧的底层直线 `ie1506` 与 `ie1509` 均宽 6 mil，两端相距约 **259 mil**。单凭现有铜宽还无法确认底层上限和区域禁布线的适用性。[完整规则归属、锚线坐标及层表](esp32-poe-R1-deterministic-1.json)

该板的网对间距和爬电距离例外均为空。宿主枚举到 8 个原生区域，其中 6 个类型为 `[7]`（禁止覆铜），另 2 个为 `[5,7]`（禁止布线、禁止覆铜）。后两个分别是顶层 `ie3779` 和底层 `ie3780`。区域数量和各层类型共同否定了“无区域的四层板”这一已校准条件。只读回执中的全板 42 项 DRC 与目标网的一根飞线是预览前的状态，本次没有候选线或布线副本。[原生区域枚举](esp32-poe-R1-deterministic-1.json) · [官方区域类型](https://prodocs.lceda.cn/cn/api/reference/pro-api.epcb_primitiveregionruletype.html)

全板有 128 个器件、127 网、458 个已命名焊盘、234 个过孔。遮盖前后均能对齐目标焊盘和目标铜记录数，部分网名未能逐项对应。冻结评测的 `nativeFidelity` 为 false。源板来自 OLIMEX，遮盖前 SHA-256 为 `d20560f0fe9dc740e36e2766c746b77a24b763d13da69d43fd8aeac7f7f0bea6`，遮盖后为 `33d8c58022fecca0180ffb551b7f51e9eea32cda7037368cd67d037ee08aef21`。上游设计遵循 Apache-2.0，派生观测使用删去一条底层直线后的 PCB。[工程导入核对](../../holdout-native-import.json) · [上游固定版本](https://github.com/OLIMEX/ESP32-POE/tree/deb38a377d50eadb04ddc7118a17a5ae58b1ee53/HARDWARE/ESP32-PoE-hardware-revision-D) · [上游许可](https://github.com/OLIMEX/ESP32-POE/blob/deb38a377d50eadb04ddc7118a17a5ae58b1ee53/LICENSE)

## 在隔离工程复现

仓库根目录可执行以下命令。诊断在新临时工程导入相同掩码，保存、重开后调用正式预览，并归档实际查询。输出目录需为新目录。

```powershell
python evaluation/holdout.py --fetch
python evaluation/run_native.py --board esp32-poe --mode R1-deterministic --trials 1 --inspect-region-only --out "$env:TEMP/esp32-poe-r1-observation"
```

## 大板规则读取的独立对照

对有 32 至 256 网的工程，工作台先分页核全板网名。若每网均有唯一的直接规则赋值、至多 8 种异网赋值组合、局部区域图元及区域规则均为空、网对例外为空，则按除网名外的全部已知赋值字段分组。每组调用正式 `inspectNetRules` 解析同一份间距矩阵，前后复核宿主配置、完整赋值及工程焦点。逐个网名归回所属矩阵，保留全部更严的异网。遇网类、未识别形态或任何区域规则会沿用逐网解析。[实现](../../../extension/scripts/foreign-rule-scan.mjs)

在另一块板的实采矩阵上构造 127 网，126 个异网中有两个不相邻的网分配到 20 mil 规则，包括最后一个网。两种分配共触发 2 次 `inspectNetRules`，连同前后快照，读取全板配置与分配各 4 次。逐网路径读取 126 个异网，最高净距及全部严格异网与分组结果逐一相同。此测试衡量调用次数，ESP32-PoE 原板有局部区域，本次现场预览停在目标层，真实宿主加速比例尚未测得。[大板测试](../../../extension/src/foreign-rule-scan.test.mjs)
