---
name: review-ultrascale-pcb
description: 按 AMD/Xilinx UG583 (v1.19) 只读审查 UltraScale、UltraScale+ FPGA 和 Zynq UltraScale+ MPSoC、RFSoC 的板级设计（存储器接口除外）。覆盖按器件的去耦电容表与摆放、VCCINT 最大电流、MPSoC 电源轨整合、RFSoC 模拟与时钟布线、PS 各接口（QSPI、SD/eMMC、USB、RGMII、PCIe、JTAG、时钟、复位、PS-GTR）、MIPI D-PHY、器件移植、SelectIO 端接和高速过渡结构，逐条给出实测、表号页码和还缺的资料。
---

# 审查 UltraScale / UltraScale+ / Zynq UltraScale+ 的 PCB 设计

## 这个 Skill 做什么

把 UG583《UltraScale 架构 PCB 设计用户指南》里除存储器接口以外的每一条规则，对照到当前设计的原理图和 PCB 上，输出“条目 → 实测 → 结论 → 表号与页码”。全程只读，不改板。

逐条检查表按主题分成四个文件。**开始审查前先读用到的那几个**，本文件只讲流程。

| 文件 | 原文章节 | 页 |
|---|---|---|
| [references/ug583-pds.md](references/ug583-pds.md) | 第 1 章：按器件的去耦电容表、电容规格与摆放、VCC_PSDDR_PLL、VCCINT_VCU、MPSoC 电源轨整合、VCCINT 最大电流 | 15–45 |
| [references/ug583-rfsoc.md](references/ug583-rfsoc.md) | 第 3 章：RFSoC 的 PDN、最大电流、模拟地、balun、时钟、模拟和时钟对布线、叠层样本、ADC/DAC 电源 | 142–176 |
| [references/ug583-ps-interfaces.md](references/ug583-ps-interfaces.md) | 第 4 章：MPSoC PS 的各个接口、PS-GTR、本章的 PCB 设计检查表 | 177–186 |
| [references/ug583-other.md](references/ug583-other.md) | 第 5 章 MIPI D-PHY；第 6–9 章移植；第 10 章 SelectIO 信号；第 11 章 PCB 技术基础；第 12 章高速信号过渡；附录 B、C | 187–283、292–296 |

**两点必须写进每一份审查报告：**

1. 这些规则只适用于 UG583 点名的 UltraScale、UltraScale+、Zynq UltraScale+ MPSoC、RFSoC 器件，不能推广到其他器件。
2. 本地这份是 **v1.19（2020 年 9 月 2 日，简体中文版）**。AMD 之后发布过更新的修订版，器件清单和数值都可能变过。签核前必须把报告里用到的每个数字对照当前修订版复核。中文版首页还注明：与英文版有歧义时以英文为准。

SelectIO 信号在这一版里是**第 10 章**，第 11 章是 PCB 技术基础。

这个 Skill 只审查，不布线。差分对、时钟、控阻抗线、等长线都不在 [route-selected-nets](../route-selected-nets/SKILL.md) 的能力范围内，那个 Skill 只处理普通双焊盘信号。

## 什么时候不要用

| 情况 | 去哪里 |
|---|---|
| 审 DDR4、DDR3、LPDDR4、LPDDR3、RLDRAM 3、QDR 等存储器接口（原文第 2 章和附录 A） | review-ultrascale-memory |
| 器件是 Versal | review-versal-pcb。UG583 不覆盖 Versal。 |
| 只想审 BGA 出线、过孔扇出、焊盘设计 | review-bga-fanout |
| 器件是 7 系列、Spartan、其他厂商的 FPGA 或 SoC | 不适用。 |
| 要 GTH、GTY 收发器的电源滤波和布线数值 | UG583 不给，原文指向 UG576、UG578。本 Skill 只有 PS-GTR 和第 12 章的通用过渡结构。 |
| 要电源轨的额定电压、容限、上电顺序 | UG583 不给，查数据手册 DS892、DS893、DS922、DS923、DS925、DS926。 |
| 要通用的高速布局规则而不是这份指南的条目 | [lookup-pcb-knowledge](../lookup-pcb-knowledge/SKILL.md) |
| 要给某个网实际布线 | 普通双焊盘信号用 [route-selected-nets](../route-selected-nets/SKILL.md)。差分、时钟、控阻抗、等长网它不做。 |

