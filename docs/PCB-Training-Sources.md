# PCB 自主练习选题库

**按现有题目找项目**　先看 [A1 的 36 块板与 OSHWHub 项目对照](PCB-Training-OSHWHub.md)。OH-10 至 OH-47 按板号列出考点、公开证据和未覆盖要求。下方 OH-00 至 OH-07 用于入门或补练，原厂资料用于核对关键电路和迁移到另一板族。

首次核对于 2026-12-23。供[自主练习计划](PCB-Training-Plan.md)的选题和复核环节使用。按[现有基准](../evaluation/AgenticPCBDesignBenchmark/README.md)粗分 L0–L8。S 从需求画原理图，P 给定已核网表画 PCB，E 自建配对工程，R 只读审查。等级按本次任务范围确定，单个功能块通常低于整板。

**盲做时把本文件留给选题人和复核人。** 执行者只读净化后的题面、获准的器件资料和该赛道允许的输入。看过参考走线或本文提示的会话可做辅导练习。正式留出题另选尚未曝光的项目家族。这里列出的题目都是练习候选，不能据此报告已完成的样本数。

| 想先练什么 | 选题 | 开始条件 |
|---|---|---|
| 接续 L0、L1 后的 USB 练习 | [OH-12 与 OH-13](PCB-Training-OSHWHub.md#基础与接口) | 两版使用同一接口与防护要求，分别交首稿。保留使用不同芯片所需的外围差异 |
| 小电路从零画 | OH-00 的单组 RGB 支路 | 先给供电、目标电流、控制电平和器件资料，留出原图给复核者 |
| 从网表自行布局布线 | OH-01 | 区分仿真页和实物页，验证实物页的封装、未接脚和网表 |
| 不依赖登录的完整配对工程 | RP-03 | 已核查公开原始包。先确认本机 KiCad 版本或转换工具能可靠读取 |
| 核对 L3 电源或高级多层板 | TI-03、TI-05、IN-06、AM-08 | 优先按功能块单独出题。缺原始布局时只审文档支持的内容 |

## 立创开源硬件平台

从[EDA 课程案例团队](https://oshwhub.com/course-examples)、[立创开发板](https://oshwhub.com/li-chuang-kai-fa-ban)和[开源广场](https://oshwhub.com/explore)开始。优先选择原作者提供原理图、同版布局、实物和调试证据的项目。团队身份、作者自测和官方电气规范分栏记录。获奖、热度和复刻次数只帮助发现项目。

表中依据公开项目页、附件目录或公开检索快照。部分网页访问受限，**本次未登录、未克隆或验证平台工程可导出**。下列项目的公开页标注 GPL 3.0，仍要逐版核对[平台许可协议](https://oshwhub.com/page/license-agreement-2026-04-14)、项目声明、原始文件和附件授权。如遇用途限制或冲突，保留链接和独立归纳的考点，改用可核授权的样本。

| source_id | 等级与赛道 | 作者与项目 | 公开证据、缺项与练习 |
|---|---|---|---|
| OH-00 | L0/S，L4/R | EDA 课程案例团队 · [乐鑫语音藤球灯](https://oshwhub.com/course-examples/le-xin-yu-yin-teng-qiu-deng-xiang-mu) | 附件列有原理图 PDF、物料表、效果演示，页面有实物和课程。先练分色限流及开关，再查整板 USB、I²S、射频及供电。区分电池版本。未核可编辑 PCB。 |
| OH-01 | L1/S、P | OSHWHub 与嘉立创 EDA 讲师参与的[可调数字流水灯](https://oshwhub.com/LCEDA_Electronic-production/02_adjustable_digital_water_lamp) | 页面列出 Sim、Sch、PCB 入口及 BOM。先核 BOM 是否缺无源件。由 NE555 振荡范围推到 CD4017 各输出状态，再查 LED 物理顺序、限流和转角。 |
| OH-02 | L1/R，L2/E | EDA 课程案例团队 · [综合焊接练习板](https://oshwhub.com/course-examples/jia-li-chuang-eda-zong-he-han-jie-lian-xi-ban) | 有电路讲解、交互 BOM 入口和实物。分清功能器件与纯练焊焊盘，比较插件、贴片、开关优先级和手焊空间。与 OH-01 电路有重叠，先归为同一练习组。 |
| OH-05 | L2/S、R | 社区作者 zanfi1010 · [ESP32 自动下载器](https://oshwhub.com/zanfi1010/4823019441f54072834540bb942656b5) | 作者区分图上 CH340G 与实测 CH340C，并记录器件迭代。练后缀、握手线、启动时序和压降。公开预览及 BOM 缺失，不能把两版拼成一张标准答案。 |
| OH-06 | L3/S、R | 立创开发板 · [梁山派 GD32F450](https://oshwhub.com/li-chuang-kai-fa-ban/liang-shan)和[环境检测扩展板](https://oshwhub.com/li-chuang-kai-fa-ban/huan-jing-jian-ce-kuo-zhan-ban) | 公开页有主控说明、教程或扩展板功能介绍。先拿同版接口表与两张实际原理图，再做板对板引脚、方向、供电和机械配合检查。两板同组。 |
| OH-04 | L3–4/S、R | EDA 课程案例团队 · [GD 与 STM32 数字示波器](https://oshwhub.com/course-examples/yi-qi-yi-biao-jian-yi-shu-zi-shi-bo-qi-she-ji-cha-jian-ban) | 有原理图、布局和布线课程入口，设计图预览与 BOM 缺失。固定一种核心板，独立设计信号调理，复核输入范围、ADC 驱动、模拟回流与屏幕干扰。 |
| OH-03 | L4/R | 立创开发板 · [实战派 ESP32-C3](https://oshwhub.com/li-chuang-kai-fa-ban/xd-esp32c3-aiot-v1_3_2) | 公开页列工程入口，缺设计预览及 BOM。优先核模组型号、天线净空、下载接口和装配限制。拿到同版设计前仅作产品结构选题。 |
| OH-07 | L5–6/R | 社区作者 mondraker · [FOC 无刷云台驱动器](https://oshwhub.com/mondraker/coin-size-foc-brushless-gimbal-d) | 项目列出装配说明、STEP、芯片手册和运行视频。原理图及 PCB 完整性待核。练磁编码器对位、开关电流路径与采样噪声，另用芯片手册复核。 |

## 厂商评估板和公开硬件

除 RP-03 外，本次核对到资料目录或文档内容，未逐个解包。标注有原理图或 PCB 布局图，意味着可按该文件核查，仍须确认是否具备原生设计数据。各厂商文档按对应使用条款处理，不自行推定可再分发。P 须已有可信网表，E 可用自拟需求独立实现。缺可测参考几何时，不评分线长相差百分比等几何指标。

本次交叉检查中，Silicon Labs、ST 和 Raspberry Pi 目录的部分网页可在公开检索中看到，直接请求受限。Intel 下载页和 Altera 文档可打开，旧套件 ZIP 直接请求受限。AMD 两个产品页直接请求超时，配套指南可读。遇到这些情况先按 R 赛道处理，有完整配对输入再升到 P。RP-03 的原始 ZIP 已单独核过。

| source_id | 等级与赛道 | 原厂入口 | 已见资料与任务边界 |
|---|---|---|---|
| SL-02 | L2/S、R | Silicon Labs [CP2102-EK](https://www.silabs.com/documents/public/user-guides/CP2102-EK.pdf#page=6) 和 [CP2102N-EK UG205 §6](https://www.silabs.com/documents/public/user-guides/UG205-CP2102N-EK-UserGuide.pdf#page=13) | 前者有板级原理图，后者指向 Simplicity Studio 的套件文档。练 USB、UART 和外接电平转换。两款按各自后缀、引脚和供电独立核验。 |
| RP-03 | L3/S、P、E | Raspberry Pi [RP2040 官方设计文件目录](https://www.raspberrypi.com/documentation/microcontrollers/microcontroller-chips.html) 和 [Hardware design with RP2040](https://datasheets.raspberrypi.com/rp2040/hardware_design_with_rp2040.pdf) | 见下方实核记录。适合 USB、晶振、QSPI、裸焊盘和双面回流。先按原叠层对比，再另开制造条件变更题。 |
| ST-03 | L3/S、R | ST [NUCLEO-F411RE](https://www.st.com/en/evaluation-tools/nucleo-f411re.html) | Schematic Pack 列 MB1136 C03 与 C04。选一版核 ST-LINK 接口、跳线、供电选择、复位和时钟。不能将 RE 封装引脚直接用于仓库 F411CEU6。 |
| TI-03 | L3/S、R | TI [TPS566231EVM](https://www.ti.com/tool/TPS566231EVM) 和 [用户指南 SLUUC76B 图 5-1 至 5-5](https://www.ti.com/lit/ug/sluuc76b/sluuc76b.pdf#page=9) | 取降压级练输入环、SW 铜区、反馈和回流。示例四层，改双层后单独复核实际回流与热路径。 |
| ES-04 | L4/S、R | 乐鑫 [ESP32-C6-DevKitC-1 版本表](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32c6/esp32-c6-devkitc-1/user_guide.html)、[原理图 v1.2](https://dl.espressif.com/dl/schematics/esp32-c6-devkitc-1-schematics_v1.2.pdf)、[布局图 v1.2](https://dl.espressif.com/dl/schematics/esp32-c6-devkitc-1-pcb-layout_v1.2.pdf) | 由生产批次锁定原理图修订，再核对 PCB 标识。练双 USB 入口、下载、供电与板边天线。布局 PDF 仅作视觉和拓扑复核。 |
| AD-04 | L4/S、R | ADI [EVAL-AD7606SDZ](https://www.analog.com/en/resources/evaluation-hardware-and-software/evaluation-boards-kits/EVAL-AD7606.html) | 列 UG-851、Layout、BOM 和 Schematic。按实装通道数核模拟输入、参考、数字接口、采样时序和回流。记录实测所需控制板。 |
| TI-05 | L5/R | TI [PMP21867](https://www.ti.com/tool/PMP21867) | 有测试报告、装配、物料、Gerber、分层图和原理图。用四相电源练均流、回路面积、热分布和测量点。区分图纸估算和原厂实测。 |
| TI-06 | L6/R | TI [TIDA-00281 三相电机驱动](https://www.ti.com/tool/TIDA-00281) | 设计指南、装配图和电路资料可查。审相电流检测、驱动回路和故障路径。与 TI-05 均按纸面审查安排，不凭原厂试验结论给新板额定值。 |
| IN-06 | L6–7/R、P | Intel / Altera [Cyclone 10 LP 下载页](https://www.intel.com/content/www/us/en/developer/articles/tool/intel-cyclone-10-lp-fpga-evaluation-kit-downloads.html)、[原理图 649779](https://docs.altera.com/v/u/docs/649779/cyclone-10-lp-fpga-evaluation-kit-schematic)、[套件目录说明](https://docs.altera.com/r/docs/683580/current/cyclone-10-lp-fpga-evaluation-kit-user-guide/installing-the-evaluation-kit) | 先查 `board_design_files`，文档列原理图、布局、装配和 BOM。核对器件、I/O Bank 电压、配置、时钟和 BGA 逃线，例程目录单独保留。 |
| BB-07 | L7/R、P | BeagleBoard.org [BeagleBone Black](https://github.com/beagleboard/beaglebone-black) | 仓库有 BBB-SCH.pdf、BBB_BOM.xls、ALLEGRO、MFG。固定 commit 与板号，查 PMIC、DDR、以太网。逐文件核许可和徽标限制，转换后先验器件与层映射。 |
| TI-07 | L7/S、R | TI [TIDA-01243 USB-C Mini Dock](https://www.ti.com/tool/TIDA-01243) | 有原理图、BOM、装配、Gerber 与层图。按供电角色和正反插建立信号路径表，复核 PD、USB、DP 和 HDMI。CAD/CAE symbol 文件不算 PCB 源工程。 |
| AM-07 | L7–8/R | AMD [ZCU104](https://www.amd.com/en/products/adaptive-socs-and-fpgas/evaluation-boards/zcu104.html) 与 [UG1267 表 2-1](https://docs.amd.com/api/khub/documents/g76en4BfB6qIp2gHDRkQxg/content#page=13) | 按图号 0381794 建位号与原理图页码映射。选一个时钟域或 DDR 接口，补齐同版原理图、布局和 XDC 后再评等长与时序。 |
| AM-08 | L8/R | AMD [Versal VCK190](https://www.amd.com/en/products/adaptive-socs-and-fpgas/evaluation-boards/vck190.html) 与 [UG1366 板级电源表](https://docs.amd.com/r/en-US/ug1366-vck190-eval-bd/Board-Power-System) | 按指南查 XTP610 中 038-05005-01，逐轨追到调压器、电压、电流、I²C 地址和跨页负载。再分别做 DDR4、LPDDR4 和高速通道。缺同版层叠或布线时不推断阻抗达标。 |

### 已核查的完整样本 RP-03

[RP-008296-DS](https://pip.raspberrypi.com/documents/RP-008296-DS) 本次返回 `RP-008296-DS-2-Minimal-KiCAD.zip`，813914 字节。内存检查 ZIP 全部成员 CRC 通过。目录 `RPI-RP2040-MINIMAL_R3-S1_public/` 包含 `.kicad_pro`、`.kicad_sch`、`.kicad_pcb`、PDF、BOM 表及 LICENSE.txt。设计标注 MIT，使用时保留许可及版权说明。原理图和 PCB 文件头均为 KiCad 10.0。未实测导入嘉立创 EDA 后的等价性。

```text
SHA-256  8fdae5c1d3d8e58f43a45cd604ce9836b1ad4649f11eca4a9bea97eec6c2093a
```

新会话先重算包摘要。摘要变动时保留原记录，另建版本，检查许可、板号与文件差异。转换后逐项比较器件数、引脚网表、未连接标记、拆分焊盘、槽孔、层叠和实际铜区。转换器丢失对象时将其列为工具问题，切换原生查看器或 PDF 复核，暂停受影响的自动几何评分。

## 如何继续寻找新题

1. 先看失败记录。按“薄弱技能 + 需要的证据”搜索，例如 `site:oshwhub.com/course-examples 示波器 原理图 PCB 实物`、`site:oshwhub.com/li-chuang-kai-fa-ban 扩展板`、`site:ti.com/tool USB-C "Gerber" "Schematic"`、`site:docs.altera.com "board_design_files"`。从厂商产品页进入配套设计，核型号、器件后缀和硬件修订号。
2. 每个缺口保留主选与备选。检查原作者、版本日志、实物或测试条件、勘误和许可。网页只列标题或访问受限时，用公开替代题。不绕过登录或访问限制，不把临时授权链接、账号和令牌放入交接记录。
3. 按上游项目、核心网表与板形识别复刻、同款异名、改色和局部改版，归同一 `family_id`。同一家族的子题、整板和变种只能进入同一数据划分。已出现在对话中的案例不得当作未见题。
4. 在该题的本地选题记录保存 `source_id`、`family_id`、题目范围、赛道、作者、稳定入口、核查日期、板号、修订、许可、已核文件及摘要、未核项、建议替代题。将资料状态区分为“看到目录”“核过文件”“完成导入对照”。只把可公开的索引与独立总结提交到仓库。盲做会话不要读取这份选题记录。
5. 进入下一轮前，核对下载包是否更新、勘误是否影响旧评分，记录改判理由。参考板和新板先对齐层数、铜厚、封装、接口、板框与制造规则。差异来自不同约束时，评估具体代价，避免把外观相似度当成工程质量。
