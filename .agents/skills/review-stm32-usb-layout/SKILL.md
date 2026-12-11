---
name: review-stm32-usb-layout
description: 按 ST AN4879（Rev 13）只读审查 STM32 的 USB 硬件设计，包括 USB FS、内置 HS PHY 和经 ULPI 外接 HS PHY 的原理图与 PCB。覆盖各系列的 USB 外设与 PHY 对照、VBUS 检测与 PA9 限值、D+ 上拉、VDDUSB 供电与去耦、48 MHz 时钟与免晶体、ESD 器件选型与摆放、OTG 的 VBUS 电容与电源开关，逐条给出实测、页码和还缺的资料；原文未给差分走线数值的地方照实说明。
---

# 审查 STM32 的 USB 硬件设计

## 这个 Skill 做什么

把 ST AN4879 的每一条要求对照到当前设计的原理图和 PCB 上，输出“条目 → 实测 → 结论 → 页码”。全程只读，不改板。

完整的逐条检查表在 [references/an4879.md](references/an4879.md)。**开始审查前先读它**，本文件只讲流程。

先说清这份文档的边界，免得答错：

- AN4879 Rev 13 的条目**绝大多数是原理图层面**的：有没有 VBUS 检测、分压阻值、D+ 上拉、VDDUSB 去耦、时钟源、ESD 器件、限流开关。
- 与 PCB 布局直接有关的只有三处：ESD 器件尽量靠近连接器；VBUS 走线远离 DP/DM；高速布线去读 USB-IF 的《High Speed USB Platform Design Guidelines》。
- **原文没有差分阻抗、线宽线距、对内等长、最大长度的数值**（旧版的布线章节在 Rev 3 被删掉了），也**没有 USB Type-C 的内容**。用户问“STM32 的 USB 差分线要多少欧”时，如实回答 AN4879 不给这个数，只给了驱动器输出阻抗 45 Ω ± 10%，那不是走线阻抗。

本 Skill 只审查。ChatElectra 的布线工具 [route-selected-nets](../route-selected-nets/SKILL.md) 不布差分对、时钟、受控阻抗或等长网络，USB 的 DP/DM 和 ULPI 信号不能交给它。

## 什么时候不要用

| 情况 | 去哪里 |
|---|---|
| 芯片是 ESP32-S3，用的是它的原生 USB | [review-esp32s3-layout](../review-esp32s3-layout/SKILL.md)，知识库范围 `esp32s3-native-usb`。 |
| 其他厂商的 USB 控制器、USB 桥接芯片或独立 PHY（包括 ULPI PHY 自身的布局、去耦、REXT） | 查该器件厂商自己的设计指南和数据手册。AN4879 只列了 ST 验证过的 PHY 型号，不给它们的布局规则。 |
| 型号不在 AN4879 表 1 的适用产品里（例如 STM32F100、STM32F410、STM32MP 系列的硬件设计） | 不适用。查该器件的数据手册和硬件入门应用笔记。 |
| 要做 USB-IF 合规认证，或要眼图、浪涌电流等测试方法 | 不在范围内。AN4879 只列出已认证的器件清单，没有测试方法。 |
| 要 USB Type-C 的 CC 电阻、USB PD、Type-C 连接器布局 | AN4879 没有这些内容，本库未收录对应文档。 |
| 要高速差分对的阻抗、等长、过孔数值 | AN4879 指向 USB-IF 的平台设计指南，本库未收录。只能报告实测，结论写“原文未给阈值”。 |
| 只想查某条规则的原文出处 | [lookup-pcb-knowledge](../lookup-pcb-knowledge/SKILL.md)。 |
| 用户要你动手改线 | 先用本 Skill 出审查结论。DP/DM 等差分对不能用 [route-selected-nets](../route-selected-nets/SKILL.md) 布。 |

## 第 1 步：确认审的是什么

缺哪项就问用户，不要猜。

