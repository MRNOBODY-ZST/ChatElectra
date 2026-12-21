---
name: review-switching-power-layout
description: 按 TI SNVA021C（AN-1149）、Infineon 2EDN/1EDN 栅极驱动布局笔记和 Infineon XDPS2201E 布局规则，只读审查开关电源功率级的 PCB 布局。覆盖 Buck 热回路的辨认、输入输出电容与电感摆放、反馈与补偿走线、接地、栅极驱动旁路电容与栅极走线、离线控制器的高 dv/dt 走线与高 di/dt 回路，逐条给出板上实测、页码和还缺的资料。
---

# 审查开关电源功率级的布局

先按[原厂示例复现](../pcb-routing-style/references/example-layout.md)只读比对确切型号的示例电路、BOM、正反面和各铜层。把图号、对应实物和差异列在通用拓扑检查之前。查不到原图的项目标未核实。

若需新设计、重选、缩小器件或查 WEBENCH，请先用[电源设计](../design-power-supply/SKILL.md)。复核铜区与重复导线时查[实填铜检查](../pcb-routing-style/references/layout-decisions.md)。

## 这个 Skill 做什么

把三份厂商文档的每一条布局规则对照到当前板子上，输出“条目 → 板上实测 → 结论 → 页码”。全程只读，不改板。

三份文档各管一块，逐条检查表分三个文件。**开始审查前先读对应的那份**，本文件只讲流程。

| 检查表 | 原文 | 适用对象 | 知识库范围 |
|---|---|---|---|
| [references/snva021c.md](references/snva021c.md)（S 条目） | TI SNVA021C，AN-1149 | 任何电感式开关电源的通用准则：Buck、Boost、Flyback、反相 Buck/Boost、SEPIC | `switching-power-layout` |
| [references/infineon-gate-driver.md](references/infineon-gate-driver.md)（G 条目） | Infineon AN_1801_PL52_1801_132230 | Infineon EiceDRIVER 2EDN/1EDN 系列栅极驱动器，文中料号是 2EDN7524F 和 1EDI20N12AF | `mosfet-gate-driver` |
| [references/xdps2201e.md](references/xdps2201e.md)（X 条目） | Infineon PCB Layout Rules - XDPS2201E | **只针对 XDPS2201E 控制器**，器件专用 | `xdps2201e` |

这三份文档几乎都是定性规则。全部数值只有这些：每安培 15 mil 线宽、每 200 mA 一个过孔（SNVA021C）；旁路电容为负载电容的 20 倍、10 nF 负载至少 200 nF、390 Ω 配 33 pF、4 Ω–10 Ω 串阻、约 1 kΩ@100 MHz 磁珠（Infineon 栅极驱动笔记，均为示例或经验值）；VS 滤波转折频率约为最低开关频率的 1/10（XDPS2201E）。所以多数条目的结论是“报告实测几何量，原文未给阈值”。

## 什么时候不要用

| 情况 | 去哪里 |
|---|---|
| 想知道回路电感是多少 nH、开关节点会振铃到多少伏 | 做不到。这需要叠层参数加场求解，或者示波器实测。本 Skill 只报告回路的几何事实。 |
| 要判断环路是否稳定、相位裕量够不够 | 做不到。三份文档都不讲环路分析。见下面的 TI 应用笔记索引，那些笔记不在本地库。 |
| 要选电感量、电容容值、栅极电阻阻值 | 三份文档都不给选型方法。查芯片和 MOSFET 的数据手册。 |
| 栅极驱动器不是 2EDN/1EDN 系列 | G 条目的数值不能套用。可以借用定性做法，但要注明出处是另一系列的文档，并以实际驱动器的数据手册为准。 |
| 离线控制器不是 XDPS2201E | X 条目不适用。引脚名、回路编号都是这颗芯片专有的。 |
| 要核对安规爬电距离、电气间隙 | 三份文档都没有涉及。按适用的安规标准另查。 |
| 只想核对单片机电源引脚的去耦电容 | [review-avr-hardware](../review-avr-hardware/SKILL.md)、[review-avr-decoupling](../review-avr-decoupling/SKILL.md)，或 [review-esp32s3-layout](../review-esp32s3-layout/SKILL.md) 的电源章节。 |
| 想让工具自动布功率走线 | 做不到。[route-selected-nets](../route-selected-nets/SKILL.md) 只为普通双焊盘信号网找路，不布差分对、时钟、受控阻抗或等长网络，也不适合用来铺功率级的大电流铜皮、开关节点和栅极回路。本 Skill 只**审查**这些网，不布线。 |
| 只想查某一条规则的原句和页码 | [lookup-pcb-knowledge](../lookup-pcb-knowledge/SKILL.md)。 |

