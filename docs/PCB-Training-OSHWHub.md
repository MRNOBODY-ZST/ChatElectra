# 跟着 Benchmark 选 OSHWHub 项目

[题面](../evaluation/AgenticPCBDesignBenchmark/Prompts.md) · [板号](../evaluation/AgenticPCBDesignBenchmark/Boards.csv) · [评分项](../evaluation/AgenticPCBDesignBenchmark/Scorecard.csv) · [训练计划](PCB-Training-Plan.md) · [官方参考与补充项目](PCB-Training-Sources.md)

**建议下一批从 L2 双板开始。** 截至第 6 轮，公开摘要覆盖了 RGB 支路、流水灯审查、双通道 RC、电平转换、传感器调理和定时器。尚缺一对在相同边界下完成的 USB 转串口板。已完成的各轮保留原编号，开题前先核对最新进度和新批次授权。

| 建议顺序 | 打开项目 | 这次要交什么 |
|---|---|---|
| 1 · OH-12 | [acha 的 CP2102 验证板](https://oshwhub.com/acha/CP2102-1.0) | 画独立原理图和 PCB。追踪 REGIN、复位、三盏灯及保护器件，保存网表和首稿。 |
| 2 · OH-13 | [何电工的 CH340N 串口板](https://oshwhub.com/heyh/ckou-zhuan-ttl) | 保持相同的 USB-C 母座、串口定义、防护要求、板框上限和制造条件，按 CH340N 手册复核 V3 与时钟。 |
| 3 · OH-14 | [STM32F411CEU6 开发板](https://oshwhub.com/windskys/stm32f411ceu6-kai-fa-ban) | 先复核插向和 USB 功能。比较至少两套布局中的晶体、SWD、BOOT 与排针位置，交付逐脚连接、回流和绕行证据。 |

双板分别冻结首稿后，用同一组端点定义比较板框面积、D+ 和 D− 各自长度、对内长度差、TX/RX 路径、非必要过孔和回流。保留原始数值和未能测量项。不得通过省掉指示灯或保护件来缩小板框。L3 沿用原题的排针供电目标，不额外添加大电流输出座。

## 怎么读表

[基础与接口](#基础与接口) · [开发板与功率](#开发板与功率) · [扩展坞供电与总线](#扩展坞供电与总线) · [网卡与显示](#网卡与显示) · [Ku 分册](#ku-分册) · [Ka 分册](#ka-分册) · [备选项目](#备选项目)

- 36 块板各有一行主选，另列 4 个备选。Ku 和 Ka 共用 OH-38、OH-39，按直链去重共 **38 个项目**。同族、同源改版与复用子电路继续合并统计。旧库 OH-00 至 OH-07 保留原义。
- 主选分为 **6 项同芯片、7 项同功能、22 项局部和 1 项反例**。同芯片指核心芯片或模组系列相符，完整后缀另核，同功能允许架构和规模不同。局部只练指定电路，反例只做故障复盘。第一列是 A1 原板号和相关评分项编号，便于回到题面。外部练习按实际工作量定级，不能记入 A1 成绩。
- **E** 从独立需求画配对工程，原项目留到首稿后复核。**R** 先做只读审查。取得可用的同版图纸、逐脚核过的网表与许可后，才安排 **P**。公开看过的项目只作练习，正式盲测另选未接触的板族。
- 2026-12-23 核过这 38 个公开项目页。链接文字为便于检索的简称，下列账号取自 URL，日期为页面更新时间。BOM 和附件标为“索引”时，直接页面可能为空。测试结果均为作者陈述，本次未独立实测，未登录平台、克隆工程或验证 EDA 导出。
- 协议为页面标签，† 表示还见到未经授权禁止转载的提示。使用前按[平台协议](https://oshwhub.com/page/license-agreement-2026-04-14)、作者附加说明和实际文件逐项核实。OH-35 作者另有限制商用与署名的说明。仅收录链接与考点，未收录第三方工程、图片或附件。

## 基础与接口

L0 和 L1 可以补练完整三键与心形数据链。旧库 OH-01 的 NE555 节拍可以单独复审，CD4017 的输出不能直接充当 WS2812 数据。

| A1 板号与考点 | OSHWHub 项目与页面标注 | 已见依据 | 练习 | 与原题的差异或待核项 |
|---|---|---|---|---|
| `L0`<br>B2 · D2 | [三色独立限流](https://oshwhub.com/jinleili/rgb-led-module)<br>OH-10 · jinleili<br>2025-05-19 · GPL 3.0 | 共地 RGB LED 和三个限流电阻，列有实物演示与测试程序。 | **同功能 · E**<br>补三键，按 3.3 V 和各色 Vf 检查 8 种组合的支路电流与余压。 | 原项目用外部电平点亮，未见三键、设计预览及 BOM。 |
| `L1`<br>C1 · D1 | [ESP32 心形灯](https://oshwhub.com/gaojiahao81/ai-xin-esp32)<br>OH-11 · gaojiahao81<br>2025-10-13 · GPL 3.0 † | ESP32-C3 心形灯和四键，索引 BOM 列 24 颗 WS2812B-2020。 | **同功能 · E**<br>按心形核对 DIN→DOUT 次序、转折处去耦和供电压降。 | 原题用 30 颗灯，还须独立处理 NE555 节拍与数据源。 |
| `L2A-CP2102`<br>C2 · D1 | [CP2102 USB 转 TTL 验证板](https://oshwhub.com/acha/CP2102-1.0)<br>OH-12 · acha<br>2021-11-19 · MIT | CP2102、TX/RX 灯及 0.5 A 自恢复保险丝，作者记录打样和焊接。 | **同芯片 · E**<br>只取单板，核 REGIN、复位、收发灯负载及外接电源反灌。 | 电源输出有二极管。UART 两向串阻与钳位、电源灯和 CC 仍需逐项核对。 |
| `L2B-CH340N`<br>A2 · B1 | [CH340N Type-C 转 TTL](https://oshwhub.com/heyh/ckou-zhuan-ttl)<br>OH-13 · heyh<br>2023-03-24 · MIT | CH340N、CC1/CC2 各自下拉，C 口有 ESD 保护，背面有指示电路。 | **同芯片 · E**<br>核 V3、串口电平和 ESD 路径，统一保护条件后与 L2A 比面积和线长。 | 作者允许省装背面指示电路，原题须保留收发灯并另核 UART 防护。 |

## 开发板与功率

L4 两版须按各自的天线和层叠核算。L5 另查 [TI PMP21867](https://www.ti.com/tool/PMP21867) 的四相测量方法，原参考为 −48 V 转 +12 V，工况与原题不同。

| A1 板号与考点 | OSHWHub 项目与页面标注 | 已见依据 | 练习 | 与原题的差异或待核项 |
|---|---|---|---|---|
| `L3-STM32F411`<br>A2 · B2 | [STM32F411CEU6 开发板](https://oshwhub.com/windskys/stm32f411ceu6-kai-fa-ban)<br>OH-14 · windskys<br>2024-11-04 · CC BY-NC-SA 4.0 † | F411CEU6 配 CH340N，单面 0402。索引 BOM 可见 32.768 kHz 晶体。 | **同芯片 · E**<br>对照 0402 单面布局查晶体回路、排针扇出与调试口可达性。 | 按插向分配两路 USB 的做法需复审。独立核 EEPROM、PD 合同和排针合计 15 W。 |
| `L4A-C6-WROOM`<br>A1 · C1 | [ESP32-C6-WROOM 开发板](https://oshwhub.com/animal/esp32-c6-wroom-development-board)<br>OH-15 · animal<br>2024-06-14 · CC BY-NC-SA 3.0 | C6-WROOM，两个 Type-C 分别接原生 USB 和 CH343P 串口，附实物图。 | **同芯片 · E**<br>标出模组天线净空，分别追踪双插及拔出时的供电和下载信号。 | 仅见下载测试说明，模组完整后缀、反灌和 5 W LDO 热设计待核。 |
| `L4B-C6-ANT`<br>A2 · D2 | [ESP32-C6 mini 开发板](https://oshwhub.com/zhkong/project_igapatrm)<br>OH-16 · zhkong<br>2026-09-08 · CC BY-NC-SA 4.0 † | ESP32-C6 QFN40，四层板、50 Ω 馈线、π 型匹配预留和天线净空说明。 | **同芯片 · E**<br>对照 ANT 到天线的参考地与净空，按目标叠层和器件重算馈线。 | 原项目用 PCB 天线。陶瓷天线选型和双 USB 需另做，四层尺寸不能照搬到两层。 |
| `L5-Power-305W`<br>B1 · D2 | [12 V 输入降压模块 V2](https://oshwhub.com/lothlorien/12v-shu-ru-45a-shu-chu-dcdc-jiang-ya-mo-kuai)<br>OH-17 · lothlorien<br>2024-04-17 · CC BY-NC-SA 4.0 † | V2 标称持续 40 A、峰值 45 A，提供四层与六层版本说明。 | **局部 · R**<br>只取 5 V 支路，对照 XT60 至负载的压降、回路和散热条件。 | 作者要求超过 15 A 主动散热。原题被动散热、五路同载与 0.8 V / 90 A 均流未解。 |
| `L6-H755-Printer`<br>B1 · C2 | [STM32H7 十轴步进控制板](https://oshwhub.com/dongduzhilang/general-stepper-motor-control-board-based-on-stm32h7)<br>OH-18 · dongduzhilang<br>2024-10-08 · CC BY-NC-SA 3.0 | 立创电赛 H750 十轴板，三热头、热床和六路可控风扇。附件索引列原理图 PDF、引脚表和 BOM。 | **同功能 · R**<br>逐轴对照驱动接口，追踪风扇选压、温度反馈与热床失效保护。 | 须按 H755 和指定 TMC 组合重映射，48 V 输入、缺失 12 V 与互锁另核。 |

## 扩展坞供电与总线

把 PD 供电端、受电端和线缆分开。240 W 另查 [TI PMP41115](https://www.ti.com/tool/PMP41115) 的 TPS26750、BQ25756、TPD4S480 及布局图。其 10 至 12 串电池应用仍需独立核对本题 12 V 输入和预升压。

| A1 板号与考点 | OSHWHub 项目与页面标注 | 已见依据 | 练习 | 与原题的差异或待核项 |
|---|---|---|---|---|
| `L7-POWER-BASE`<br>A1 · C1 | [Dell 服务器电源转接板](https://oshwhub.com/bpystudio/dell-fu-wu-qi-dian-yuan-zhuan-jie-ban-6-ceng-beta)<br>OH-19 · bpystudio<br>2025-02-28 · GPL 3.0 | 六层 Dell 转接板，记录 12VSB 改版、Remote± 补偿与电源遥测。 | **局部 · R**<br>区分待机电源和主电源，逐点核对远端取样及回流路径。 | 未核 D1100E-S2 接点，十路熔断与母排温升需另证。 |
| `L7-POWER-XT60`<br>D1 | [XT60 功率计](https://oshwhub.com/zeruns/xt60-power-meter-esp32)<br>OH-20 · zeruns<br>2026-11-12 · CC BY-NC-SA 4.0 † | XT60 串接功率计，ADS131M02 配 1 mΩ 四端分流器，附零点和增益校准步骤。 | **局部 · R**<br>标出采样线与载流铜分界，换算原题 2 mΩ 对量程和损耗的影响。 | 只练采样，缺 LM5069-1 热插拔保护、反灌及触点温升证据。 |
| `L7-MCU-MGMT`<br>C1 · C2 | [ESP32 风扇与 I²C 控制板](https://oshwhub.com/my-two-separate/project_ttfbvond)<br>OH-21 · my-two-separate<br>2026-06-16 · MIT License † | ESP32-WROOM-32E、四路 PWM 风扇、TCA9548A 和 TPS22810，附物料表。 | **局部 · R**<br>追踪同地址传感器的总线隔离，检查复位时风扇开关与 PWM 默认态。 | 主控为 WROOM-32E，显示走 I²C，缺原题 USB 调试、SPI 背光及失联策略。 |
| `L7-PD-EPR-240`<br>A1 · A2 | [FP5207 单级升压](https://oshwhub.com/ewwfd/fp5207-sheng-ya)<br>OH-22 · ewwfd<br>2024-11-08 · CC BY-ND 4.0 | 单级升压，作者记录 20 V 输入、54.8 V / 4 A 输出约 219 W 和纹波。 | **局部 · R**<br>只读核算测试点功率，检查功率回路与散热空间，区分标称和实测。 | 无 EPR 协商及 48 V / 5 A 实证。还需独立核对两级升压、隔离和拔出放电。 |
| `L7-PD-EPR-140`<br>B1 · D2 | [IP6557 + IP6538 桌面快充](https://oshwhub.com/zeruns/140w-65w-sheng-jiang-ya-shuang-lu-kuai-chong-mo-kuai-2c-1a-kou-ip6557-ip6538)<br>OH-23 · zeruns<br>2024-07-05 · CC BY-NC-SA 4.0 † | IP6557-C 的 C1 口支持 28 V / 5 A，附负载、输入限流与热成像记录。 | **同功能 · R**<br>复核低压输入限流和热预算，分开计算 140 W 与 65 W 支路。 | 芯片与 BQ25756 不同，需另核 5 V 互锁及掉电反灌。 |
| `L7-PD-100W`<br>A2 · B2 | [双路数显 PD 电源](https://oshwhub.com/kevin_tan/digital-pd-power-supply)<br>OH-24 · kevin_tan<br>2023-12-21 · LGPL 3.0 | PL5501 升降压搭配 SW2303，单口 20 V / 5 A，说明线缆限制及实物测试。 | **同功能 · R**<br>列出 3 A、5 A 线缆下的供电档位，核对升降压切换条件。 | 无输入防反接，双路总功率描述不一致，限单口审图，另核 BQ25756。 |
| `L7-USB-A-8`<br>B1 · B2 | [USB7206C 六口集线器](https://oshwhub.com/zzzzzzzzz/usb7206c)<br>OH-25 · zzzzzzzzz<br>2024-05-27 · CC BY-NC 3.0 | USB7206C 单上行，五个 Gen2 口及一个 USB 2.0 口，作者说明逐口过流保护并附测速。 | **同功能 · R**<br>按端口追踪供电开关和故障隔离，核对作者标注的图板差异。 | 原题双上行、两颗 USB5744、八路 TPS2553，两个 5 V 域需单独核对。 |
| `L7-USB-C-10G`<br>A1 · D1 | [VL822 HUB DEMO](https://oshwhub.com/althaea/vl822_hub_demo)<br>OH-26 · althaea<br>2025-10-17 · GPL 3.0 | VL822-Q7、VL160/VL162 和 SY6288CAAC，含双向插接说明与四层叠层参数。 | **局部 · R**<br>画两种插向的 CC、TX/RX 映射，审查 B9 改脚及定位孔走 CC 的风险。 | 实测设备仅 5 Gb/s，未证 10 Gb/s，原题 HD3SS3220 与 TPS2552 需另核。 |

## 网卡与显示

优先看 OH-29 的同芯片链路，再读 OH-27 和 OH-28 的失败记录。分别记录器件标称速率、实际协商、误码测试和端到端吞吐。

| A1 板号与考点 | OSHWHub 项目与页面标注 | 已见依据 | 练习 | 与原题的差异或待核项 |
|---|---|---|---|---|
| `L7-NET-10G-SFP`<br>C1 · D1 | [浪潮 LC480T PCIe 底板](https://oshwhub.com/eda_mqgwkswsh/board_v3)<br>OH-27 · eda_mqgwkswsh<br>2026-05-06 · GPL 3.0 | FPGA GT 接 SFP+。作者报告 10 Gb/s IBERT 通过，转电口协商失败。 | **局部 · R**<br>追踪收发极性、参考时钟和模块控制脚，区分误码测试与以太网建链。 | 仅光口链路，未覆盖 82599 球位、PCIe 吞吐和热插拔。 |
| `L7-NET-10G-RJ45`<br>B2 | [分立磁件 RJ45 兼容模块](https://oshwhub.com/scorcher/new-project_2025-01-16_10-22-43)<br>OH-28 · scorcher<br>2025-02-24 · GPL 3.0 | 作者记录分立磁性器件、2.5G 试验及 HR911130 兼容模块失败。 | **反例 · R**<br>复盘四对 MDI 至变压器、共模电感与 RJ45 的布线及隔离。 | 仅供失败复盘。原题的 AQC113CS、10G 长线、浪涌及温升均待验证。 |
| `L7-NET-2.5G`<br>A1 · C1 | [RTL8156BG 2.5G 网桥](https://oshwhub.com/scorcher/usb_2500m_ethernet_rtl8156)<br>OH-29 · scorcher<br>2025-03-21 · GPL 3.0 | RTL8156BG-CG、分立磁性器件，作者给出 LED 改版和 iperf3 记录。 | **同芯片 · R**<br>核 USB 3.0 收发顺序、电源域、四对 MDI 和协商测试条件。 | 需复核特制直通线和板间接口差异，挂起恢复待验。 |
| `L7-NET-1G`<br>B1 · D1 | [AX88179A USB 千兆网卡](https://oshwhub.com/lrg_1997/usb-to-rj45-ax88179)<br>OH-30 · lrg_1997<br>2025-05-06 · GPL 3.0 | AX88179A、Type-C 方向检测、高速切换与 5 V 转 3.3 V。 | **同功能 · R**<br>对照 USB 转千兆网口链路，分别核时钟、MDI 端接及隔离。 | 主控不同，LAN7800 的时钟、脚位与吞吐需独立验证。 |
| `L7-EXP-BACKPLANE`<br>A1 · A2 | [SW3518S 桌面充电器](https://oshwhub.com/fei1554973967/zhuo-mian-chong-dian-qi)<br>OH-31 · fei1554973967<br>2024-07-10 · GPL 3.0 † | ESP32 经 TCA9548A 分接四颗同地址 SW3518S，作者描述四块 PCB。 | **局部 · R**<br>列通道与地址矩阵，检查同址器件误并联和单支路卡死的影响。 | 仅四路管理，未覆盖双开关十槽、热插拔与功率仲裁。 |
| `L7-TB4-MAIN`<br>A2 · D1 | [JHL7440 显卡坞](https://oshwhub.com/leo_lin/jhl7440-based-lightning-3-graphics-dock)<br>OH-32 · leo_lin<br>2024-05-06 · CC BY-NC-SA 4.0 † | 作者列 JHL7440、雷电 3 转 PCIe 3.0 ×4，附电源树及测试记录。 | **局部 · R**<br>区分隧道与本地 PCIe 吞吐，复核外设供电和掉电切换。 | 标题称雷电 4，正文为雷电 3。未验证 JHL8440、双屏和多设备并发。 |
| `L7-DISPLAY-IO`<br>A2 · B2 | [PS176 DP 转 HDMI](https://oshwhub.com/lemon_wifi/PS176)<br>OH-33 · lemon_wifi<br>2023-08-29 · Public Domain | PS176 单路转换，作者记录 1080p 144 Hz 试验及 V1 外接 3.3 V 问题。 | **局部 · R**<br>核 DP_PWR 方向和防反灌，追踪 HPD、AUX、DDC 与转换时序。 | 需补两路独立显示和混接验证，文中实测不足以证明双 4K60。 |

## Ku 分册

本次未核到完整的 Ku 或 Ka 卫星相控阵同级工程。以下只做低复杂度子电路的图纸复核，限纸面练习。数字板还需核原厂器件库与实际封装，可从选题库 AM-08 的电源表练习逐轨追踪。

| A1 板号与考点 | OSHWHub 项目与页面标注 | 已见依据 | 练习 | 与原题的差异或待核项 |
|---|---|---|---|---|
| `L8-SATCOM-Ku-DIGITAL`<br>B1 · C1 | [Zynq-7035 核心板与高速 ADC](https://oshwhub.com/z_star/zynq7035-core-board-and-high-speed-adc)<br>OH-34 · z_star<br>2024-03-26 · CC BY 3.0 † | HMCAD1511 采集模块，作者列出 QSPI 启动和 ILA 采集结果。 | **局部 · R**<br>从一条采集通道追到 FPGA，核对采样模式、接口带宽与启动存储。 | 缺 VR1902 球表、五组 DDR 及 16 收加 16 发并发验证。 |
| `L8-SATCOM-Ku-CLOCK`<br>A1 · B1 | [口袋射频时钟源](https://oshwhub.com/z_star/pocket-rf-clock-source)<br>OH-35 · z_star<br>2024-04-25 · CC BY 3.0 | 10 MHz OCXO，支持外部基准、双通道输出和参考输出。 | **局部 · R**<br>画参考切换和合成路径，区分锁定、频率精度与相位一致性。 | 缺 SYSREF、重启相位与积分抖动证据。 |
| `L8-SATCOM-Ku-RX`<br>C1 · C2 | [L 波段气象卫星放大器](https://oshwhub.com/awmisu/lna-3x2l)<br>OH-36 · awmisu<br>2024-09-18 · GPL 3.0 | 1625–1725 MHz 前端，TA1892A 滤波与三级 TQP3M9008。 | **局部 · R**<br>按各级实际连接顺序列出噪声和压缩预算，标出缺失的测量条件。 | L 波段数据不可外推至 Ku 10.7–12.75 GHz。双窗及混频另查。 |
| `L8-SATCOM-Ku-TX`<br>B1 · C1 | [AD9363 双收双发核心板](https://oshwhub.com/eda_grnajpsfg/ad9363_debug)<br>OH-37 · eda_grnajpsfg<br>2026-03-16 · GPL 3.0 | 双 TX、双 RX 经 SMA 引出。作者只在 AD9363 上验证程序。 | **局部 · R**<br>从基带接口追到发射端口，标清通道、测试点和所缺线性度证据。 | 集成收发器无法验证 Ku 13.75–14.5 GHz 的外部变频、功放或禁发保护。 |
| `L8-SATCOM-Ku-ARRAY`<br>A1 · D1 | [5.8 GHz 天线阵列 V1.0](https://oshwhub.com/libc0607/5g8_cheap_antenna_4to1_v1p0_rel)<br>OH-38 · libc0607<br>2024-09-14 · CC BY-NC-SA 4.0 | 四副成品天线配微带一分四网络，作者提供对比测量。 | **局部 · R**<br>只审阵元坐标、功分层级与各支路损耗的证据。 | 未覆盖 14.5 GHz 间距、512 点双极化和分区控制。 |
| `L8-SATCOM-Ku-POWER`<br>B1 · B2 | [六路快充电站采集板](https://oshwhub.com/w.rh/open-source-147-color-screen-six-way-sw3538-sw3526-ina226)<br>OH-39 · w.rh<br>2024-05-17 · GPL 3.0 | 分板采集，作者记录从 INA3221 改用 INA226 及温控风扇。 | **局部 · R**<br>列采样通道、传感器位置和异常时的关断覆盖表。 | 需区分六路版与四路版。八区监测、逐区关断及功放互锁均未证。 |

## Ka 分册

两个频段分开评。OH-38、OH-39 在这里换审查问题，仍沿用 Ku 的来源编号和板族。

| A1 板号与考点 | OSHWHub 项目与页面标注 | 已见依据 | 练习 | 与原题的差异或待核项 |
|---|---|---|---|---|
| `L8-SATCOM-Ka-DIGITAL`<br>A2 · C1 | [Zynq-7020 任意波形发生器](https://oshwhub.com/miaoyou/prodoc_pcb10_2026-01-31)<br>OH-40 · miaoyou<br>2026-04-27 · GPL 3.0 | 单组 DDR3，板对板扩展 DAC904E 和 ADS930E。 | **局部 · R**<br>核核心板与扩展板的时钟、数据方向、存储器分组和回流。 | 单组 DDR3 与少量转换器无法证明五组 DDR 或 Ka 全通道吞吐。 |
| `L8-SATCOM-Ka-CLOCK`<br>A1 · B2 | [恒温晶振低相噪时钟源](https://oshwhub.com/ultra-wideband-chip-verification/project_atttkfxb)<br>OH-41 · ultra-wideband-chip-verification<br>2026-04-13 · CERN Open Hardware License † | 10 MHz OCXO 经 LMK1C1104 分四路，其中两路再经滤波。 | **局部 · R**<br>比较两类输出的电平、负载和传播延时，追踪稳压级热源。 | 缺差分端接、跨板同步、孔径预算和全温相位实测。 |
| `L8-SATCOM-Ka-RX`<br>A2 · B2 | [电赛简易自动接收机](https://oshwhub.com/wh-will/mspm0g3507)<br>OH-42 · wh-will<br>2025-09-09 · GPL 3.0 † | AD608 下变频至 10.7 MHz 中频，配 LNA、AGC 和解调分支。 | **局部 · R**<br>沿射频到中频画信号路径，列镜像与滤波所需参数。 | 10.7 MHz 是中频。Ka 17.7–21.2 GHz 双窗与 16 路前端另证。 |
| `L8-SATCOM-Ka-TX`<br>A2 · B2 | [FM 混频收发机](https://oshwhub.com/handsomemingyuli/fm-mixer-transceiver)<br>OH-43 · handsomemingyuli<br>2024-07-01 · GPL 3.0 † | QN8027 调制、SA612 混频、RDA5807 解调。 | **局部 · R**<br>在图纸上区分调制、混频和滤波，列本振与镜像的审查项。 | 只练变频概念。Ka 27.5–31 GHz 的线性度、谐波和失锁保护未验证。 |
| `L8-SATCOM-Ka-ARRAY`<br>D1 · D2 | [5.8 GHz 天线阵列 V1.0](https://oshwhub.com/libc0607/5g8_cheap_antenna_4to1_v1p0_rel)<br>OH-38 · libc0607<br>2024-09-14 · CC BY-NC-SA 4.0 | 与 Ku 共用同一 5.8 GHz 小阵列，作者未测端口隔离。 | **局部 · R**<br>分开记录馈线相位、温漂和测量参考面，标出不可推导项。 | 未验证 31 GHz 阵列扫描、相位温漂和 512 个阵元。 |
| `L8-SATCOM-Ka-POWER`<br>B1 · D2 | [六路快充电站采集板](https://oshwhub.com/w.rh/open-source-147-color-screen-six-way-sw3538-sw3526-ina226)<br>OH-39 · w.rh<br>2024-05-17 · GPL 3.0 | 与 Ku 共用同一采集板，另看温度显示及风扇控制。 | **局部 · R**<br>按版本核对测温、风扇和告警的关系，列掉电后失效路径。 | 温控风扇无法证明 Ka 功放的热耗散或栅漏互锁。 |

## 备选项目

首选资料缺失或需要比较不同实现时使用。先查作者、复刻关系和版本。OH-17 与 OH-47 同作者且存在前后代关系，按同族处理。

| A1 板号与考点 | OSHWHub 项目与页面标注 | 已见依据 | 练习 | 与原题的差异或待核项 |
|---|---|---|---|---|
| `L2A-CP2102`<br>C2 · D1 | [CP2102-GMR 下载模块](https://oshwhub.com/pchengwl/usb-zhuan-chuan-kou)<br>OH-44 · pchengwl<br>2022-01-20 · GPL 3.0 | 有自恢复保险丝、TX/RX 灯和 ESP32 自动下载电路，作者称已打板。 | **同芯片 · E**<br>分开核查串口负载和握手线。 | 下载支路不计入双板的共同接口，保护器件逐脚另核。 |
| `L2B-CH340N`<br>B1 · D2 | [小体积 CH340N 转串口](https://oshwhub.com/xxfxfxfxfdx/usb-serial-ch340n)<br>OH-45 · xxfxfxfxfdx<br>2024-08-06 · GPL 3.0 | 16 针 USB-C 母座，双 CC 下拉和 AMS1117。 | **同芯片 · E**<br>复核正反插路径，比较保护件位置对双线长度的代价。 | 外供电流需另核供电合同、压差和温升。 |
| `L3-STM32F411`<br>A2 · B2 | [F411CEU6 DevKit](https://oshwhub.com/myry2024/stm32f411-devkit)<br>OH-46 · myry2024<br>2025-10-21 · GPL 3.0 | 有低速晶体、SD 卡、屏幕、Flash 和 IO 引出。 | **同芯片 · E**<br>对比引脚分配与外设争用，检查调试路径。 | 外部 Flash 不替代 32 KiB I²C EEPROM。 |
| `L5-Power-305W`<br>B1 · D2 | [TPS53355 降压模块](https://oshwhub.com/lothlorien/tps53355)<br>OH-47 · lothlorien<br>2024-11-04 · GPL 3.0 † | TI TPS53355 单路 12 V 转 5 V、标称 30 A，四层板和 XT60，有仿真、实物及散热修订。 | **局部 · R**<br>只审 5 V 支路的高电流回路、铜区瓶颈和热路径，区分仿真与实测。 | 不覆盖 5 V 40 A、多相均流及五路同时满载，不能外推被动散热能力。 |
