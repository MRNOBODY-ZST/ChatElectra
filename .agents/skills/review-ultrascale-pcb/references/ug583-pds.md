# UG583《UltraScale 架构 PCB 设计用户指南》第 1 章 配电系统：逐条检查表

这是原文第 1 章的中文整理，供审原理图和 PCB 时逐条对照。数值和表号照原文，说明用自己的话写。

- 文档：《UltraScale 架构 PCB 设计用户指南》，UG583 (v1.19)，2020 年 9 月 2 日，官方简体中文版，共 296 页。本文件覆盖第 15–45 页。
- 原文：<https://docs.amd.com/r/zh-CN/ug583-ultrascale-pcb-design>
- 官方 PDF 的 SHA-256：`68ad50406415467b4b2c988958137bd8cbaa9855c3fc061f14583a2313bc6dc7`
- 版权归 Xilinx（现 AMD）。本文件只转述事实和数值，核对图表时请打开原页。原文首页注明：中英文版本如有歧义，以英文文本为准。

**适用对象**：只适用于原文各表点名的 **Kintex UltraScale、Virtex UltraScale、Kintex UltraScale+、Virtex UltraScale+、Zynq UltraScale+ MPSoC** 器件和封装。不能推广到 7 系列、Versal、Spartan/Artix UltraScale+ 或其他厂商的 FPGA。RFSoC 的去耦见 [ug583-rfsoc.md](ug583-rfsoc.md)。

**版本提醒**：本地副本是 v1.19（2020 年）。AMD 之后发布过更新的修订版，器件清单、电容数量和电流上限都可能改过。签核前必须对照当前修订版复核本文件里的每个数字。

**怎么读这张表**

- “页”是 PDF 的物理页码，可以直接用在 `amd-ug583.pdf#page=N`。
- “类型”一列区分四种说法：**要求**（原文用“必须”“不得”）、**建议**（“推荐”“建议”“应”）、**典型值**（示例、经验法则）、**说明**（背景或前提）。
- 去耦电容表给的是**推荐数量**，建立在一组利用率假设上。它们不是硬性下限，原文允许用仿真证明别的方案。
- GTH、GTY 收发器电源的去耦**不在**表 1-2 到表 1-9 里，原文让读者去看 UG576、UG578。

## 目录