## 第 1 步：确认审的是什么

缺哪项就问用户，不要猜。

1. **拓扑和控制器**：Buck、Boost、Flyback 还是别的；控制器或稳压芯片的完整料号。开关是集成在芯片里还是外置 MOSFET。
2. **用哪份检查表**：任何电感式开关电源都过 S 条目。有 2EDN/1EDN 系列驱动器时加 G 条目。控制器是 XDPS2201E 时加 X 条目。料号不符就不要用 G 或 X 的数值。
3. **原理图**：功率级、反馈分压、补偿网络、栅极驱动电路。来自工程师。网名和位号必须从原理图读，不能凭网名猜功能。
4. **工作条件**：输入电压范围、输出电压和电流、开关频率。S16 的线宽和 S21 的过孔数要用电流来算；X35 要用最低开关频率。
5. **器件资料**：电感的磁芯类型（S1–S4）、MOSFET 的 Ciss（G11）、BOM 里的容值和封装。桥接读不到这些。
6. **审哪些章节**：用户点名的，或“全部”。

### 先在原理图上认出热回路

量任何东西之前，先在原理图上把回路画出来。认错了回路，后面量得再准也没有用。

SNVA021C 第 2 页给了方法的出发点：开关稳压器有开关导通和开关关断两种功率状态，每种状态下导通的功率器件各自构成一个电流环（S22）。下面的推导是通用电路分析，**不是三份文档的原话**；SNVA021C 没有用“热回路”这个词，它的示例电路还是一只升压芯片。

Buck 的两个电流环：

| 状态 | 电流路径 |
|---|---|
| 高边开关导通 | 输入电容正端 → 高边开关 → 开关节点 SW → 电感 → 输出电容 → 地 → 输入电容负端 |
| 高边开关关断 | 低边开关或续流二极管 → 开关节点 SW → 电感 → 输出电容 → 地 → 低边开关或二极管 |

电感电流是连续的，所以“SW → 电感 → 输出电容”这一段在两个状态里都有电流，变化慢。两个状态**不重合**的部分，电流在每个开关沿被突然接通和切断，这一圈就是热回路：

**输入电容 → 高边开关 → 低边开关（或续流二极管）→ 回到输入电容的地端。**

在板上对应到器件和网：

| 回路成员 | 板上是什么 | 所在网 |
|---|---|---|
| 输入电容 | 离开关最近的那只陶瓷输入电容。大容量电解电容离得远，不算在高频回路里 | VIN 与功率地 |
| 高边开关 | 外置 MOSFET；或集成芯片的 VIN 引脚到 SW 引脚之间 | VIN → SW |
| 低边开关或二极管 | 外置 MOSFET 或肖特基二极管；或集成芯片的 SW 引脚到 PGND 引脚之间 | SW → 功率地 |
| 返回段 | 低边开关源极（或二极管阳极、芯片 PGND 引脚）到输入电容地焊盘之间的铜 | 功率地 |

几个辨认要点：

- **同步整流的集成 Buck 芯片**，两只开关都在芯片里，板上的热回路只剩三样：输入陶瓷电容、芯片 VIN 引脚、芯片 PGND 引脚，以及连接它们的铜和过孔。
- **电感和输出电容不在 Buck 的热回路里。**它们流过的是连续电流。电感一端接的 SW 节点是高 dv/dt 节点，那是另一类问题（容性耦合），要单独看铜面积和它与反馈线的距离。
- **拓扑换了，热回路的位置也换。**Boost 的不连续电流在输出侧，热回路是开关、输出二极管、输出电容这一圈，SNVA021C 的图 1 就是这种电路。Flyback 原边和副边各有一个。不要把 Buck 的结论搬过去，按上面的“两个状态取不重合部分”重新画。
- **XDPS2201E 的板子直接用原文的回路编号。**原文第 6 页的电路图已经画出 L1、L2、L3，并另外点名栅极驱动回路和 VCC 整流回路（X8）。
- **栅极驱动有自己的回路**：驱动器旁路电容 → 驱动器输出 → 栅极电阻 → MOSFET 栅极 → 源极 → 回到旁路电容的地端。G7、G9、G16 审的是这一圈的几段。

认出回路后，把成员的位号和网名写进报告的“审查范围”，再开始量。

## 第 2 步：取证

先按项目约定绑定 session 和 PCB UUID。桥接返回的坐标单位是 mil。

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

`capture_board_view` 用来截取回路所在区域的画面附在报告里，便于人核对。结论要以 `inspectNet`、`inspectRegion` 读到的坐标为依据，不能只凭截图判断。

叠层的介质厚度、铜厚桥接读不到，要工程师提供板厂叠层表。