处理器换成 TI AM64x 时的 DDR 审查见 [review-am64x-ddr-layout](../review-am64x-ddr-layout/SKILL.md)，它的写法和本 Skill 相同，可以当参照。

## 第 1 步：确认审的是什么

缺哪项就问用户，不要猜。

1. **器件**：完整料号，包括系列、封装和速度等级，例如 XCZU7EV-2FFVC1156I。去耦表、最大电流表按“器件-封装”查，VCCINT_IO 的接法按速度等级定，EV 器件才有 VCU，DR 器件才是 RFSoC。
2. **用到哪些功能**：PS 的哪些接口（QSPI、eMMC、SD、RGMII、ULPI、PS-GTR 上跑的是 USB 3.0、PCIe、SATA、DisplayPort 还是 SGMII）、有没有 MIPI D-PHY、RFSoC 用了哪些 ADC/DAC 通道、是否用 VCU。
3. **这块板是否要兼容多个器件**：只装一个固定器件时，第 6–9 章整体不适用。
4. **电源方案**：每个调节器带哪些电源轨，MPSoC 属于哪个用例（始终开启的三种，或全功耗管理）。
5. **叠层表**：层数、每层用途、介质厚度、Dk、铜厚、目标阻抗。来自板厂，桥接读不到。
6. **封装管脚延时**：PS 接口的偏差限值都含封装延时，要从 Vivado 导出。
7. **审哪些章节**：用户点名的，或“全部”。

## 第 2 步：取证

先按项目约定绑定 session 和 PCB UUID。坐标单位是 mil。

| 检查表章节 | 需要的证据 | 从哪里拿 |
|---|---|---|
| pds 第 2–4 节 去耦数量 | 每条电源轨上各容值电容的只数；每个 I/O bank 的电容；哪些轨共用平面 | 原理图 + BOM 逐轨清点；`inspectNet` 读电源网上的焊盘确认电容确实接在该轨 |
| pds 第 5 节 摆放 | 每只电容的封装、所在面、中心坐标；FPGA 中心和外框 | `inspectBoard`；距离按 1 英寸 = 1000 mil 换算 |
| pds 第 6 节 VCC_PSDDR_PLL | 磁珠和电容的料号；BGA 球到 0603 电容的铜是平面还是走线，宽度和长度 | BOM；`inspectNet` 读线段和过孔；`inspectRegion` 取该网铺铜 |
| pds 第 7 节 VCCINT_VCU | 是否独立供电；表 1-12 的电容；平面最窄处宽度；相邻层是否为地 | 原理图 + BOM；`inspectRegion`；`inspectBoard` 的层清单 + 叠层表 |
| pds 第 9 节 电源整合 | 每个调节器带的轨；ADC 和 PLL 轨的滤波 | 原理图 |
| pds 第 10 节 最大电流 | XPE 估算的 VCCINT 电流 | 工程师提供 XPE 报告 |
| rfsoc 布线 | 模拟对和时钟对的线宽、对内间距、分段长度和层；信号过孔旁的地过孔；防护线和缝合过孔；balun、耦合电容、校准电阻的位置 | `inspectNet` 逐网读取并沿 `cursor` 取完；`inspectRegion` 取周围过孔和铺铜；`inspectBoard`；`capture_board_view` 看整体 |
| rfsoc 隔离度、损耗、纹波 | S 参数、电源纹波 | 仿真或测量报告。板上几何给不出结论 |
| ps-interfaces 各接口 | 上拉、串阻、耦合电容的阻值和位置；每条线的长度和层 | 原理图 + BOM；`inspectBoard`；`inspectNet` |
| ps-interfaces 偏差 | PCB 延时加封装延时 | `inspectNet` 的分段长度 + 叠层给的传播速度 + Vivado 封装延时 |
| ps-interfaces PS-GTR | 差分线宽和间距、P/N 长度、耦合电容、PS_MGTRREF 电阻、电源去耦 | `inspectNet`、`inspectNetRules`；原理图 + BOM；阻抗要叠层和场求解 |
| other 第 5 章 MIPI | 所在层、长度、对内和对外间距、P/N 与通道间长度差 | `inspectNet`、`inspectRegion`、`inspectNetRules` |
| other 第 6–9 章 移植 | 候选器件清单、引脚分配、选装电阻、预留电容焊盘 | 原理图、BOM、引脚分配表；UG575、UG1075 |
| other 第 10 章 SelectIO | 拓扑、端接电阻位置和阻值、残桩长度 | 原理图；`inspectNet` 的线段端点和焊盘 |
| other 第 11–12 章 | VREF 电容、电容是否共用过孔、平面对介质厚度、焊盘下的平面开窗、差分过孔尺寸 | `inspectNet`、`inspectRegion`；叠层表 |

