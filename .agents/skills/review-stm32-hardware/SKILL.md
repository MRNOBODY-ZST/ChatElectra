---
name: review-stm32-hardware
description: 按 ST AN5373、AN2867、AN1709 只读审查 STM32 单片机的硬件设计。覆盖 STM32U5 的供电方案与去耦、上电顺序、复位、BOOT0 启动配置、SWD/JTAG 调试接口，STM32 晶体振荡器的负载电容、增益裕量、驱动功率与布局，以及面向 EMC 的去耦、接地和高速走线做法，逐条给出原理图或板上实测、页码和还缺的资料。
---

# 审查 STM32 单片机的硬件设计

## 这个 Skill 做什么

把三份 ST 应用笔记的条目对照到当前设计的原理图和 PCB 上，输出“条目 → 实测 → 结论 → 页码”。全程只读，不改板。

| 文档 | 管什么 | 适用器件 | 检查表 |
|---|---|---|---|
| AN5373 Rev 7 | 供电引脚与去耦、上电顺序、复位、BOOT0、调试接口、基本布局 | **只有 STM32U5 系列**（U535/545、U575/585、U59x/5Ax/5Fx/5Gx） | [references/an5373.md](references/an5373.md) |
| AN2867 Rev 25 | 晶体选型、负载电容、增益裕量、驱动功率、外接电阻、振荡器布局 | STM8AF/AL/S 和 STM32 MCU、MPU 的 HSE、LSE | [references/an2867.md](references/an2867.md) |
| AN1709 Rev 5 | 读数据手册的 EMC 数据；去耦、接地、未用 I/O、屏蔽、高速走线 | STM8、STM32 和旧款 ST 单片机 | [references/an1709.md](references/an1709.md) |

**开始审查前先读对应的检查表**，本文件只讲流程。

供电、复位、启动、调试这些条目大多是**原理图层面**的。需要量 PCB 铜的是去耦电容的位置、晶体区域的布局、地平面的完整性和高速走线。

这个 Skill 只审查。时钟、差分对、控制阻抗和等长网络，[route-selected-nets](../route-selected-nets/SKILL.md) 不负责布，本 Skill 也不替它们布线。

## 什么时候不要用

| 情况 | 去哪里 |
|---|---|
| 单片机是 AVR | 用 [review-avr-hardware](../review-avr-hardware/SKILL.md)，去耦铜路径用 [review-avr-decoupling](../review-avr-decoupling/SKILL.md)。 |
| 单片机是 ESP32-S3 | 用 [review-esp32s3-layout](../review-esp32s3-layout/SKILL.md)。 |
| 审 STM32 的 USB 走线（DP、DM、VBUS、ESD、连接器） | 用同级的 review-stm32-usb-layout。本 Skill 的三份文档不给 USB 布线数值。 |
| STM32 但不是 U5 系列（F、G、H、L、C、WB 等），要核对供电引脚、去耦容值、BOOT、调试引脚 | AN5373 不适用。用该系列自己的“Getting started … hardware development”应用笔记和数据手册。本 Skill 这时只能审振荡器（AN2867）和 EMC 布局（AN1709）两部分。 |
| STM32WB、WB0、WBA、WL 的 HSE 晶体 | AN2867 明确排除，看 AN5042。LSE 仍可用 AN2867。 |
| 要确认某个封装的引脚号、gm、BOR 阈值、绝对最大额定值 | 三份文档都不给，查该器件的数据手册。 |
| 要判断整机能不能过 EMC 认证 | 做不到。AN1709 只给经验性建议和 ST 内部分级，不给整机限值。 |
| 要布晶体走线或高速线 | 本 Skill 不布线。 |

## 第 1 步：确认审的是什么

缺哪项就问用户，不要猜。