| 章节 | 主题 | 页 |
|---|---|---|
| [1](#1-去耦电容数量的前提) | 去耦电容数量的前提、阶跃负载、目标阻抗 | 16–17 |
| [2](#2-kintex-ultrascale-和-virtex-ultrascale表-1-2表-1-3) | Kintex / Virtex UltraScale，表 1-2、表 1-3 | 18–20 |
| [3](#3-kintex-ultrascale-和-virtex-ultrascale表-1-4-到表-1-8) | Kintex / Virtex UltraScale+，表 1-4 到表 1-8 | 20–23 |
| [4](#4-zynq-ultrascale-mpsoc表-1-9表-1-10) | Zynq UltraScale+ MPSoC，表 1-9、表 1-10 | 23–26 |
| [5](#5-电容器规格与摆放距离表-1-11) | 电容器规格与摆放距离，表 1-11 | 26 |
| [6](#6-vcc_psddr_pll-电源) | VCC_PSDDR_PLL 电源 | 26–27 |
| [7](#7-vccint_vcu仅-mpsoc-ev-器件) | VCCINT_VCU（EV 器件），表 1-12 | 27–29 |
| [8](#8-收发器-pcb-布线) | 收发器 PCB 布线 | 29 |
| [9](#9-mpsoc-电源轨整合表-1-13-到表-1-20) | MPSoC 电源轨整合，表 1-13 到表 1-20 | 30–40 |
| [10](#10-vccint-最大电流表-1-21-到表-1-23) | VCCINT 最大电流，表 1-21 到表 1-23 | 40–45 |

知识库范围统一为 `ultrascale-pcb`。

## 1. 去耦电容数量的前提

第 16–17 页。

| 编号 | 内容 | 类型 | 页 | 板上取证 |
|---|---|---|---|---|
| D1 | 表中的电容数量假定电压调节器输出稳定，并且已满足调节器厂商的最低输出电容要求。调节器自己的输出电容不算在表内。 | 说明 | 16 | 原理图 + 调节器数据手册 |
| D2 | 推荐网络针对约 100 kHz 到 10–20 MHz 的频段优化。 | 说明 | 16 | 无 |
| D3 | 数量按高利用率给出：80% LUT 和寄存器（245 MHz，25% 翻转率）；80% 块 RAM 和 DSP（491 MHz，50% 翻转率）；50% MMCM 和 25% PLL（500 MHz）；25% I/O（SSTL 1.2/1.35，1200 MHz，40% 翻转率）；75% I/O（POD 1.2，1200 MHz DDR，40% 翻转率）。 | 说明 | 16 | 无 |
| D4 | 实际设计与上述假定有明显差异时，建议通过仿真确定电容数量，结果可能更多也可能更少。 | 建议 | 16 | 工程师提供 PDN 仿真 |
| D5 | 电压调节器的交流纹波加直流容差之和不应超过数据手册的工作范围。 | 建议（原文“应确保”） | 16 | 调节器设计资料；板上读不到 |
| D6 | 表中数量的算法前提：VCCINT 工作范围 3%，假定直流容差 1%，所以允许交流纹波 2%。 | 说明 | 16 | 无 |
| D7 | 目标阻抗（等式 1-1）：Ztarget = 电压轨电压 × (纹波百分比 / 100) ÷ 阶跃负载电流。电流用 XPE 估算。 | 说明 | 16–17 | 工程师提供 XPE 结果 |
| D8 | 高电流设计的经验法则：阶跃电流斜率约每安培 0.25 ns（即 4 A/ns）。开关事件的斜率预计在 1 ns 到 100 ns 或更长。 | 典型值 | 16 | 无 |
| D9 | VCCINT、VCCAUX、VCCBRAM 的电容数量是**每个器件**的数量；VCCO 的电容数量是**每个 I/O bank** 的数量。 | 说明 | 17 | 原理图按轨、按 bank 清点 |
| D10 | 表 1-2 到表 1-9 不含 GTH、GTY 收发器电源的去耦，见 UG576、UG578。 | 说明 | 17 | 无 |
| D11 | 原理图审查另有完整检查表 XTP344（UltraScale）和 XTP427（UltraScale+ 和 MPSoC），原文建议配合使用。 | 建议 | 17 | 无 |
| D12 | 本版的电容值和料号已更新为全陶瓷、X6S。旧版的表对已有设计仍有效，新设计推荐用本版的表。 | 说明 | 17 | BOM |

**表 1-1 计算电容需求时用的阶跃负载**（第 16 页）

| 电压轨 | 阶跃负载 (%) |
|---|---|
| VCCINT / VCCINT_IO | 25 |
| VCCBRAM | 40 |
| VCCAUX / VCCAUX_IO | 100 |
| VCCO (HP/HR) | 100 |

## 2. Kintex UltraScale 和 Virtex UltraScale（表 1-2、表 1-3）

表 1-2 在第 18–19 页，表 1-3 在第 19–20 页。两张表的列相同：

| 列组 | 子列 |
|---|---|
| VCCINT/VCCINT_IO（注 1） | 330 µF、100 µF、47 µF、10 µF |
| VCCBRAM | 47 µF、10 µF |
| VCCAUX/VCCAUX_IO（注 2） | 47 µF、10 µF |
| HRIO/HPIO（注 3），每个 bank | 47 µF、10 µF |

两张表共用的注释：

1. 假定 VCCINT/VCCINT_IO 共用一个内电层，或 VCCINT/VCCINT_IO/VCCBRAM 共用一个内电层。
2. VCCAUX 与 VCCAUX_IO 在 PCB 上**必须**共享同一个内电层（要求）。
3. 47 µF 电容可以每 4 个共享的 HRIO/HPIO bank 合用一只。

下面按原表的数值分组列出。数字顺序是：VCCINT 的 330/100/47/10 µF；VCCBRAM 的 47/10 µF；VCCAUX 的 47/10 µF；每个 bank 的 47/10 µF。逐行核对请打开原页。

**表 1-2 Kintex UltraScale**（第 18–19 页）

| 器件-封装 | VCCINT 330/100/47/10 | VCCBRAM 47/10 | VCCAUX 47/10 | 每 bank 47/10 |
|---|---|---|---|---|
| XCKU025-FFVA1156 | 1 / 4 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| XCKU035（FBVA676、SFVA784、FBVA900、FFVA1156） | 1 / 5 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| XCKU040（FBVA676、SFVA784、FBVA900、FFVA1156），XQKU040（RBA676、RFA1156） | 1 / 5 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| XCKU060（FFVA1156、FFVA1517），XQKU060-RFA1156 | 1 / 5 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| XCKU085（FLVA1517、FLVB1760） | 2 / 6 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| XCKU085-FLVF1924 | 2 / 6 / 1 / 1 | 1 / 1 | 1 / 2 | 1 / 1 |
| XCKU095（FFVA1156、FFVC1517、FFVB1760），XQKU095-RFA1156 | 1 / 5 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| XCKU095-FFVB2104 | 1 / 5 / 1 / 1 | 1 / 1 | 1 / 2 | 1 / 1 |
| XCKU115（FLVA1517、FLVD1517、FLVB1760、FLVD1924），XQKU115-RLD1517 | 2 / 7 / 2 / 2 | 1 / 1 | 1 / 1 | 1 / 1 |
| XCKU115（FLVF1924、FLVA2104、FLVB2104），XQKU115-RLF1924 | 2 / 7 / 2 / 2 | 1 / 1 | 1 / 2 | 1 / 1 |

**表 1-3 Virtex UltraScale**（第 19–20 页）

| 器件-封装 | VCCINT 330/100/47/10 | VCCBRAM 47/10 | VCCAUX 47/10 | 每 bank 47/10 |
|---|---|---|---|---|
| XCVU065-FFVC1517 | 1 / 5 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| XCVU080（FFVC1517、FFVD1517、FFVB1760） | 1 / 5 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| XCVU080（FFVA2104、FFVB2104） | 1 / 5 / 1 / 1 | 1 / 1 | 1 / 2 | 1 / 1 |
| XCVU095（FFVC1517、FFVD1517、FFVB1760、FFVC2104） | 1 / 5 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| XCVU095（FFVA2104、FFVB2104） | 1 / 5 / 1 / 1 | 1 / 1 | 1 / 2 | 1 / 1 |
| XCVU125（FLVD1517、FLVB1760） | 2 / 6 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| XCVU125（FLVA2104、FLVB2104、FLVC2104） | 2 / 6 / 1 / 1 | 1 / 1 | 1 / 2 | 1 / 1 |
| XCVU160（FLGB2104、FLGC2104） | 2 / 7 / 2 / 2 | 1 / 1 | 1 / 2 | 1 / 1 |
| XCVU190（FLGB2104、FLGC2104、FLGA2577） | 3 / 7 / 3 / 1 | 1 / 1 | 1 / 2 | 1 / 1 |
| XCVU440（FLGB2377、FLGA2892） | 5 / 11 / 7 / 17 | 1 / 2 | 2 / 4 | 1 / 1 |

## 3. Kintex UltraScale+ 和 Virtex UltraScale+（表 1-4 到表 1-8）

### 表 1-4、表 1-5（第 20–22 页）

列与上一节不同的地方：第二组是 **VCCBRAM/VCCINT_IO**，I/O 组是 **HDIO/HPIO**。

注释（两表相同，表 1-5 另有注 5–7）：

1. -3、-2、-1 速度等级：在 PCB 上把 VCCINT 与 VCCINT_IO 连在一起。
2. -2L、-1L 速度等级：在 PCB 上把 VCCBRAM 与 VCCINT_IO 连在一起。
3. VCCAUX 与 VCCAUX_IO 在 PCB 上**必须**共享同一个内电层（要求）。
4. 47 µF 电容可以每 4 个共享的 HDIO/HPIO bank 合用一只（表 1-5 的注 4 写的是每 4 个 HPIO bank）。
5. （表 1-5）XCVU19P 封装底部有底面电容 (LSC)，所以 PCB 上需要的 10 µF 电容比大小相近的其他器件少。
6. （表 1-5）“厚板”一行对应厚度约 ≥ 200 mil 的板。
7. （表 1-5）建议对 XCVU19P 做封边，准则见 UG575 的“散热规格”一章。

**表 1-4 Kintex UltraScale+**（第 20–21 页）

| 器件-封装 | VCCINT 330/100/47/10 | VCCBRAM 47/10 | VCCAUX 47/10 | 每 bank 47/10 |
|---|---|---|---|---|
| XCKU3P（SFVB784、FFVA676、FFVB676、FFVD900） | 1 / 4 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| XCKU5P（SFVB784、FFVA676、FFVB676、FFVD900），XQKU5P（SFRB784、FFRB676） | 1 / 5 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| XCKU9P-FFVE900 | 1 / 5 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| XCKU11P（FFVD900、FFVA1156、FFVE1517） | 1 / 5 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| XCKU13P-FFVE900 | 1 / 5 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| XCKU15P（FFVA1156、FFVE1517、FFVA1760、FFVE1760），XQKU15P（FFRA1156、FFRE1517） | 1 / 5 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |

**表 1-5 Virtex UltraScale+**（第 21–22 页）

| 器件-封装 | VCCINT 330/100/47/10 | VCCBRAM 47/10 | VCCAUX 47/10 | 每 bank 47/10 |
|---|---|---|---|---|
| XCVU3P-FFVC1517，XQVU3P-FFRC1517 | 1 / 5 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| XCVU5P（FLVA2104、FLVB2104、FLVC2104） | 2 / 6 / 1 / 1 | 1 / 1 | 2 / 2 | 1 / 1 |
| XCVU7P（FLVA2104、FLVB2104、FLVC2104），XQVU7P（FLRA2104、FLRB2104） | 2 / 7 / 2 / 2 | 1 / 1 | 2 / 2 | 1 / 1 |
| XCVU9P（FLGA2104、FLGB2104、FLGC2104、FSGD2104、FLGA2577） | 3 / 8 / 3 / 4 | 1 / 2 | 2 / 2 | 1 / 1 |
| XCVU11P（FLGF1924、FLGB2104、FLGC2104、FSGD2104、FLGA2577），XQVU11P-FLRC2104 | 4 / 9 / 4 / 8 | 1 / 2 | 1 / 2 | 1 / 1 |
| XCVU13P（FHGA2104、FHGB2104、FHGC2104、FIGD2104、FLGA2577、FSGA2577） | 5 / 11 / 6 / 16 | 1 / 2 | 2 / 2 | 1 / 1 |
| XCVU19P（FSVA3824、FSVB3824），注 5 | 5 / 11 / 26 / 14 | 2 / 3 | 3 / 5 | 1 / 1 |
| XCVU19P（FSVA3824、FSVB3824）厚板，注 6、7 | 5 / 11 / 40 / 40 | 4 / 4 | 6 / 6 | 1 / 2 |
| XCVU23P-VSVA1365 | 2 / 6 / 1 / 1 | 1 / 1 | 2 / 2 | 1 / 1 |

### 表 1-6 支持 58G 的 Virtex UltraScale+（第 22 页）

第一组是“VCCINT 或 VCCINT/VCCBRAM/VCCINT_IO/VCCINT_GT”，第二组是“VCCBRAM/VCCINT_IO/VCCINT_GT”，I/O 组只有 HPIO。

| 器件-封装 | 第一组 330/100/47/10 | 第二组 47/10 | VCCAUX 47/10 | 每 HPIO bank 47/10 |
|---|---|---|---|---|
| XCVU27P-FIGD2104 | 3 / 9 / 4 / 8 | 1 / 2 | 1 / 2 | 1 / 1 |
| XCVU27P-FSGA2577 | 3 / 9 / 4 / 8 | 1 / 2 | 1 / 2 | 1 / 1 |
| XCVU29P-FIGD2104 | 4 / 10 / 6 / 15 | 1 / 2 | 2 / 2 | 1 / 1 |
| XCVU29P-FSGA2577 | 4 / 10 / 6 / 15 | 1 / 2 | 2 / 2 | 1 / 1 |

注释：非 -2LE 器件把 VCCINT、VCCBRAM、VCCINT_IO、VCCINT_GT 合到 PCB 的同一个内电层（注 1）。-2LE 器件 VCCINT 独立，VCCBRAM、VCCINT_IO、VCCINT_GT 合到同一个内电层（注 2）。VCCAUX 与 VCCAUX_IO 必须共享同一个内电层（注 3）。47 µF 可以每 4 个共享 HPIO bank 合用一只（注 4）。VU27P、VU29P 的移植要点见 [ug583-other.md](ug583-other.md) 的第 9 章部分。

### 表 1-7 HBM 器件（第 22–23 页）

第一组是“VCCINT 或 VCCINT/VCCBRAM/VCCINT_IO”，第二组是“VCCBRAM/VCCINT_IO”。

| 器件-封装 | 第一组 330/100/47/10 | 第二组 47/10 | VCCAUX 47/10 | 每 HPIO bank 47/10 |
|---|---|---|---|---|
| XCVU31P-FSVH1924 | 1 / 5 / 1 / 1 | 1 / 2 | 1 / 1 | 1 / 1 |
| XCVU33P-FSVH2104 | 1 / 5 / 1 / 1 | 1 / 2 | 1 / 1 | 1 / 1 |
| XCVU35P-FSVH2104 | 2 / 7 / 2 / 2 | 1 / 2 | 1 / 1 | 1 / 1 |
| XCVU35P-FSVH2892 | 2 / 7 / 2 / 2 | 1 / 2 | 1 / 1 | 1 / 1 |
| XCVU37P-FSVH2892 | 3 / 9 / 4 / 8 | 1 / 2 | 2 / 2 | 1 / 1 |
| XCVU45P-FSVH2104 | 2 / 7 / 2 / 2 | 1 / 2 | 1 / 1 | 1 / 1 |
| XCVU45P-FSVH2892 | 2 / 7 / 2 / 2 | 1 / 2 | 1 / 1 | 1 / 1 |
| XCVU47P-FSVH2892 | 3 / 9 / 4 / 8 | 1 / 2 | 2 / 2 | 1 / 1 |

注释：VCCINT 可以独立，也可以与 VCCBRAM、VCCINT_IO 合到同一个内电层（注 1）。VCCAUX 与 VCCAUX_IO 必须共享同一个内电层（注 2）。47 µF 可以每 4 个共享 HPIO bank 合用一只（注 3）。

### 表 1-8 HBM 电源轨（第 23 页）

适用于 VU31P、VU33P、VU35P、VU37P、VU45P、VU47P。

| 电源轨 | 100 µF | 47 µF | 10 µF |
|---|---|---|---|
| VCC_HBM | 1 | 1 | 2 |
| VCC_IO_HBM | 1 | 1 | 1 |
| VCCAUX_HBM | 表中无此列 | 1 | 1 |

注释：这些数量按**每个 HBM 堆栈**计（注 1）。阶跃负载假设：VCC_HBM 约每堆栈 1 A，VCC_IO_HBM 约每堆栈 2 A（注 2）。

## 4. Zynq UltraScale+ MPSoC（表 1-9、表 1-10）

### 表 1-9 PL 侧去耦（第 23–25 页）

列组：VCCINT/VCCINT_IO（注 1）330/100/47/10 µF；VCCBRAM/VCCINT_IO（注 2）47/10 µF；VCCAUX/VCCAUX_IO（注 3）47/10 µF；HDIO/HPIO（注 4）每个 bank 47/10 µF。注 1–4 与表 1-4 相同。

| 器件-封装 | VCCINT 330/100/47/10 | VCCBRAM 47/10 | VCCAUX 47/10 | 每 bank 47/10 |
|---|---|---|---|---|
| **CG**：XCZU2CG、XCZU3CG（SBVA484、SFVA625、SFVC784），XCZU4CG、XCZU5CG（SFVC784、FBVB900） | 1 / 4 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| **CG**：XCZU6CG（FFVC900、FFVB1156），XCZU7CG（FBVB900、FFVC1156、FFVF1517），XCZU9CG（FFVC900、FFVB1156） | 1 / 5 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| **EG**：XCZU2EG、XCZU3EG（SBVA484、SFVA625、SFVC784），XQZU3EG（SFRA484、SFRC784），XCZU4EG、XCZU5EG（SFVC784、FBVB900） | 1 / 4 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| **EG**：XCZU6EG、XCZU7EG、XCZU9EG、XCZU11EG、XCZU15EG、XCZU17EG 的全部列出封装，XCZU19EG（FFVB1517、FFVC1760、FFVD1760）及对应 XQ 型号 | 1 / 5 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| **EG**：XCZU19EG-FFVE1924 | 1 / 5 / 1 / 1 | 1 / 1 | 1 / 2 | 1 / 1 |
| **EV**：XCZU4EV、XCZU5EV（SFVC784、FBVB900），XQZU5EV（SFRC784、FFRB900） | 1 / 4 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| **EV**：XCZU7EV（FBVB900、FFVC1156、FFVF1517），XQZU7EV（FFRB900、FFRC1156） | 1 / 5 / 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| **RFSoC** | 表内不列，见原文第 3 章 | | | |

### 表 1-10 PS 侧去耦（第 26 页）

| 电源轨 | 100 µF | 10 µF |
|---|---|---|
| VCC_PSINTFP | 1 | 1 |
| VCC_PSINTLP | 1 | 1 |
| VCC_PSAUX | 1 | 1 |
| VCC_PSPLL | 1 | 1 |
| VCC_PSINTFP_DDR | 1 | 1 |
| VCCO_PSIOx（每个，注 1） | 1 | 1 |
| VCC_PSBATT | 表中无此列 | 1 |
| VCCO_PSDDR | 1 | 1 |

注释：100 µF 可以每 4 个共享的 VCCO_PSIO bank 合用一只（注 1）。PS_MGTRAVCC、PS_MGTRAVTT 各用 1 只 10 µF，细节见 [ug583-ps-interfaces.md](ug583-ps-interfaces.md)（注 2）。

## 5. 电容器规格与摆放距离（表 1-11）

第 26 页。原文说这些规格是推导去耦表时用的，可以换用其他器件，但要用仿真确认适用。

**表 1-11 推荐的 PCB 电容器规格和布局**

| 额定值 (µF) | 封装 | 温度特性 | 厂商 | 料号 | 距 FPGA/MPSoC 的理想位置（注 1） |
|---|---|---|---|---|---|
| 330 | 1210 | X6S | Murata | GRM32EC80E337ME05 | 1–4 英寸 |
| 100 | 0805 | X6S | Murata | GRM21BC80G107ME15 | 0.5–3 英寸 |
| 47 | 0603 | X6S | Murata | GRM188C80E476ME05 | 0.5–2 英寸 |
| 10 | 0402 | X6S | Murata | GRM155C80J106ME11D | 0–1 英寸（注 2） |

| 编号 | 内容 | 类型 | 页 | 板上取证 |
|---|---|---|---|---|
| C1 | 理想位置的目的是减小电容到 FPGA/MPSoC 的扩散电感（注 1）。表中距离是“理想布局”，不是硬上限。 | 建议 | 26 | `inspectBoard` 读电容与 FPGA 的中心坐标，换算成英寸（1 英寸 = 1000 mil） |
| C2 | 建议把 0402 电容直接放在板背面、FPGA 占位区的正下方（注 2）。 | 建议 | 26 | `inspectBoard` 读 0402 电容所在面和坐标，与 FPGA 外框比较 |
| C3 | 用替代料时，用仿真确认适用性。 | 建议 | 26 | BOM + 工程师提供仿真 |

## 6. VCC_PSDDR_PLL 电源

第 26–27 页。VCC_PSDDR_PLL 是 1.8 V 额定电源，给 PS DDR 控制器的 PLL 供电。可以单独供电，也可以由 VCC_PSAUX 供电。

| 编号 | 内容 | 类型 | 页 | 板上取证 |
|---|---|---|---|---|
| L1 | 由 VCC_PSAUX 供电时，**必须**经过一只 120 Ω @ 100 MHz、0603 的铁氧体磁珠，和一只不低于 10 µF、0603 的去耦电容滤波。 | 要求 | 26 | 原理图 + BOM |
| L2 | 两种供电方式下，都**必须**在 VCC_PSDDR_PLL 的 BGA 过孔附近放一只 1.0 µF 0201 或 10 µF 0402 电容。原文未给“附近”的距离数值。 | 要求 | 26 | BOM；`inspectNet` 读该网的过孔与电容焊盘位置 |
| L3 | 0603 电容到 VCC_PSDDR_PLL BGA 球的推荐连接是小平面：最小宽度 80 mil (2 mm)，长度小于 3,000 mil (76 mm)。 | 建议 | 26 | `inspectRegion` 取该网的铺铜轮廓，量最窄处和长度 |
| L4 | 不能用小平面时，**必须**用最大阻抗 40 Ω、长度小于 2,000 mil (50.8 mm) 的走线。 | 要求（仅在不用小平面时） | 26 | `inspectNet` 读线长和线宽；40 Ω 要叠层表和场求解，只有线宽时证据不足 |
| L5 | 0201 或 0402 电容应尽量靠近 FPGA，走线尽量短。原文未给数值。 | 建议 | 26 | `inspectNet` |
| L6 | 推荐料：磁珠 Murata BLM18SG121TN1；“10 µF（或更大）”电容 Murata GRM188C80E476ME05；“1.0 µF 0201 或 10 µF 0402”电容 Murata GRM155C80J106ME11D。料号照原文抄录。 | 典型值 | 27 | BOM |

图 1-1（电路）和图 1-2（布局示例）在第 27 页，本文件未转录。

## 7. VCCINT_VCU（仅 MPSoC EV 器件）

第 27–29 页。VCCINT_VCU 是 0.90 V 电源轨，给 EV 器件里的视频编解码单元 (VCU) 供电。

| 编号 | 内容 | 类型 | 页 | 板上取证 |
|---|---|---|---|---|
| V1 | VCCINT_VCU **必须**由独立电源轨供电，**不得**与任何其他电源轨合并。 | 要求 | 27 | 原理图；`inspectNet` 确认该网不与其他电源网相连 |
| V2 | 不使用 VCU 时，VCCINT_VCU 管脚**可以**接地以减少漏电。 | 说明（允许的做法） | 27 | 原理图 |
| V3 | 使用 VCU 时，VCCINT_VCU 需要表 1-12 的去耦电容。 | 要求（表题为“去耦电容要求”） | 28 | BOM + `inspectBoard` 读位置 |
| V4 | 内电层或小平面最窄处的宽度应能承载最高 3 A，过孔和其他禁区造成的减宽要算进去。 | 建议（原文“应”） | 28 | `inspectRegion` 取该网铺铜；载流能力需铜厚，来自叠层表 |
| V5 | 建议内电层宽度：BGA 区域外 500–800 mil，BGA 下方 400 mil，再向 VCCINT_VCU 管脚逐渐收窄。过孔或禁区特别多时可能要画得更宽，以保留至少 3 A 的能力（脚注 1）。 | 建议 | 28 | `inspectRegion` 量铺铜宽度 |
| V6 | 建议在 VCCINT_VCU 所在层的正上方或正下方放地层。 | 建议 | 28 | `inspectBoard` 的层清单 + 叠层表 |

**表 1-12 VCCINT_VCU 去耦电容要求**（第 28 页）

| 电容 | 数量 | 位置 | 料号 |
|---|---|---|---|
| 10 µF 0402 | 3 | BGA 下方 | Murata GRM155C80J106ME11D |
| 47 µF 0603 | 5 | 1 只在 BGA 附近，4 只在 BGA 与调节器之间 | Murata GRM188C80E476ME05 |
| 100 µF 0805 | 1 | BGA 与调节器之间 | Murata GRM21BC80G107ME15 |
| 330 µF 1210 | 2 | BGA 附近 | Murata GRM32EC80E337ME05 |
| 470 µF D 壳 | 3 | 1 只在调节器附近，2 只在 BGA 与调节器之间 | Panasonic EEFGX0D471R |

图 1-3（内电层布局示例）在第 29 页，本文件未转录。

## 8. 收发器 PCB 布线

第 29 页。原文在这里只有一句话：GTH 见 UG576，GTY 见 UG578。本指南第 1 章不给收发器布线数值。PS-GTR 的布线见 [ug583-ps-interfaces.md](ug583-ps-interfaces.md)，高速过渡结构见 [ug583-other.md](ug583-other.md)。

## 9. MPSoC 电源轨整合（表 1-13 到表 1-20）

第 30–40 页。这一节讲哪些电源轨可以合用一个调节器。所有整合方案的前提是**已满足各电源的去耦和滤波要求**。上电顺序不在本指南里，表中“顺序”一列指向数据手册 DS925。

| 编号 | 内容 | 类型 | 页 | 板上取证 |
|---|---|---|---|---|
| G1 | MPSoC 有 4 个可单独隔离的功耗域：低功耗域 LPD、全功耗域 FPD、PL 功耗域 PLPD、电池功耗域 BPD。 | 说明 | 30 | 无 |
| G2 | 原文把应用分成 4 个用例：始终开启成本优化（-1、-2）；始终开启功耗/效率优化（-1L、-2L）；始终开启 PL 性能优化（-3）；全功耗管理灵活性（全部器件和速度等级）。 | 说明 | 30 | 工程师说明用例和速度等级 |
| G3 | -1L、-2L 器件可以让 VCCINT 运行在 0.72 V，这时 VCCINT 需要单独一个调节器。 | 说明 | 34 | 原理图 |
| G4 | -3 器件的所有核电压轨（VCCINT、VCCINT_VCU、VCCBRAM、VCCINT_IO、VCC_PSINTLP、VCC_PSINTFP、VCC_PSINTFP_DDR）都以额定 0.9 V 运行。 | 说明 | 36 | 原理图 |
| G5 | 要让某个功耗域不用时功耗降到零，该域的电源轨**必须**用独立调节器或负载开关隔离。 | 要求（仅全功耗管理用例） | 38 | 原理图 |
| G6 | 给 PS 或 PL 的 DDR 存储器提供端接电压和基准电压，通常还要额外的调节器。 | 说明 | 32 | 原理图 |
| G7 | 合并电源轨时要确保所有容限都满足（表 1-13 注 3）。 | 要求 | 31 | 调节器设计资料 |
| G8 | VCC_PSADC、VCCADC 并入其他轨的前提是按 UG580 滤波；VCC_PSDDR_PLL 并入 VCC_PSAUX 的前提是按[第 6 节](#6-vcc_psddr_pll-电源)滤波。 | 要求（作为整合的前提） | 31、34、36、38 | 原理图 |

**表 1-13 始终开启、成本优化（-1 和 -2 器件）**（第 31 页）。最少 5 个调节器。

| 调节器 | 是否必需 | 可合并的电源轨 |
|---|---|---|
| 1 | 必需 | VCCINT、VCC_PSINTFP、VCC_PSINTLP、VCC_PSINTFP_DDR、VCCINT_IO、VCCBRAM |
| 2 | 必需 | VCC_PSAUX、VCC_PSADC（注 1）、VCC_PSDDR_PLL（注 2）、VCCAUX、VCCAUX_IO、VCCADC（注 1） |
| 3 | 必需 | VCC_PSPLL、VMGTAVTT (GTH)、VMGTAVTT (GTY) |
| 4 | 必需 | VCCO_PSDDR |
| 5 | 必需 | VCCO_PSIO[0:3]，假定所有 PS I/O 用同一电压 |
| 9 | EV -1、-2 必需 | VCCINT_VCU |
| 6 | 用户定义 | VPS_MGTRAVCC |
| 7 | 用户定义 | VPS_MGTRAVTT、VMGTVCCAUX (GTH)、VMGTVCCAUX (GTY) |
| 8 | 用户定义 | VMGTAVCC (GTH)、VMGTAVCC (GTY) |
| 10 | 用户定义 | 可选的 PL 和 PS I/O 电压 |

图 1-4 标注的电压：VCCINT 0.85 V，VCCAUX/VCCAUX_IO/VCCADC 1.8 V，VCCINT_VCU 0.9 V，VCCBRAM/VCCINT_IO 0.85 V，PS 核电压 0.85 V，VCC_PSAUX/PSADC/PSDDR_PLL 1.8 V，VCC_PSPLL 1.2 V，VCCO_PSIO 1.8–3.3 V，VCCO_PSDDR 1.1–1.5 V，VPS_MGTRAVCC 0.85 V，VPS_MGTRAVTT 1.8 V，VMGTAVCC 0.9 V，VMGTAVCCAUX 1.8 V，VMGTAVTT 1.2 V，VCCO (HDIO) 1.2–3.3 V，VCCO (HPIO) 1–1.8 V，VREFP（可选）1.25 V。这些是图上的标注，额定值和容限以 DS925 为准。

**表 1-14 成本优化场景的调节器数量**（第 32 页）

| 配置 | 器件（速度等级） | 调节器数量（编号） |
|---|---|---|
| PS 和 PL DDR、1.8 V I/O、2.5 V 或 3.3 V I/O，无 MGT | CG、EG（-1、-2） | 5（1、2、3、4、5） |
| 同上 | EV（-1、-2） | 6（1、2、3、4、5、9） |
| PS 和 PL DDR、1.8 V I/O、2.5 V 或 3.3 V I/O、PS MGT | CG、EG（-1、-2） | 7（1–7） |
| 同上 | EV（-1、-2） | 8（1–7、9） |
| PS DDR、1.8 V I/O、3.3 V I/O、PS MGT 和 PL MGT | CG、EG（-1、-2） | 8（1–8） |
| 同上 | EV（-1、-2） | 9（1–9） |

**表 1-15 始终开启、功耗/效率优化（-1L 和 -2L 器件）**（第 34 页）。最少 6 个调节器。

| 调节器 | 是否必需 | 可合并的电源轨 |
|---|---|---|
| 1 | 必需 | VCCINT |
| 2 | 必需 | VCC_PSINTFP、VCC_PSINTLP、VCC_PSINTFP_DDR、VCCINT_IO、VCCBRAM |
| 3 | 必需 | VCC_PSAUX、VCC_PSADC、VCC_PSDDR_PLL、VCCAUX、VCCAUX_IO、VCCADC |
| 4 | 必需 | VCC_PSPLL、VMGTAVTT (GTH)、VMGTAVTT (GTY) |
| 5 | 必需 | VCCO_PSDDR |
| 6 | 必需 | VCCO_PSIO[0:3]，假定同一电压 |
| 10 | EV 器件必需 | VCCINT_VCU |
| 7 | 用户定义 | VPS_MGTRAVCC |
| 8 | 用户定义 | VPS_MGTRAVTT、VMGTVCCAUX (GTH)、VMGTVCCAUX (GTY) |
| 9 | 用户定义 | VMGTAVCC (GTH)、VMGTAVCC (GTY) |
| 11 | 用户定义 | 可选的 PL 和 PS I/O 电压 |

**表 1-16**（第 35 页）、**表 1-18**（第 37 页）、**表 1-20**（第 39–40 页）给出各配置的调节器数量。**本中文版这三张表里有多行“数量”与括号内列出的编号个数对不上**，例如表 1-16 第一行印的是“10（1、2、3、4、5、6 和 7）”，表 1-18 第三行印的是“9（1、2、3、4、5、6 和 7）”，表 1-20 第三行印的是“15（1–10）”。下表照原页抄录，使用前请对照英文原版。

表 1-16（-1L、-2L 器件）：

| 配置 | 原页所印 |
|---|---|
| PS 和 PL DDR、1.8 V I/O 和 2.5 V 或 3.3 V I/O，无 MGT | 10（1、2、3、4、5、6 和 7） |
| PS 和 PL DDR、1.8 V I/O、2.5 V I/O 和 3.3 V I/O，无 MGT | 8（1、2、3、4、5、6、10 和 11） |
| PS 和 PL DDR、1.8 V I/O、2.5 V 或 3.3 V I/O 和 PS MGT | 10（1、2、3、4、5、6、7、8 和 9） |
| PS DDR、1.8 V I/O、3.3 V I/O、PS MGT 和 PL MGT | 10（1–10） |

**表 1-17 始终开启、PL 性能优化（-3 器件）**（第 36 页）。非 EV 器件最少 5 个调节器，EV 器件最少 6 个。

| 调节器 | 是否必需 | 可合并的电源轨 |
|---|---|---|
| 1 | 必需 | VCCINT、VCC_PSINTFP、VCC_PSINTLP、VCC_PSINTFP_DDR、VCCINT_IO、VCCBRAM |
| 2 | 必需 | VCC_PSAUX、VCC_PSADC、VCC_PSDDR_PLL、VCCAUX、VCCAUX_IO、VCCADC |
| 3 | 必需 | VCC_PSPLL、VMGTAVTT (GTH)、VMGTAVTT (GTY) |
| 4 | 必需 | VCCO_PSDDR |
| 5 | 必需 | VCCO_PSIO[0:3]，假定同一电压 |
| 10 | 必需（如使用 VCU） | VCCINT_VCU |
| 6 | 用户定义 | VPS_MGTRAVTT、VMGTVCCAUX (GTH)、VMGTVCCAUX (GTY) |
| 7 | 用户定义 | VMGTAVCC (GTH)、VMGTAVCC (GTY) |
| 8 | 用户定义 | 其他 PL 和 PS I/O 电压 |
| 9 | 用户定义 | VPS_MGTRAVCC |

表 1-18（-3 器件），注 1：使用 VCCINT_VCU 时每个场景再加调节器 10。

| 配置 | 原页所印 |
|---|---|
| PS 和 PL DDR、1.8 V I/O 和 2.5 V 或 3.3 V I/O，无 MGT | 5（1、2、3、4 和 5） |
| PS 和 PL DDR、1.8 V I/O、2.5 V I/O 和 3.3 V I/O，无 MGT | 6（1、2、3、4、5 和 8） |
| PS 和 PL DDR、1.8 V I/O、2.5 V 或 3.3 V I/O 和 PS MGT | 9（1、2、3、4、5、6 和 7） |
| PS DDR、1.8 V I/O、3.3 V I/O、PS MGT 和 PL MGT | 8（1、2、3、4、5、6、7 和 9） |

**表 1-19 全功耗管理灵活性**（第 38 页）。最少 9 个调节器；也可以把调节器和负载开关组合使用来减少调节器总数。

| 调节器 | 是否必需 | 可合并的电源轨 |
|---|---|---|
| 1 | 必需 | VCC_PSINTLP |
| 2 | 必需 | VCC_PSAUX、VCC_PSADC（注 1） |
| 3 | 必需 | VCC_PSPLL |
| 4 | 必需 | VCCO_PSIO[0:3]，假定同一电压 |
| 5 | 必需 | VCC_PSINTFP、VCC_PSINTFP_DDR |
| 6 | 必需 | VCC_PSDDR_PLL |
| 7 | 必需 | VCCO_PSDDR |
| 8 | 必需 | VCCINT（注 2）、VCCBRAM、VCCINT_IO |
| 9 | 必需 | VCCAUX、VCCAUX_IO、VCCADC（注 1） |
| 15 | EV 器件必需 | VCCINT_VCU |
| 10 | 用户定义 | VPS_MGTRAVCC |
| 11 | 用户定义 | VPS_MGTRAVTT |
| 12 | 用户定义 | VMGTAVTT (GTH)、VMGTAVTT (GTY) |
| 13 | 用户定义 | VMGTAVCC (GTH)、VMGTAVCC (GTY) |
| 14 | 用户定义 | VMGTVCCAUX (GTH)、VMGTVCCAUX (GTY) |
| 16 | 用户定义 | 可选的 PL 和 PS I/O 电压 |

注 2：-2LI 或 -2LE 器件让 VCCINT 运行在 0.72 V 时，需要额外的调节器。

表 1-20（第 39–40 页）共 19 行，按“配置 × 器件（速度等级）”给调节器数量。所有配置都以“全功耗域控制、PS DDR、1.8 V PL I/O、1.8/2.5/3.3 V PS I/O”为基础。下面照原页抄录。

| 配置的差别 | 器件（速度等级） | 原页所印 |
|---|---|---|
| VCCINT = 0.85，无 MGT | CG、EG（-1、-2） | 9（1–9） |
| VCCINT = 0.9 V，无 MGT | EG (-3) | 9（1–9） |
| VCCINT = 0.9 V，无 MGT | EV (-3) | 15（1–10） |
| VCCINT = 0.85 V，无 MGT | CG、EG（-1、-2） | 16（1–10） |
| VCCINT = 0.9 V，无 MGT | EG (-3) | 16（1–10） |
| VCCINT = 0.9 V，无 MGT | EV (-3) | 11（1–9、15 和 16） |
| VCCINT = 0.85 V，无 MGT | EV（-1、-2） | 11（1–9、15 和 16） |
| VCCINT = 0.72 V/可编程，无 MGT | CG、EG（-1L、-2L） | 11（1–9、16 和 17） |
| VCCINT = 0.72 V/可编程，加 DDR/2.5/3.3 V PL I/O，无 MGT | EV（-1L、-2L） | 12（1–9、15、16 和 17） |
| VCCINT = 0.85 V，PL MGT 和 PS MGT | CG、EG（-1、-2） | 14（1–14） |
| VCCINT = 0.9 V，PL MGT 和 PS MGT | EG (-3) | 14（1–14） |
| VCCINT = 0.9 V，PL MGT 和 PS MGT | EV (-3) | 15（1–15） |
| VCCINT = 0.85 V，PL MGT 和 PS MGT | EV（-1、-2） | 15（1–15） |
| VCCINT = 0.85 V，加 DDR/2.5/3.3 V PL I/O，PL MGT 和 PS MGT | CG、EG（-1、-2） | 16（1–15） |
| VCCINT = 0.9 V，加 DDR/2.5/3.3 V PL I/O，PL MGT 和 PS MGT | EG (-3) | 16（1–15） |
| VCCINT = 0.9 V，加 DDR/2.5/3.3 V PL I/O，PL MGT 和 PS MGT | EV (-3) | 16（1–16） |
| VCCINT = 0.85 V，加 DDR/2.5/3.3 V PL I/O，PL MGT 和 PS MGT | EV（-1、-2） | 16（1–16） |
| VCCINT = 0.72/可编程，加 DDR/2.5/3.3 V PL I/O，PL MGT 和 PS MGT | CG、EG（-1L、-2L） | 16（1–16） |
| VCCINT = 0.72/可编程，加 DDR/2.5/3.3 V PL I/O，PL MGT 和 PS MGT | EV（-1L、-2L） | 17（1–17） |

第 39 页正文另外说明：用 -1LI 或 -2L 器件并要求 VCCINT 运行在 0.72 V 时，需要一个额外的调节器；用 EV 器件时，VCCINT_VCU 需要一个额外的调节器。

## 10. VCCINT 最大电流（表 1-21 到表 1-23）

第 40–45 页。

| 编号 | 内容 | 类型 | 页 | 板上取证 |
|---|---|---|---|---|
| I1 | 大型 Virtex UltraScale+ 设计在超高速应用中，可能因电迁移效应超出**封装**的额定最大电流。 | 说明 | 40 | 无 |
| I2 | 表 1-21 到表 1-23 给出 VCCINT 电源轨在**恒定 100°C 结温、保证 10 年可靠运行**的前提下可持续的最大电流。原文称之为“指南”。 | 建议（上限指南） | 41 | 工程师提供 XPE 估算的 VCCINT 电流，与表中该器件-封装的值比较 |

审查方法：从 XPE 报告取 VCCINT 电流，在下表找到**完全相同的器件和封装**，比较。表里没有的器件-封装（包括全部 Kintex/Virtex UltraScale 非“+”器件）写“原文未给数值”。

**表 1-21 Kintex UltraScale+ 的 VCCINT 最大电流 (A)**（第 41 页）

| 器件-封装 | A | 器件-封装 | A | 器件-封装 | A |
|---|---|---|---|---|---|
| XCKU3P-SFVB784 | 57 | XCKU5P-FFVB676 | 52 | XCKU13P-FFVE900 | 115 |
| XCKU3P-FFVA676 | 43 | XQKU5P-FFRB676 | 43 | XCKU15P-FFVA1156 | 50 |
| XCKU3P-FFVB676 | 52 | XCKU5P-FFVD900 | 107 | XQKU15P-FFRA1156 | 50 |
| XCKU3P-FFVD900 | 107 | XCKU9P-FFVE900 | 114 | XCKU15P-FFVE1517 | 73 |
| XCKU5P-SFVB784 | 57 | XCKU11P-FFVD900 | 64 | XQKU15P-FFRE1517 | 73 |
| XQKU5P-FFRB784 | 57 | XCKU11P-FFVA1156 | 41 | XCKU15P-FFVA1760 | 77 |
| XCKU5P-FFVA676 | 43 | XCKU11P-FFVE1517 | 60 | XCKU15P-FFVE1760 | 76 |

**表 1-22 Virtex UltraScale+ 的 VCCINT 最大电流 (A)**（第 41–42 页）

| 器件-封装 | A | 器件-封装 | A | 器件-封装 | A |
|---|---|---|---|---|---|
| XCVU3P-FFVC1517 | 40 | XCVU9P-FSGD2104 | 217 | XCVU19P-FSVA3824 | 275 |
| XQVU3P-FFRC1517 | 40 | XCVU9P-FLGA2577 | 174 | XCVU19P-FSVB3824 | 314 |
| XCVU5P-FLVA2104 | 120 | XCVU11P-FLGF1924 | 102 | XCVU23P-VSVA1365 | 130 |
| XCVU5P-FLVB2104 | 93 | XCVU11P-FLGB2104 | 118 | XCVU27P-FIGD2104 | 192 |
| XCVU5P-FLVC2104 | 126 | XCVU11P-FLGC2104 | 141 | XCVU27P-FSGA2577 | 158 |
| XCVU7P-FLVA2104 | 120 | XQVU11P-FLRC2104 | 141 | XCVU29P-FIGD2104 | 192 |
| XQVU7P-FLRA2104 | 120 | XCVU11P-FSGD2104 | 200 | XCVU29P-FSGA2577 | 158 |
| XCVU7P-FLVB2104 | 93 | XCVU11P-FLGA2577 | 163 | XCVU31P-FSVH1924 | 68 |
| XQVU7P-FLRB2104 | 93 | XCVU13P-FHGA2104 | 94 | XCVU33P-FSVH2104 | 68 |
| XCVU7P-FLVC2104 | 126 | XCVU13P-FHGB2104 | 114 | XCVU35P-FSVH2104 | 135 |
| XCVU9P-FLGA2104 | 99 | XCVU13P-FHGC2104 | 129 | XCVU35P-FSVH2892 | 135 |
| XCVU9P-FLGB2104 | 93 | XCVU13P-FIGD2104 | 200 | XCVU37P-FSVH2892 | 200 |
| XCVU9P-FLGC2104 | 137 | XCVU13P-FLGA2577 | 162 | XCVU45P-FSVH2104 | 135 |
| | | XCVU13P-FSGA2577 | 158 | XCVU45P-FSVH2892 | 135 |
| | | | | XCVU47P-FSVH2892 | 200 |

**表 1-23 Zynq UltraScale+ MPSoC 的 VCCINT 最大电流 (A)**（第 43–45 页）。同一封装下 CG、EG、EV 的值相同时合并成一行。

| 封装 | 器件 | A |
|---|---|---|
| SBVA484 / SFRA484 | XCZU2CG、XCZU3CG、XCZU2EG、XCZU3EG、XQZU3EG | 9 |
| SFVA625 | XCZU2CG、XCZU3CG、XCZU2EG、XCZU3EG | 10 |
| SFVC784 / SFRC784 | XCZU2CG、XCZU3CG、XCZU2EG、XCZU3EG、XQZU3EG | 7 |
| SFVC784 | XCZU4CG、XCZU4EG、XCZU4EV | 11 |
| SFVC784 / SFRC784 | XCZU5CG、XCZU5EG、XCZU5EV、XQZU5EV | 14 |
| FBVB900 / FFRB900 | XCZU4CG、XCZU5CG、XCZU4EG、XCZU5EG、XCZU4EV、XCZU5EV、XQZU5EV | 52 |
| FBVB900 / FFRB900 | XCZU7CG、XCZU7EG、XCZU7EV、XQZU7EV | 43 |
| FFVC900 / FFRC900 | XCZU6CG、XCZU9CG、XCZU6EG、XCZU9EG、XQZU9EG | 49 |
| FFVC900 / FFRC900 | XCZU15EG、XQZU15EG | 51 |
| FFVB1156 / FFRB1156 | XCZU6CG、XCZU6EG、XCZU9EG、XQZU9EG | 62 |
| FBVB1156（原表如此印） | XCZU9CG | 62 |
| FFVB1156 / FFRB1156 | XCZU15EG、XQZU15EG | 63 |
| FFVC1156 / FFRC1156 | XCZU7CG、XCZU7EG、XCZU7EV、XQZU7EV | 36 |
| FFVC1156 / FFRC1156 | XCZU11EG、XQZU11EG | 39 |
| FFVF1517 | XCZU7CG、XCZU7EG、XCZU7EV | 73 |
| FFVB1517 | XCZU11EG | 50 |
| FFVF1517 | XCZU11EG | 55 |
| FFVB1517 / FFRB1517 | XCZU17EG、XCZU19EG、XQZU19EG | 62 |
| FFVC1760 / FFRC1760 | XCZU11EG、XQZU11EG | 70 |
| FFVC1760 / FFRC1760 | XCZU17EG、XCZU19EG、XQZU19EG | 78 |
| FFVD1760 | XCZU17EG、XCZU19EG | 79 |
| FFVE1924 | XCZU17EG、XCZU19EG | 76 |

RFSoC 的最大电流表在原文第 3 章，见 [ug583-rfsoc.md](ug583-rfsoc.md)。

## 本文件不包含的内容

- 图 1-1 到图 1-8 没有转录成文字，只在相应小节写了图上的电压标注。核对连线关系请打开第 27、29、32、33、35、37、39 页。
- 去耦表按数值分组合并了器件行。逐器件逐封装的原始行在第 18–25 页。
- 各电源轨的额定电压、容限、上电和掉电顺序：原文指向数据手册 DS892、DS893、DS925。
- GTH、GTY 收发器电源的滤波和去耦：原文指向 UG576、UG578。
- VCCADC、VCC_PSADC 的滤波：原文指向 UG580。
- 完整的原理图检查表：原文指向 XTP344、XTP427。
- Kintex/Virtex UltraScale（非“+”）器件的 VCCINT 最大电流：原文未给数值。
- PDS 的基本原理、电容寄生电感、测量方法在原文第 11 章，见 [ug583-other.md](ug583-other.md)。
- 存储器接口的 VTT、VREF 和布线规则在原文第 2 章，由 review-ultrascale-memory 这个 Skill 处理。