阻抗的判断需要叠层和场求解。手里只有线宽和线距时，结论写“证据不足”。

## 第 3 步：逐条对照

打开检查表，一行一行过。每行给出四种结论之一：

| 结论 | 含义 |
|---|---|
| **满足** | 设计符合原文，并且能指出具体的网、器件或图元。 |
| **不满足** | 设计与原文相反或超出限值，并且能指出具体的网、器件或图元，给出实测值。 |
| **证据不足** | 判断所需的资料没有。写明缺什么。 |
| **不适用** | 这一条的前提在本板不成立，例如不是 EV 器件、没用该接口、板子不需要兼容第二个器件。 |

这份指南里容易判错的地方：

- **区分要求、建议和典型值。** 检查表的“类型”一列标了每条是哪一种。去耦电容数量、电容到器件的距离、PS 接口的大多数偏差限值、示例叠层尺寸都是建议或典型值。设计用了别的值不能直接判“不满足”，照实写出数值并注明原文的说法。真正用“必须”“不得”的条目不多，例如 VCCAUX 与 VCCAUX_IO 共用内电层、VCC_PSDDR_PLL 的磁珠滤波、VCCINT_VCU 独立供电、PS-GTR 电源噪声 ≤ 10 mVpp、RFSoC 换层处的地过孔、MIPI 超过 4 英寸要开 CTLE、飞越式多点不得串联端接。
- **去耦表按“器件-封装”查，并且分清计数单位。** VCCINT、VCCAUX、VCCBRAM 是每个器件的数量，VCCO 是每个 bank 的数量，47 µF（PS 侧是 100 µF）可以每 4 个 bank 合用一只。表里不含收发器电源，也不含调节器自己的输出电容。
- **去耦数量建立在利用率假设上。** 原文允许用仿真证明更多或更少。板上比表少时，结论写“少于推荐数量，需核对 PDN 仿真”，不要直接判定。
- **VCCINT 最大电流表只有 UltraScale+ 和 MPSoC、RFSoC。** 前提是 100°C 结温、10 年。表里没有的器件-封装写“原文未给数值”。
- **PS 接口的偏差都含封装延时。** 只有 PCB 长度时结论是“证据不足”。把长度换成时间还需要叠层的传播速度，原文第 4 章没有给换算系数。
- **不要把一个接口的数字搬到另一个接口。** SD/SDIO 没有偏差数值，±100 ps 和 ±50 ps 属于 eMMC。NAND 模式 5 要的是故意的 400 ps 偏差。有几处限值原文漏印了单位，检查表里已标出。
- **PS-GTR 的阻抗有例外。** 一般是 100 Ω 差分，USB 3.0 是 90 Ω ±15 Ω。耦合电容一般 100 nF，PCIe 是 176–265 nF。
- **RFSoC 一章里的“间隔”多数指隔离度（dB）。** 表 3-7 是 S 参数目标，板上几何无法判定。以 H 为单位的尺寸要先有叠层。原文在缝合过孔间距、插入损耗、回波损耗上有前后不一致的数字，引用时写明用的是哪一页。
- **示例叠层和示例过孔尺寸是典型值。** 第 3 章的叠层样本、第 12 章的 12/22/40 mil 差分过孔、30 mil 平面切口、第 10 章的 0.9 英寸残桩都是在特定条件下的算例。
- **移植章节先核对前提。** VCCINT_IO 的接法在 FPGA 和 MPSoC 上不同，在标准速度等级和 -2L、-1L 上也不同。
- **本中文版有印刷不一致。** 表 1-16、1-18、1-20 的调节器“数量”与括号里的编号个数对不上，检查表照原页抄录并做了标记。遇到这类条目，结论里写“原文印刷不一致，需对照英文版”。