1. **器件**：STM32 的完整料号和封装，例如 STM32F103C8T6（LQFP48）。先在检查表的表 1 确认它在适用范围内，再在表 3 到表 6 找到它所在的行。那一行决定：外设是 FS device、FS host/device、OTG_FS 还是 OTG_HS；内置的是 FS PHY 还是 HS PHY；有没有内置 D+ 上拉；有没有独立 VDDUSB；支不支持免晶体。
2. **角色**：device（上行口）、host（下行口）还是 OTG 双角色。
3. **供电方式**：总线供电（只靠 VBUS）还是自供电。VBUS 检测是否必需取决于它。
4. **速度与 PHY**：FS；HS 用内置 PHY；还是 HS 经 ULPI 外接 PHY（给出 PHY 料号）。
5. **电压**：VDD 的标称值和范围；有 VDDUSB 时它接哪路电源。分压阻值按 VDD 范围选。
6. **引脚与网络**：DP、DM、VBUS 检测脚（PA9 或别的 GPIO）、ID、VDDUSB、OSC_IN/OSC_OUT，以及 F7x3 的 VDD12OTGHS、OTG_HS_REXT 对应的引脚号和网名。来自原理图和**数据手册**，不要只凭网名。
7. **板版本**：审的是哪个 session 的哪块 PCB。

## 第 2 步：取证

按项目约定先绑定 session 和 PCB UUID，后面每次调用都传回这个 UUID。桥接返回的坐标单位是 mil。原理图阻容值、BOM、叠层表、数据手册、时钟配置和固件行为由工程师提供，桥接读不到叠层介质数据。

| 检查表章节 | 需要看什么 | 从哪里拿 |
|---|---|---|
| 表 1、2.1 型号对照 | 型号是否适用；所在行的上拉、VDDUSB、免晶体、PHY 类型 | 料号 + 检查表；与数据手册交叉核对 |
| 2.3 ESD | USB 口有没有防护器件及型号；ESD 器件到连接器的距离；DP、DM、VBUS 是先到 ESD 器件还是先到单片机 | 原理图 + BOM；`inspectBoard` 读连接器和 ESD 器件的位置与层；`inspectNet` 读 DP、DM、VBUS 的线段和过孔，沿 `cursor` 取完 |
| 2.4 时钟 | 有没有 HSE 晶体及频率；是否依赖免晶体；ULPI PHY 的晶体；AHB 频率 | 原理图；时钟配置问工程师 |
| 2.5 电源 | USB 供电电压是否在 3.0–3.6 V；VDDUSB 上的 100 nF 和 1 μF；F7x3 的 VDD12OTGHS 上的 2.2 μF；VDDUSB 的上下电顺序 | 原理图 + BOM；`inspectBoard` 读电容位置；`inspectNet` 读 VDDUSB 网；时序要实测波形或电源使能链 |
| 2.6 VBUS 检测 | VBUS 是否直连 PA9 或 GPIO；分压两只电阻的阻值、精度、哪只到地；或 MOSFET 电路；该 GPIO 的输入限值 | 原理图 + BOM；数据手册的绝对最大额定值和 GPIO 输入条件 |
| 3.1 FS 上行口 | D+ 上拉是否需要外加、阻值、接到固定 3.3 V 还是 GPIO；DP/DM 上有没有串阻；总线供电时的 LDO | 原理图 + BOM |
| 3.2 FS 下行口 | 限流电源开关；EN 和过流输出各接哪个 GPIO | 原理图 |
| 3.3 OTG | Micro-AB 与 ID；VBUS 上的总电容；电源开关；VBUS 走线与 DP/DM 的间距 | 原理图 + BOM；`inspectNet` 读 VBUS、DP、DM；`inspectRegion` 取 DP/DM 沿途 bbox 内各层的图元和铺铜；`capture_board_view` 截图辅助 |
| 3.4 ULPI | 12 根 ULPI 信号是否齐全；PHY 的晶体；VBUS 电容；ESD 摆放 | 原理图；`inspectNet` 可以报告各 ULPI 网的长度和过孔，但原文没有可对照的数值 |
| 3.5 内置 HS PHY（F7x3） | VDD12OTGHS 的 2.2 μF；OTG_HS_REXT 的 3 kΩ ± 1% 到地 | 原理图 + BOM；`inspectBoard` 读位置 |
| 差分线的线宽与规则（原文无条目，仅供如实报告） | DP、DM 的线宽、间距、层、是否成对 | `inspectNetRules` 读两网的规则；`inspectNet` 读实际线段 |