1. **器件**：完整料号和封装，例如 STM32U575ZIT6Q（LQFP144，带 SMPS）。先判断是不是 U5 系列，再判断封装带不带 SMPS。这两点决定 AN5373 的哪些条目适用。
2. **引脚表**：该封装的 VDD、VSS、VDDA、VSSA、VREF+、VBAT、VDDUSB、VDDIO2、VDD11 或 VCAP、VDDSMPS、VLXSMPS、VSSSMPS、NRST、PH3-BOOT0、OSC_IN、OSC_OUT、OSC32_IN、OSC32_OUT 的引脚号。来自**数据手册**。
3. **供电方案**：用 SMPS 还是只用 LDO；VDDA、VDDUSB、VDDIO2 各接什么电源；有没有电池；VREF+ 用外部参考还是内部 VREFBUF。
4. **时钟源**：HSE、LSE 各用晶体、外部时钟还是不用。用晶体时要**晶体数据手册**（频率、CL、C0、最大 ESR、最大驱动功率），还要 MCU 数据手册里振荡器的 gm 或 Gm_crit_max，以及软件配置的 LSE 驱动档。
5. **启动与调试**：BOOT0 来自引脚还是选项位；用 SWD 还是 JTAG；是否启用 TrustZone。
6. **审哪些章节**：用户点名的，或“全部”。

## 第 2 步：取证

读板前按项目约定绑定 session 和 PCB UUID。桥接返回的坐标单位是 mil。

| 检查表章节 | 需要看什么 | 从哪里拿 |
|---|---|---|
| AN5373 §2.1 – 2.2 供电与去耦 | 每个 VDD 引脚有没有 100 nF；整包的 10 µF；VDD11 的电感和电容、电容地端接哪里；VCAP 电容；VDDA、VREF+、VBAT、VDDIO2、VDDUSB 的电容；不用 SMPS 时相关引脚的处理 | 原理图 + BOM 逐引脚核对；`inspectBoard` 读电容、电感的位置与所在面；`inspectNet` 读电容到引脚的线段和过孔 |
| AN5373 §2.3 上电顺序 | 各路电源谁先上、谁先掉；各路去耦电容总量 | 电源树和使能关系来自原理图；波形由工程师实测 |
| AN5373 §2.4 复位 | NRST 上接了什么，是否接到调试连接器和其他器件 | 原理图；`inspectNet` 读 NRST 网 |
| AN5373 §3 封装 | 料号、封装库、原理图符号是否同为带 SMPS 或不带 SMPS 的版本 | BOM + 数据手册；`inspectBoard` 读封装名 |
| AN5373 §5 启动 | PH3-BOOT0 接了什么；选项位配置 | 原理图；选项字节由工程师提供 |
| AN5373 §6 调试 | PA13、PA14（以及 JTAG 的 PA15、PB3、PB4）是否引出；外加上下拉的方向；连接器上有没有 NRST | 原理图 |
| AN5373 §7、AN1709 §5.1.2 – 5.1.3 去耦与地 | 电容到电源、地引脚的距离和线长；VSS 引脚到地过孔的线长；地平面上有没有槽和分割 | `inspectBoard`、`inspectNet`；`inspectRegion` 限定地层取 MCU 区域的铺铜和非地图元 |
| AN2867 §3.3 – 3.5、§4.2 振荡器计算 | CL1、CL2、RExt 的值；晶体 CL、C0、ESR、DL；MCU 的 gm 或 Gm_crit_max | 原理图 + BOM；晶体数据手册；MCU 数据手册 |
| AN2867 §7 振荡器布局 | 晶体到 OSC 引脚的线长；CL1 与 CL2 是否对称；保护环和接地过孔；晶体下方的局部地及其与主地的连接点；附近的其他网；测试点 | `inspectNet` 读 OSC_IN、OSC_OUT（或 OSC32）两个网，沿 `cursor` 取完；`inspectRegion` 逐层取晶体区域；`capture_board_view` 看当前画布 |
| AN1709 §5.1.7 高速走线 | 层数和每层用途；高速线有没有跨平面缺口；过孔数；走线总长；到板边的距离 | `inspectBoard` 的铜层清单；`inspectNet`；`inspectRegion` 取相邻平面层；每层用途以工程师的叠层表为准 |
| AN1709 §5.1.4、AN5373 §7.6 未用 I/O | 未用引脚的硬件处理和软件配置 | 原理图；软件配置由工程师提供 |