引用原文句子时用知识库取带页码和哈希的出处：

```powershell
python knowledge/kb.py search "VCC_PSDDR_PLL 从 PSAUX 取电要加什么滤波" --scope ultrascale-pcb --limit 1
python knowledge/kb.py search "QSPI 数据线对时钟的偏差" --scope ultrascale-pcb --limit 1
python knowledge/kb.py search "RFSoC 模拟对换层的地过孔" --scope ultrascale-pcb --limit 1
```

在 Harness 里对应 `kb_search({query, scope})` 和 `kb_show({id})`。核对表头和脚注时用 `kb_pdf_page` 回读本机导入的 PDF 物理页，或直接打开 `amd-ug583.pdf#page=N`。

## 第 4 步：回报

一行一条，按下面的格式。表中数字仅示意格式。

| 条目 | 原文内容（类型） | 设计实测 | 结论 | 出处 |
|---|---|---|---|---|
| pds 表 1-9 | XCZU7EV-FFVC1156 的 VCCINT 推荐 330 µF × 1、100 µF × 5、47 µF × 1、10 µF × 1（建议） | BOM：330 µF × 1、100 µF × 3、47 µF × 1、10 µF × 4 | 少于推荐数量，需核对 PDN 仿真 | 第 25 页 |
| pds L1 | VCC_PSDDR_PLL 由 VCC_PSAUX 供电时必须经 120 Ω @ 100 MHz 磁珠和 ≥ 10 µF 电容（要求） | FB3 = BLM18SG121TN1，C41 = 47 µF 0603 | 满足 | 第 26 页 |
| ps PS38 | QSPI 的 I/O[3:0]、SS 对 CLK 偏差 ±50 ps，含封装（建议） | PCB 长度差最大 180 mil，无封装延时和叠层 | 证据不足：缺 Vivado 封装延时和传播速度 | 第 179 页 |
| ps 表 4-2 注 1 | USB 3.0 差分 90 Ω ±15 Ω（要求） | 线宽 4.5 mil、间距 6 mil，无叠层参数 | 证据不足：缺介质厚度、Dk、铜厚 | 第 186 页 |
| other MG6 全章 | 器件间移植检查表 | 本板只装 XCZU7EV | 不适用 | 第 189–205 页 |

表格之后再写四段：

1. **不满足项与少于推荐值项**：每项指出网名、器件位号和位置。
2. **还缺的资料**：合并成一张清单，通常是叠层表、封装管脚延时、XPE 报告、PDN 或 S 参数仿真、数据手册。
3. **审查范围**：器件完整料号、PCB UUID、用到的接口、审了哪些章节。
4. **版本声明**：依据的是 UG583 v1.19（2020 年）简体中文版，数值需对照 AMD 当前修订版复核后才能签核。

## 出处

AMD/Xilinx UG583《UltraScale 架构 PCB 设计用户指南》，UG583 (v1.19)，2020 年 9 月 2 日，简体中文版，共 296 页，官方 PDF 的 SHA-256 为 `68ad50406415467b4b2c988958137bd8cbaa9855c3fc061f14583a2313bc6dc7`。[原文](https://docs.amd.com/r/zh-CN/ug583-ultrascale-pcb-design) · [知识库命令](../../../knowledge/README.md)
