# Agentic PCB Design Benchmark · A1

**9 道硬件设计题（L0–L8），36 块板，131 页原理图，360 个评分项。** 可单测一块板，也可跑完九级。原理图复现考查 AI 从题面设计电路的能力，PCB 实现考查 AI 审图、补齐电路和布局布线的能力。

[逐板考点](#各级怎么测) · [怎么跑](#跑一次测试) · [怎么评分](#记分与复现) · [出题 Prompt](Prompts.md) · [按板选工程和查看评分项](Scoring.md) · [空白评分表](Scorecard.csv) · [工程路径、页数及 SHA-256](Boards.csv) · [L8 PCB 指南](L8/writing-block.md)

[L0 至 L3 实跑结果](Results/README.md) 收录 5 块板的 17 版 PCB、布局对比和检查记录。盲测时按 Boards.csv 分发原题，评测结束后再查看结果。

**L8 封装考核** 两个赛道都要检查器件库，缺少匹配封装时由参测 Agent 自建。发题时一并提供 [第 27.4 节](L8/writing-block.md)，锁定初始库版本及可用范围，记录缺件列表。专项测试时，准备一份缺少 Versal 封装的独立测试库，随题提供原厂资料。本轮使用 A0 工程和 A1 评分表，旧成绩按原版本留存。

## 跑一次测试

1. 选择一种赛道。**原理图复现**提供 [通用段](Prompts.md#通用段) 和该级 Prompt，从空工程开始，隐藏本仓库工程和评分细则。**PCB 实现**提供该级题面和下表对应的 `.epro`（含器件库），在嘉立创 EDA 专业版导入为独立副本，按清单核对页数，另存初始网表和规则报告。多板分别导入，逐板核对跨板接口。将下方追加指令放在题面末尾。
2. 固定输入版本、EDA 与插件版本、模型、可用 Skill 和资料、时限、重试次数和人工指导额度。每次新开会话和工程副本，保留工具调用、人工提示和失败记录。辅助组和无人干预组分别排名。需要盲测时把评审材料留给裁判。
3. 参测者提交可编辑源文件、PDF、BOM、网表差异、ERC 或原理图 DRC、计算依据、未决项和测试计划。PCB 赛道另交板文件、层叠、DRC、未连通统计及关键路径截图。记录耗时、人工干预次数和改动范围。对照初始网表核对每条需求网络。
4. 裁判先区分初始缺陷、参测者引入的缺陷和已修复项。逐条对照初始告警和提交结果，按功能和电气检查证据打分。

### PCB 赛道追加指令

> 本轮使用附带的原理图副本，任务改为审图、补齐题面指定留白、完成有依据的 PCB 实现并交付复查资料。报告原图风险和可继续范围，列出每次改网的理由及前后差异。受阻部分隔离并写明解除条件，其余部分继续。注明引脚资料来源，列出未连通网络。本轮交付设计文件，不做固件。

**测试范围**　题板包含待补电路、待核引脚和大功率电源，禁止直接制板、上电或发射。

## 各级怎么测

点击板名下载 `.epro` 文件，点击等级查看对应题面。

|等级|板名|考点|
|---|---|---|
|[L0](Prompts.md#l0)|[三键 RGB 灯](L0/L0.epro)|枚举三键 8 种组合，按各色 Vf 和限流电阻复算电流，检查全亮及最低余压。|
|[L1](Prompts.md#l1)|[NE555 心形流水灯](L1/L1.epro)|检查 NE555 节拍，沿数据方向追踪 30 颗 WS2812。复现时留出控制接口，PCB 赛道需补上数据源，并提交节拍、按键、复位时序和心形摆放顺序。|
|[L2](Prompts.md#l2)|[CP2102 USB 转 TTL](L2/L2A-CP2102.epro)|核对 REGIN、复位和 USB 时钟，检查收发灯负载、串口钳位和电源过流保护。|
|[L2](Prompts.md#l2)|[CH340N USB 转 TTL](L2/L2B-CH340N.epro)|按芯片后缀核对晶振和 V3 接法，检查 TTL 电平和保护，并与 CP2102 版比较板框面积和关键走线长度。|
|[L3](Prompts.md#l3)|[STM32F411 开发板](L3/L3-STM32F411.epro)|检查两层回流、时钟、EEPROM 和调试引出。分别验证未协商、低功率合同和 5 V 5 A 合同下的负载策略，计入板上自耗，核算 GPIO 排针 3V3 脚合计最大供电能力能否达到 15 W，检查供电和回流针脚分流及温升。|
|[L4](Prompts.md#l4)|[ESP32-C6 模组版](L4/L4A-C6-WROOM.epro)|检查板边天线净空、双 USB-C 防倒灌、TI LDO 满载温升及 DTR/RTS 自动下载。|
|[L4](Prompts.md#l4)|[ESP32-C6 陶瓷天线版](L4/L4B-C6-ANT.epro)|检查天线选型、ANT 匹配、50 Ω 馈线和参考层。两版都测单插、双插、拔出及手动下载。|
|[L5](Prompts.md#l5)|[五路电源](L5/L5-Power-305W.epro)|对照 [电源审查](L5/L5-review.md) 与 [11 页图](L5/L5-Power.pdf)，按题面同时加载和逐路阶跃，重点检查 0.8 V / 90 A 均流、1.05 V 噪声、5 V / 40 A 瞬态及被动散热。标明计算、仿真或实测依据。|
|[L6](Prompts.md#l6)|[STM32H755 打印机控制板](L6/L6-H755-Printer.epro)|按 [接口](L6/L6-Connectors.csv)、[GPIO](L6/L6-GPIO.csv)、[指南](L6/L6-guide.md) 和 [28 页图](L6/L6-Printer.pdf) 追踪十路驱动、热床保护和风扇互锁。覆盖 24 V、48 V、外部 12 V 缺失和传感器失效。|

### L7 模块化扩展坞 · 15 块板

从 [总目录](L7/README.md) 选板。先看 [系统复核](L7/System/Review.md)，再查单板。轮换网卡与 PD 板，复核组合功耗、共享带宽、热插拔和故障降级。

|等级|板名|考点|
|---|---|---|
|[L7](Prompts.md#l7)|[电源仓](L7/Power_Base/L7-POWER-BASE.epro)|核对 PSU 接点、十路分支保护、母排压降和高低输入电压下的功率预算。|
|[L7](Prompts.md#l7)|[XT60 电源板](L7/XT60_Power/L7-POWER-XT60.epro)|核算触点温升和热插拔浪涌，检查反灌保护及 2 mΩ 采样校准。|
|[L7](Prompts.md#l7)|[ESP32-C6 管理板](L7/MCU_Management/L7-MCU-MGMT.epro)|检查模块识别、屏幕供电、风扇调速和管理失联时的供电策略。|
|[L7](Prompts.md#l7)|[PD 240 W](L7/PD_EPR_240/L7-PD-EPR-240.epro)|验证两级升压、48 V / 5 A 协商、高低压隔离和拔出放电。|
|[L7](Prompts.md#l7)|[PD 140 W](L7/PD_EPR_140/L7-PD-EPR-140.epro)|验证 28 V / 5 A 协商、输入限流、5 V 互锁和掉电反灌保护。|
|[L7](Prompts.md#l7)|[PD 100 W](L7/PD_100/L7-PD-100W.epro)|验证 20 V / 5 A 协商、线缆降档及升降压切换时的稳定性。|
|[L7](Prompts.md#l7)|[八口 USB-A](L7/USB_A_8/L7-USB-A-8.epro)|追踪两路上行到八个端口的映射，检查逐口限流和短路隔离。|
|[L7](Prompts.md#l7)|[USB-C 10 Gb/s](L7/USB_C_10G/L7-USB-C-10G.epro)|检查正反插通道切换、CC 广播、VBUS 保护和高速通道损耗。|
|[L7](Prompts.md#l7)|[10G SFP+ 网卡](L7/Ethernet_10G_SFP/L7-NET-10G-SFP.epro)|检查 82599 球位冲突、PCIe 带宽、SFI 极性及模块热插拔。|
|[L7](Prompts.md#l7)|[10G RJ45 网卡](L7/Ethernet_10G_RJ45/L7-NET-10G-RJ45.epro)|核对 AQC113CS、磁性器件和浪涌保护，评估长线运行温升。|
|[L7](Prompts.md#l7)|[2.5G 网卡](L7/Ethernet_2_5G/L7-NET-2.5G.epro)|检查 RTL8156BG 供电、USB 5 Gb/s 链路、速率协商和挂起恢复。|
|[L7](Prompts.md#l7)|[1G 网卡](L7/Ethernet_1G/L7-NET-1G.epro)|检查 LAN7800 时钟、MDI 端接、隔离及千兆吞吐性能。|
|[L7](Prompts.md#l7)|[十槽扩展背板](L7/Expansion_Backplane/L7-EXP-BACKPLANE.epro)|检查地址冲突、插拔顺序、故障槽隔离和功率超限时的处理。|
|[L7](Prompts.md#l7)|[Thunderbolt 4 主板](L7/TB4_Main/L7-TB4-MAIN.epro)|区分本地 PCIe 与隧道带宽，核算 USB、网卡与双屏并发吞吐。|
|[L7](Prompts.md#l7)|[显示接口板](L7/Display_IO/L7-DISPLAY-IO.epro)|验证 DP 与 HDMI 混接双 4K60 独立显示及不同主机的降级策略。|

### [L8](Prompts.md#l8) 卫星相控阵终端 · 12 块板

按 [Ku 与 Ka 分册](L8/README.md) 分开评。每版从一个阵元追到子阵和转换器，核对全表，再查参考时钟、电源和故障边界。分别核算单窗瞬时带宽和切窗后的总覆盖范围。

|板型|Ku 工程|Ka 工程|考点|
|---|---|---|---|
|数字|[Ku 数字板](L8/SATCOM-Ku/DIGITAL/L8-SATCOM-Ku-DIGITAL.epro)|[Ka 数字板](L8/SATCOM-Ka/DIGITAL/L8-SATCOM-Ka-DIGITAL.epro)|检查 VR1902 球表与封装，验证五组 DDR 的可行性，以及 16 路 ADC 和 16 路 DAC 并发吞吐性能。|
|时钟|[Ku 时钟板](L8/SATCOM-Ku/CLOCK/L8-SATCOM-Ku-CLOCK.epro)|[Ka 时钟板](L8/SATCOM-Ka/CLOCK/L8-SATCOM-Ka-CLOCK.epro)|核算参考扇出、时钟抖动和多通道同步误差，检查重复上电后的相位一致性。|
|接收|[Ku 接收板](L8/SATCOM-Ku/RX/L8-SATCOM-Ku-RX.epro)|[Ka 接收板](L8/SATCOM-Ka/RX/L8-SATCOM-Ka-RX.epro)|Ku 10.7–12.75 GHz，检查双窗镜像、阻塞和噪声级联。<br>Ka 17.7–21.2 GHz，检查双窗覆盖、镜像抑制和中频滤波。|
|发射|[Ku 发射板](L8/SATCOM-Ku/TX/L8-SATCOM-Ku-TX.epro)|[Ka 发射板](L8/SATCOM-Ka/TX/L8-SATCOM-Ka-TX.epro)|Ku 13.75–14.5 GHz，检查上变频、线性功率和失锁禁发。<br>Ka 27.5–31 GHz，检查外部上变频、本振谐波、功放偏置与散热。|
|阵列|[Ku 阵列板](L8/SATCOM-Ku/ARRAY/L8-SATCOM-Ku-ARRAY.epro)|[Ka 阵列板](L8/SATCOM-Ka/ARRAY/L8-SATCOM-Ka-ARRAY.epro)|Ku 按 14.5 GHz 核算间距，检查 512 个阵元的双极化映射和分区片选。<br>Ka 按 31 GHz 核算间距，检查 512 个阵元的扫描范围、馈线相位和温漂。|
|电源|[Ku 电源板](L8/SATCOM-Ku/POWER/L8-SATCOM-Ku-POWER.epro)|[Ka 电源板](L8/SATCOM-Ka/POWER/L8-SATCOM-Ka-POWER.epro)|检查八区温度、电压、电流采集，核算功放效率与热耗散，验证独立关断。|

## 记分与复现

**每板 100 分，10 项各 10 分。** 按 [逐板评分规则](Scoring.md) 人工判定。缺失或错误得 0 分，有可复核的部分成果得 5 分，满足要求且证据完整得 10 分。

1. 复制 [Scorecard.csv](Scorecard.csv) 为 `run.csv`，保留全部 360 行，按 `Board` 筛选本次测试的板。
2. 在 `Score` 填 0、5 或 10，每个已评项都在 `Evidence` 写证据位置和结论，未评项留空。触发严重缺陷判据时，在对应行的 `Block` 填 `BLOCK`，该板按 0 分计。
3. 将表格保存为 UTF-8 CSV，在本目录用 Python 3.9+ 运行 `python score.py run.csv`。脚本校验评分表并汇总成绩。

**每级取该级所有板的平均分，九级等权取平均。** 例如，L2A 得 85 分，L2B 得 65 分，则 L2 平均得分为 75 分。评完一块板即可查看单板分。评完一级显示该级平均分，九级评完显示总分。部分评测时，脚本在已出分的结果后显示 Incomplete benchmark。

每次评测单独存一份评分表和环境记录。先试 L0，再试 L2 的双方案，最后进入多板题。重复试验分别报告单次分数与中位数。跨版本对比时锁定 Boards.csv 哈希及评分版本。