原理图上的值、BOM、叠层表、数据手册都来自工程师。桥接读不到叠层的介质数据。

需要某个网的线宽、间距规则时用 `inspectNetRules`。

## 第 3 步：逐条对照

打开检查表，一行一行过。每行给出四种结论之一：

| 结论 | 含义 |
|---|---|
| **满足** | 设计符合原文，并且能指出具体器件或图元。 |
| **不满足** | 设计与原文相反，并且能指出具体器件或图元。 |
| **证据不足** | 判断所需的资料没有。写明缺什么。 |
| **不适用** | 这一条的前提不成立，例如封装不带 SMPS、不用 HSE 晶体、器件不是 U5 系列。 |

几条容易出错的规则：

- **先定系列和封装，再用 AN5373。** 器件不是 STM32U5 时，AN5373 的所有条目都判“不适用”，不要拿 U5 的电容值去套别的系列。U5 内部还要分带 SMPS（有 VDD11、VLXSMPS、VDDSMPS、VSSSMPS）和不带 SMPS（有 VCAP）两种封装，它们的电源引脚不兼容。
- **区分要求、建议和典型值。** 检查表的“类型”一列标了每条是哪一种。VDD 整包电容 10 µF 是典型值，4.7 µF 才是原文给的下限。2.2 µH、2.2 µF、4.7 µF、1 µF 在原文里都带“typical”。设计用了别的值，照实写出数值并注明原文给的是典型值。参考设计表 9、表 10 的器件值全部是示例。
- **电源引脚要逐个核对。** “每个 VDD 引脚一只 100 nF”按物理引脚数，不按网。封装里几个 VDD 共用一个 VSS 时，电容接在每个 VDD 与那个公共 VSS 之间。
- **VDD11 电容的地端。** 原文写的是接到 VSSSMPS 引脚，不是随便一处地。核对电容地端到 VSSSMPS 的路径。
- **原文自己不一致的地方照实写。** VBAT 下限正文写 1.55 V，图 7、图 8、图 10 标 1.65 V。表 9 把 LSE 负载电容印成 3.9 µF，图 18 和表 10 是 3.9 pF。遇到这些，写出两处原文并回到数据手册。
- **三份文档对“地”的说法不同。** AN5373 §7.3 要求各模块单独接地并回到一点；AN1709 §5.1.3 不建议分割模拟地和数字地；AN2867 §7.1 要求振荡器下方有与主地分开的局部地，并接到最近的 MCU 地。分别列出，写明每条结论依据的是哪一份，不要替原文调和。
- **未用 I/O 两份文档写法不同。** AN5373 §7.6 写模拟输入加固定电平，或配置成输出；AN1709 §5.1.4 建议推挽输出低，或接地的模拟输入。分别列出。
- **原文没给距离数值。** “尽量靠近”“尽量短”“远离”没有阈值。报告实测距离或走线长度，结论写“原文未给阈值”。
- **阻抗需要叠层和场求解。** AN1709 只说完整平面有助于控制阻抗，没有给目标值。只有线宽时写“证据不足”。
- **安全系数和驱动功率是台架实测项。** AN2867 的 Sf 要串电阻做起振试验，DL 要用探头测。只有原理图和 PCB 时这两项是“证据不足”，不要用计算代替。
- **表 5、表 6 的跨导只是索引。** 最终以该器件数据手册的 gm 或 Gm_crit_max 为准，LSE 还要知道软件选的驱动档。

### 算负载电容和增益裕量