距离要写清两端的基准，例如“D1 第 1 脚焊盘中心到 J1 的 D+ 焊盘中心”。走线长度是该网相关线段长度之和。

## 第 3 步：逐条对照

打开检查表，一行一行过。每行给出四种结论之一：

| 结论 | 含义 |
|---|---|
| **满足** | 设计符合原文，并且能指出具体器件或图元。 |
| **不满足** | 设计与原文相反，并且能指出具体器件或图元。 |
| **证据不足** | 判断所需的资料没有。写明缺什么，例如数据手册的 GPIO 输入限值、BOM 的电阻精度、叠层和场求解报告。 |
| **不适用** | 这一条的前提不成立，例如总线供电的板子不要求 VBUS 检测、型号没有 VDDUSB 引脚、不用 ULPI。 |

这份文档特有的几处陷阱：

- **先查型号表，再判条目。** D+ 外加上拉只对表 3 里写“必须外加 1.5 kΩ”的型号（F102/F103、F302、F303、F373）是要求。在已内置上拉的型号上再外加一只，要报告出来，不能判“满足”。VDDUSB 去耦只对有这个引脚的型号和封装适用。
- **型号表照原页转录，个别格与数据手册可能不一致。** 检查表里已标出可疑之处。型号表与数据手册冲突时以数据手册为准，并在报告里写明。
- **VBUS 检测是否必需取决于供电方式。** 自供电是要求，总线供电不是。没有先确认供电方式就不能下结论。
- **PA9 的限值是在单片机没上电时考核的。** 要求是 PA9 上的电压低于 4 V，条件是 VDD 不在而 5 V 的 VBUS 已插入。只看正常工作时的电压会漏判。VBUS 直连 PA9 且设计可能出现这种状态时判“不满足”。
- **分压阻值是建议值，有适用条件。** 82 kΩ/33 kΩ 和 68 kΩ/82 kΩ 是推荐值，前提是该 GPIO 的最大工作条件 ≥ VDD + 3.6 V；低于这个值原文推荐改用 MOSFET 方案。设计用了别的阻值时，按 FAQ 的三个条件（低于 4 V、高于 0.7 × VDD、典型 200 μA 可容忍）核算后照实写数，不要直接判“不满足”。两只电阻哪只到地要从原理图看清，接反了分压比完全不同。
- **MOSFET 方案极性相反。** VBUS 存在时 GPIO 为低。
- **“尽可能靠近”“远离”没有阈值。** ESD 器件到连接器的距离、VBUS 与 DP/DM 的间距，原文都没给数值。报告实测距离，结论写“原文未给阈值”，不要自己补一个数。
- **45 Ω ± 10% 是驱动器输出阻抗，不是走线阻抗。** AN4879 不给 DP/DM 的差分阻抗目标。用户从别的资料带来阻抗目标时，判断它需要叠层参数和场求解结果，只有线宽时写“证据不足”，并说明这个目标不是出自 AN4879。
- **不需要串联电阻。** 原文说内置 PHY 已带匹配阻抗，DP/DM 上不用外加串阻。板上有串阻时照实报告位号和阻值，原文没有说“不得有”。
- **ULPI 没有布线规则。** 原文只要求 12 根信号、PHY 自带晶体、VBUS 电容上限和 ESD 摆放。ULPI 的长度和等长只能报告实测。
- **内置 HS PHY 的两条要求原文只点名 STM32F7x3。** 其他内置 HS PHY 的系列（H7R/S、N6、U59x 一类、WBA6x）不要套用 2.2 μF 和 3 kΩ，查各自的数据手册。
- **第 5 节的“强制”声明不改变单条的措辞。** 检查表的“类型”一列按每条原句的用词标注。用 recommended 表述的仍按建议回报。
- **免晶体不等于 HSI。** 免晶体用的是内部 48 MHz 振荡器加 SOF 同步，只在表里标了支持的型号的 device 模式下可用；FAQ 明确说 HSI 不能作 USB 时钟源；用 LSE 校准的方式精度不够做 host。