## 第 3 步：逐条对照

打开检查表，一行一行过。每行给出四种结论之一：

| 结论 | 含义 |
|---|---|
| **满足** | 设计符合原文，并且能指出具体器件、网或图元。 |
| **不满足** | 设计与原文相反，并且能指出具体器件、网或图元。 |
| **证据不足** | 判断所需的资料没有。写明缺什么。 |
| **不适用** | 这一条的前提不成立，例如没有外部补偿元件、没有用输入 RC、控制器不是 XDPS2201E。 |

这几份文档特有的容易出错的地方：

- **回路电感不能只从走线长度推出来。**电感取决于去路和回路围出的面积、铜的宽度、到参考平面的介质厚度、过孔数量和位置，以及电容和封装自身的寄生电感。同样长的两段铜，一段紧贴地平面来回、一段绕成开口的环，电感可以差很多。桥接读不到介质厚度。所以只报告几何事实：回路成员、每段的层和长度、线宽、过孔数、回路外接矩形。不要给出 nH，不要用“每毫米多少 nH”去估，结论写“原文未给阈值”。要数值就需要叠层加场求解，或实测开关节点振铃。
- **三份文档都没有给距离阈值。**“尽可能近”“短”“适当距离”没有数字。有明确反例时（电容在板子另一端、反馈线从电感下面穿过）可以判“不满足”并写出位置；其他情况报告实测值，结论写“原文未给阈值”。
- **不要把建议升级成要求。**SNVA021C 全文是 try to、should、good practice。Infineon 栅极驱动笔记除了“需要建立地平面”用了 needs to，其余是 should 和 recommended。XDPS2201E 文档是要点式幻灯片，没有强制措辞。检查表的“类型”列已标注。
- **15 mil/A 和 200 mA/过孔是经验下限，不是载流计算。**原文没有给铜厚、温升、过孔孔径条件。线宽低于 15 mil/A 可以判“不满足 S16”；高于它不等于温升合格，要注明这一点。功率网用铺铜而不是走线时，`inspectNet` 的线宽不代表有效截面，改用 `inspectRegion` 取铺铜并说明。
- **S5 与 S6 冲突时 S5 优先。**原文明确说反馈线远离噪声源比走得短更重要。反馈线绕远但避开了电感，不要判“不满足 S6”。
- **SNVA021C 的示例是 Boost。**图 2–4 是 LM2585S-12 升压电路的布局，不能拿来当 Buck 的摆放模板。
- **20 倍旁路电容有前提。**G11 对应的是 5% 的 VDD 纹波。先问清纹波要求和 MOSFET 的 Ciss，缺任何一项写“证据不足”。200 nF 是 10 nF 负载下的示例，不是通用下限。
- **输入 RC、VCC 串阻和磁珠都是可选措施。**原文说 2EDN/1EDN 通常不需要输入 RC（G18），只在 PWM 线长且屏蔽不好时才建议加。板上没有这些器件不能判“不满足”。
- **Infineon 栅极驱动笔记第 9 页查不到知识库原句。**该页的文本抽取含无效字符，栅极走线（G16、G17）的卡片只引了节标题，输入 RC（G18–G21）没有卡片。引用这几条时给出“第 9 页”并请工程师打开原页，不要说成知识库已核对的原句。
- **原文没有栅极电阻的规则。**Infineon 栅极驱动笔记的原理图上有栅极电阻，但正文没有讨论取值和摆放。被问到时照实回答“这份文档没有”，不要编造。
- **XDPS2201E 的 ZCD 引脚不加或只加很小的滤波电容**（X38），和 FB、CS 引脚建议加 RC 滤波正好相反。逐个引脚核对，不要一概而论。
- **高边驱动域与 IC 地重叠要同时引用两处。**X15 说不能重叠，X57 说示例板上有一些重叠、在单级应用中不那么关键。发现重叠时报告位置和层，把两处都列出来，由工程师判断。
- **原理图里的地不止一个。**离线电源原边地、副边地、IC 小信号地、副边稳压电路地在板上可能是同一个网名的不同支路，也可能是不同网。判断“只接到 IC 地”（X25、X43、X48）要看焊盘接到地网的哪条支路，网名相同不能证明满足。

引用原文句子时用知识库取带页码和哈希的出处：

```powershell
python knowledge/kb.py search "功率走线每安培要多宽" --scope switching-power-layout --limit 1
python knowledge/kb.py search "驱动器旁路电容要比栅极电容大多少" --scope mosfet-gate-driver --limit 1
python knowledge/kb.py search "ZCD 引脚能不能加滤波电容" --scope xdps2201e --limit 1
```