晶体换型或 MCU 出线受阻时，按[时钟与调试区](../place-interface-group/references/clock-debug.md)分别检查 HSE、LSE 的实际占地及 SWD、BOOT 贯通孔。复查下面的参数和走线，列出可尝试的方案。只读审查不改板。

用户问“晶体配多大电容”“这只晶体能不能起振”时，按 [an2867.md](references/an2867.md) §3.3 和 §3.4 的公式算：

```text
CL      = (CL1 × CL2) ÷ (CL1 + CL2) + Cs          CL1 = CL2 = C 时：C = 2 × (CL − Cs)
gm_crit = 4 × ESR × (2πF)² × (C0 + CL)²
判据    = gm_crit < Gm_crit_max        或        gm ÷ gm_crit > 5
RExt 初值 = 1 ÷ (2π × F × CL2)        加了 RExt 后把 gm_crit 里的 ESR 换成 ESR + RExt 重算
```

- `CL`：晶体数据手册的标称负载电容。`CL1`、`CL2`：两只外接电容。
- `Cs`：从晶体两端看的合计杂散电容（引脚电容加 PCB 寄生）。AN2867 没给通用值，只在算例里用了 5 pF。它与 AN2519 里“每个引脚的 CS”不是同一个量，两份文档的公式不能混用。
- `ESR`：晶体最大等效串联电阻，Ω。`F`：标称频率，Hz。`C0`：晶体并联电容，F。
- `gm`、`Gm_crit_max`：MCU 数据手册给其中一个，A/V。两者的换算是 Gm_crit_max = gm ÷ 5。

**示例（晶体参数是为演示编的，不是任何真实料号）**

HSE：假设晶体 F = 16 MHz、CL = 10 pF、C0 = 3 pF、最大 ESR = 60 Ω，假设 Cs = 4 pF，MCU 是 STM32U5（表 6：HSE 的 Gm_crit_max = 1.5 mA/V，gm 最小 7.5 mA/V）。

1. 负载电容：C = 2 × (10 − 4) = 12 pF，所以 CL1 = CL2 = 12 pF。验算：12 × 12 ÷ 24 + 4 = 10 pF。
2. gm_crit = 4 × 60 × (2π × 16×10⁶)² × (3×10⁻¹² + 10×10⁻¹²)² = 240 × 1.0106×10¹⁶ × 1.69×10⁻²² ≈ 4.10×10⁻⁴ A/V = 0.41 mA/V。
3. 判据：0.41 mA/V < 1.5 mA/V，通过。换成增益裕量是 7.5 ÷ 0.41 ≈ 18，大于 5。
4. 如果实测驱动功率超标而要加 RExt：初值 1 ÷ (2π × 16×10⁶ × 12×10⁻¹²) ≈ 829 Ω。带上它重算，gm_crit = 4 × (60 + 829) × … ≈ 6.1 mA/V，已经超过 1.5 mA/V，增益裕量只剩约 1.2。这个初值在本例里不能用，要减小 RExt 或换晶体。这一步说明 RExt 不能只按公式取值，必须回头重算。

LSE：假设晶体 F = 32.768 kHz、CL = 7 pF、C0 = 1.2 pF、最大 ESR = 70 kΩ。gm_crit = 4 × 70000 × (2π × 32768)² × (8.2×10⁻¹²)² ≈ 0.80 µA/V。对照表 5 的 U5 一行：中低驱动档 Gm_crit_max = 0.75 µA/V，不通过；中高驱动档 1.7 µA/V，通过。结论要写明依赖软件选的驱动档。

回答时还要说明四点：Cs 是估计值，算出的电容只是起点，AN2867 要求再用实测频率微调；跨导要以该器件数据手册为准；驱动功率和安全系数需要实测；AN2867 不建议在 32 kHz 振荡器上加外接电阻。

引用原文句子时用知识库取带页码和哈希的出处：

