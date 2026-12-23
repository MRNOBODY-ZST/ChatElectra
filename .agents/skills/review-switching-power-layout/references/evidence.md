# 功率级取证与文献定位

## 各条目的取证入口

| 检查表章节 | 需要什么证据 | 从哪里拿 |
|---|---|---|
| S 1 电感 | 磁芯类型；电感与反馈、补偿器件的位置关系 | BOM 和电感数据手册；`inspectBoard` 读位置和所在面 |
| S 2 反馈 | 反馈网每段的层、长度、线宽；它与电感焊盘、SW 铜的间距；中间层有无地铜隔开 | `inspectNet` 读反馈网并沿 `cursor` 取完；`inspectRegion` 逐层取反馈线周围的对象和铺铜 |
| S 3 滤波电容 | 输入陶瓷电容到 VIN 引脚、到功率地引脚的铜路径；前馈电容位置 | 原理图确认是哪只电容；`inspectBoard`；`inspectNet` 读 VIN 网和地网在该处的线段与过孔 |
| S 4 补偿 | 补偿元件到芯片、到电感的距离 | `inspectBoard`；`inspectNet` 读 COMP 网 |
| S 5 走线与地 | 功率网的线宽、长度、换层过孔数；电感、输出电容、二极管的相互位置；各功率器件地焊盘的接地方式；顶底层地铜；两个电流环的绕向 | `inspectNet` 逐网读；`inspectNetRules` 读线宽规则；`inspectRegion` 取铺铜；电流值来自设计规格 |
| S 6 散热 | 散热焊盘所接铜皮的范围 | `inspectRegion`；要求的铜面积来自器件数据手册 |
| G 2 地平面 | 驱动器周围各层的地铜；驱动器 GND 引脚接铺铜还是细线 | `inspectRegion`；`inspectNet` |
| G 3 旁路电容 | 旁路电容到驱动器 VDD、GND 引脚的铜路径；VDD 线与地线的间距；容值与 MOSFET Ciss 的比值 | `inspectBoard`；`inspectNet`；BOM 和 MOSFET 数据手册 |
| G 4.1 栅极走线 | 驱动器到 MOSFET 的距离；栅极网的线段长度、线宽、过孔 | `inspectBoard`；`inspectNet`；`inspectNetRules` |
| G 4.2 输入 RC | 是否有 RC；PWM 走线长度和屏蔽情况；RC 到输入引脚的距离 | 原理图；`inspectNet`；`inspectRegion` |
| G 4.3 VCC 串阻 | 有无串阻或磁珠，阻值 | 原理图和 BOM |
| X 高 dv/dt | VSW、VSR 等网的铜范围；高边驱动域（含自举电路）在各层的范围，与 IC 地是否重叠；到小信号线的间距 | 原理图找出网名；`inspectNet`；`inspectRegion` 逐层取同一矩形 |
| X 高 di/dt | L1–L3、栅极驱动回路、VCC 整流回路各自的器件和铜路径；并联的陶瓷或薄膜电容位置；IC 是否落在回路内 | `inspectBoard`；`inspectNet`；`capture_board_view` |
| X 接地 | T1、T2、T3 三条地支路和星形点 SP；地铜的切缝；小信号器件的地接到哪条支路 | `inspectNet` 读原边地网；`inspectRegion` 取地铺铜 |
| X 引脚 | VS、ZCD、FB、CS 各网的走线长度、周围的地铜、外围器件位置；RC 取值 | `inspectNet`；`inspectRegion`；`inspectBoard`；原理图 |
| X 副边 | SR MOSFET 的漏源走线；SR 控制器位置；副边稳压电路的地铜皮和它的连接点 | `inspectBoard`；`inspectNet`；`inspectRegion` |

## TI 应用笔记索引

下表摘自 TI SLVA958B《Quick Reference Guide To TI Buck Switching DC/DC Application Notes》（June 2021，Revised May 2022，共 26 页）第 3–10 节的清单，标题和文献号照该指南所列。此索引仅供查找文献。除 SNVA021 外，这些笔记未随附，引用前按文献号查阅对应原文。SLVA958B 本身只作索引，没有做成知识卡片。