在 Harness 里对应 `kb_search({query, scope})` 和 `kb_show({id})`。三个范围不要混用：用 `xdps2201e` 范围查到的结论只对 XDPS2201E 成立。

### 需要更深入时查哪份 TI 应用笔记

下表摘自 TI SLVA958B《Quick Reference Guide To TI Buck Switching DC/DC Application Notes》（June 2021，Revised May 2022，共 26 页）第 3–10 节的清单，标题和文献号照该指南所列。**除 SNVA021 外，这些笔记都不在本地知识库里**，本 Skill 没有读过它们的内容，不能引用其中的数值。需要时到 ti.com 按文献号下载，由工程师阅读。SLVA958B 本身只作索引，没有做成知识卡片。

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

该指南按主题分节，没有专门的“电感、电容选型”一节；上表这一类是从它的基础、EMI 和计算三节里挑出来的。指南里还有大量针对具体 TI 料号的笔记（第 8 节），用到对应芯片时再去查。

## 第 4 步：回报

一行一条，按下面的格式。表中位号和数字仅示意格式。

| 条目 | 原文内容（类型） | 板上实测 | 结论 | 出处 |
|---|---|---|---|---|
| S16 | 功率走线不小于每安培 15 mil（建议，经验下限） | VIN 网 C3 到 U1.2 线宽 40 mil，设计电流 3 A，折合 13.3 mil/A | 不满足 | SNVA021C 第 2 页 |
| S9 | 小容量陶瓷输入电容尽可能靠近 VIN 引脚（建议） | C3 与 U1 同在顶层，C3.1 到 U1.2 铜长 85 mil，地端经 2 个过孔 | 原文未给阈值，报告实测 | SNVA021C 第 2 页 |
| G11 | 5% 纹波时旁路电容为负载电容的 20 倍（典型值） | C12 = 1 µF，MOSFET Ciss 未提供 | 证据不足：缺 Q4 数据手册的 Ciss 和纹波要求 | Infineon 栅极驱动笔记第 7 页 |
| X38 | ZCD 不加滤波电容或只用很小的值（建议） | ZCD 引脚对地有 C21 = 1 nF | 原文未给“很小”的数值，报告实测并提请核对延时 | XDPS2201E 布局规则第 13 页 |

表格之后再写四段：

1. **热回路和其他回路的几何事实**：每个回路列出成员位号、网名、各段所在层与长度、过孔数、外接矩形。注明这些不是电感值。
2. **不满足项**：每项指出器件位号、网名和坐标。
3. **还缺的资料**：合并成一张清单，通常是叠层表、MOSFET 和电感数据手册、设计电流、开关频率范围、纹波要求。
4. **审查范围**：拓扑、控制器和驱动器料号、PCB UUID、用了哪几份检查表、审了哪些章节，以及没有覆盖的事项（回路电感数值、环路稳定性、热、安规间距、EMI 实测）。

## 出处

- TI SNVA021C，AN-1149 Layout Guidelines for Switching Power Supplies，October 1999，Revised April 2013，官方 PDF 的 SHA-256 为 `b094d3c5a7b7cdd9dbe58da06b9127970fe596643123d6663f30313ebc57ce73`。[原文 PDF](https://www.ti.com/lit/an/snva021c/snva021c.pdf)
- Infineon AN_1801_PL52_1801_132230，PCB layout guidelines for MOSFET gate driver，Part I: 2EDN/1EDN family，V 1.0，2018-01-31，官方 PDF 的 SHA-256 为 `584d3f5ebdf37af73e766b81e8e9d76d9bac9637251322201fe6268c9d1d2e45`。[原文 PDF](https://www.infineon.com/assets/row/public/documents/24/42/infineon-applicationnote-gatedriver-mosfet-pcb-layout-guidelines-for-mosfet-gatedriver-applicationnotes-en.pdf)
- Infineon PCB Layout Rules - XDP digital power XDPS2201E，V1.0.0，2026-11-02，原文未印文档号，官方 PDF 的 SHA-256 为 `77c644e165fb915f8209784c44ac333df078c4f4bac14796b49656629fc1c5bc`。[原文 PDF](https://www.infineon.com/assets/row/public/documents/24/57/infineon-xdps2201e-pcb-layout-rules-additionaltechnicalinformation-en.pdf)
- 索引用：TI SLVA958B，Quick Reference Guide To TI Buck Switching DC/DC Application Notes，June 2021，Revised May 2022，本地缓存文件 `ti-slva958b.pdf` 的 SHA-256 为 `64c18cdf1f7ce834bdc63ff898d9b4e6821d44dc3dbd2cdb373f44115da3cebb`。只用作索引，没有做成知识卡片。

[知识库命令](../../../knowledge/README.md)