引用原文句子时用知识库取带页码和哈希的出处：

```powershell
python knowledge/kb.py search "VBUS 检测分压电阻取多大" --scope stm32-usb --limit 1
python knowledge/kb.py search "VDDUSB 要接哪些去耦电容" --scope stm32-usb --limit 1
```

在 Harness 里对应 `kb_search({query, scope})` 和 `kb_show({id})`。

## 第 4 步：回报

一行一条，按下面的格式。表中位号和数字仅示意格式。

| 条目 | 原文内容（类型） | 设计实测 | 结论 | 出处 |
|---|---|---|---|---|
| U8 | STM32F103 无内置上拉，必须外加 1.5 kΩ 到 3.0–3.6 V（要求） | R12 = 1.5 kΩ ± 1%，接 U1.PA15 与 USB_DP | 满足 | 第 4、14 页 |
| V5 | 单片机未上电时 PA9 上的电压必须低于 4 V（要求） | VBUS 经 0 Ω 的 R7 直连 U1.PA9，板子另有电池供电 | 不满足 | 第 11 页 |
| V11 | VDD 3.0–3.6 V 时推荐 82 kΩ 到地、33 kΩ 到 VBUS（建议） | R3 = 100 kΩ 到地，R4 = 47 kΩ 到 VBUS；GPIO 输入限值未知 | 证据不足：缺数据手册的 GPIO 输入最大工作条件 | 第 12 页 |
| E4 | ESD 器件尽可能靠近插座（要求，无阈值） | D1 中心到 J1 的 D+ 焊盘中心 180 mil，D+ 先经 D1 再到 U1 | 实测如左，原文未给阈值 | 第 10 页 |
| P6 | VDDUSB 接 100 nF 陶瓷 + 1 μF（要求） | 本封装无 VDDUSB 引脚 | 不适用 | 第 11 页 |
| — | DP/DM 差分阻抗 | 线宽 8 mil、间距 6 mil，顶层 | AN4879 未给阻抗目标；无叠层和求解结果 | 原文无对应条目 |

表格之后再写三段：

1. **不满足项**：每项指出器件位号、引脚和位置。
2. **还缺的资料**：合并成一张清单，通常是器件数据手册（引脚表、GPIO 输入限值）、BOM 的电阻精度、时钟配置、电源时序、叠层与场求解报告。
3. **审查范围**：STM32 料号和封装、角色、供电方式、速度与 PHY、PCB UUID、审了哪些章节，以及 AN4879 未覆盖而没有审的项（差分对布线数值、Type-C、USB-IF 合规）。

## 出处

STMicroelectronics AN4879《Introduction to USB hardware and PCB guidelines using STM32 MCUs》，Rev 13，October 2026，官方 PDF 的 SHA-256 为 `a5fd13b823bcc1d60c118f5320aef16bc332fccdd9b8bc3f898c6096d2251959`。[原文 PDF](https://www.st.com/resource/en/application_note/an4879-introduction-to-usb-hardware-and-pcb-guidelines-using-stm32-mcus-stmicroelectronics.pdf) · [知识库命令](../../../knowledge/README.md)