```powershell
python knowledge/kb.py search "U5 每个 VDD 引脚要配多大的去耦电容" --scope stm32u5-hardware --limit 1
python knowledge/kb.py search "晶体的临界跨导怎么算" --scope stm32-oscillator --limit 1
python knowledge/kb.py search "模拟地和数字地要不要分开" --scope stm32-emc --limit 1
```

在 Harness 里对应 `kb_search({query, scope})` 和 `kb_show({id})`。通用的查法见 [lookup-pcb-knowledge](../lookup-pcb-knowledge/SKILL.md)。

## 第 4 步：回报

一行一条，按下面的格式。表中数字仅示意格式。

| 条目 | 原文内容（类型） | 设计实测 | 结论 | 出处 |
|---|---|---|---|---|
| AN5373 D1 | 每个 VDD 引脚一只 100 nF，整包一只 10 µF（要求；10 µF 是典型值，下限 4.7 µF） | U1 有 5 个 VDD 引脚，C3 – C6 共 4 只 100 nF，U1.75 旁没有电容；C2 = 10 µF | 不满足：U1.75 缺 100 nF | AN5373 第 13 页 |
| AN5373 D2 | VLXSMPS 与 VDD11 之间 2.2 µH，VDD11 上两只 2.2 µF 接 VSSSMPS（要求；值是典型值） | L1 = 2.2 µH；C18、C19 = 2.2 µF，地端经 310 mil 走线到主地，未直接回 U1.48 | 容值满足；地端连接证据不足：原文未给路径长度阈值 | AN5373 第 13 页 |
| AN2867 GM1 | gm_crit 小于 Gm_crit_max（要求） | 晶体 ESR、C0 未知 | 证据不足：缺晶体数据手册 | AN2867 第 13 页 |
| AN2867 PCB4 | 振荡器连接周围有接地保护环（要求） | Y1 周围顶层没有地铜，最近的地过孔在 180 mil 外 | 不满足 | AN2867 第 45 页 |
| AN1709 H33 | 不跨平面缺口走线（要求） | SPI1_SCK 在 x 1200 – 1260 mil 处跨过第 2 层的地分割缝 | 不满足 | AN1709 第 27 页 |
| AN1709 H29 | 4 层或更多层，内层作地和电源平面（建议） | `inspectBoard` 报 2 个铜层 | 与建议不同；原文是建议 | AN1709 第 27 页 |

表格之后再写三段：

1. **不满足项**：每项指出器件位号、网名和位置。
2. **还缺的资料**：合并成一张清单，通常是 MCU 数据手册、晶体数据手册、叠层表、选项字节和时钟配置、上电波形、驱动功率和安全系数的实测。
3. **审查范围**：器件料号和封装、是否 U5、是否带 SMPS、PCB UUID、时钟源、调试接口、审了哪些文档的哪些章节。

## 出处

- ST AN5373 Rev 7（2023 年 11 月），SHA-256 `03d7110a104179d6ced7633ff3ed56d3445045181943c2df651d1c9dc4daa4b1`。[原文 PDF](https://www.st.com/resource/en/application_note/an5373-getting-started-with-stm32u575585-mcu-hardware-development-stmicroelectronics.pdf)
- ST AN2867 Rev 25（2026 年 10 月），SHA-256 `cc868fd2b301d422bb4f58c11c8d9f7214037ae4414a2da56ab9c55f78b5d578`。[原文 PDF](https://www.st.com/resource/en/application_note/an2867-guidelines-for-oscillator-design-on-stm8afals-and-stm32-mcusmpus-stmicroelectronics.pdf)
- ST AN1709 Rev 5（2026 年 5 月），SHA-256 `1ad74c7aad92364cd2f64b10dd6a8507aa1c9e6768d49df0809566cbfad3e9f0`。[原文 PDF](https://www.st.com/resource/en/application_note/an1709-emc-design-guide-for-stm8-stm32-and-legacy-mcus-stmicroelectronics.pdf)

[知识库命令](../../../knowledge/README.md)