| 主题 | 文献号 | 标题（照指南所列） | 指南页 |
|---|---|---|---|
| 布局 | SNVA021 | Layout Guidelines for Switching Power Supplies（即本 Skill 的 S 条目，本地已有） | 12 |
| 布局 | SLYT614 | Five Steps to a Great PCB Layout for a Step-Down Converter | 9 |
| 布局 | SLPA005 | Reducing Ringing Through PCB Layout Techniques | 12 |
| 布局 | SLUP230 | Constructing Your Power Supply – Layout Considerations | 12 |
| 布局 | SLVA818 | Space Optimized, “Clam Shell” Layout for Step-Down DC/DC Converters | 13 |
| 布局 | SLVA963 | Reduced Size, Double-Sided Layout for High-Current DC/DC Converters | 12 |
| EMI | SNVA638 | Layout Tips for EMI Reduction in DC/DC Converters | 17 |
| EMI | SNVA803 | Improve High-Current DC/DC Regulator EMI Performance for Free With Optimized Power Stage Layout | 17 |
| EMI | SLYT465 | Controlling the Switch-node Ringing of Synchronous Buck Converters | 16 |
| EMI | SLUP100 | Snubber Circuits: Theory, Design and Application | 16 |
| EMI | SNVA489 | Simple Success With Conducted EMI From DC/DC Converters | 17 |
| EMI | SNVA801 | Analysis and Design of Input Filters for DC-DC Circuits | 16 |
| 热 | SNVA183 | A Guide to Board Layout for Best Thermal Resistance for Exposed Packages | 15 |
| 热 | SNVA951 | PCB Thermal Design Tips for Automotive DC/DC Converters | 14 |
| 热 | SNVA207 | Techniques for Thermal Analysis of Switching Power Supply Designs | 14 |
| 热 | SNVA419 | Thermal Design by Insight, not Hindsight | 14 |
| 环路稳定性 | SNVA364 | How to Measure the Loop Transfer Function of Power Supplies | 21 |
| 环路稳定性 | SLVA381 | Simplifying Stability Checks | 21 |
| 环路稳定性 | SLVA289 | Optimizing Transient Response of Internally Compensated DC-DC Converters with Feedforward Capacitor | 9 |
| 电感、电容选型 | SLVA477 | Basic Calculation of a Buck Converter's Power Stage | 7 |
| 电感、电容选型 | SLVA874 | Calculating Output Capacitance to Meet Transient and Ripple Requirements of an Integrated POL Converter Design Based on D-CAPx™ Modulators | 16 |
| 电感、电容选型 | SLVA630 | Output Ripple Voltage for Buck Switching Regulator | 21 |
| 反馈分压 | SLYT469 | Design Considerations for a Resistive Feedback Divider in a DC/DC Converter | 9 |

上表的“电感、电容选型”汇总了原指南基础、EMI 和计算三节中的条目。指南里还有大量针对具体 TI 料号的笔记（第 8 节），用到对应芯片时再去查。

## 出处

- TI SNVA021C，AN-1149 Layout Guidelines for Switching Power Supplies，October 1999，Revised April 2013，官方 PDF 的 SHA-256 为 `b094d3c5a7b7cdd9dbe58da06b9127970fe596643123d6663f30313ebc57ce73`。[原文 PDF](https://www.ti.com/lit/an/snva021c/snva021c.pdf)
- Infineon AN_1801_PL52_1801_132230，PCB layout guidelines for MOSFET gate driver，Part I: 2EDN/1EDN family，V 1.0，2018-01-31，官方 PDF 的 SHA-256 为 `584d3f5ebdf37af73e766b81e8e9d76d9bac9637251322201fe6268c9d1d2e45`。[原文 PDF](https://www.infineon.com/assets/row/public/documents/24/42/infineon-applicationnote-gatedriver-mosfet-pcb-layout-guidelines-for-mosfet-gatedriver-applicationnotes-en.pdf)
- Infineon PCB Layout Rules - XDP digital power XDPS2201E，V1.0.0，2026-11-02，原文未印文档号，官方 PDF 的 SHA-256 为 `77c644e165fb915f8209784c44ac333df078c4f4bac14796b49656629fc1c5bc`。[原文 PDF](https://www.infineon.com/assets/row/public/documents/24/57/infineon-xdps2201e-pcb-layout-rules-additionaltechnicalinformation-en.pdf)
- 索引用：TI SLVA958B，Quick Reference Guide To TI Buck Switching DC/DC Application Notes，June 2021，Revised May 2022，本地缓存文件 `ti-slva958b.pdf` 的 SHA-256 为 `64c18cdf1f7ce834bdc63ff898d9b4e6821d44dc3dbd2cdb373f44115da3cebb`。只用作索引，没有做成知识卡片。

[知识库命令](../../../../knowledge/README.md)
