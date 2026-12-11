---
name: review-ethernet-layout
description: 按 TI SNLA387（以太网 PHY 布局检查表）或 Microchip DS00005358A（LAN969x 交换芯片硬件检查表）只读审查以太网硬件。覆盖 MDI 差分对、变压器与 RJ45 区域、PHY 时钟与偏置电阻、MII/RMII/RGMII/SGMII 走线，LAN969x 还包括电源与地、参考时钟、SerDes、PCIe、USB、DDR 和 GPIO 复用，逐条给出板上实测、页码和还缺的资料。
---

# 审查以太网 PHY 与交换芯片的硬件设计

## 这个 Skill 做什么

把厂商检查表的每一条对照到当前设计的原理图和 PCB 上，输出“条目 → 实测 → 结论 → 页码”。全程只读，不改板，也不布线。

有两份检查表，**按板上实际的器件选一份**，不要混用：

| 板上的器件 | 用哪份检查表 | 知识库范围 |
|---|---|---|
| TI 的以太网 PHY | [references/snla387.md](references/snla387.md)，TI SNLA387，7 页，纯布局清单 | `ti-ethernet-phy` |
| Microchip LAN969x 交换芯片（LAN9691、LAN9692、LAN9693、LAN9694、LAN9696、LAN9698），以及它外接的 VSC、LAN88xx 铜缆 PHY 的变压器区域 | [references/lan969x.md](references/lan969x.md)，Microchip DS00005358A，44 页，原理图加布局 | `lan969x` |
| 其他厂商或其他型号的 PHY、交换芯片 | 不适用，查该器件自己的资料 | — |

关于 SNLA387 覆盖哪些 PHY：原文**没有列出任何 PHY 型号或系列**，只说建议适用于所有以太网 PHY 设计，包括 TI 的以太网 PHY，并且它是器件数据手册的补充。本 Skill 只把它用在 TI PHY 上，每一条都让位于该 PHY 数据手册的专门要求。

**开始审查前先读选中的那份检查表**，本文件只讲流程。

这两份文档里的差分对、时钟、阻抗受控和等长网络，ChatElectra 的布线工具 [route-selected-nets](../route-selected-nets/SKILL.md) 都不处理。本 Skill 只**审查**这些网络，不负责布线或改线。

## 什么时候不要用

| 情况 | 去哪里 |
|---|---|
| PHY 或交换芯片不是 TI 的 PHY，也不是 LAN969x（例如 Realtek、Marvell、Motorcomm、Microchip KSZ 系列） | 不适用。查该器件的数据手册和厂商布局指南，不要套用这里的数值。 |
| 一块板上同时有 TI PHY 和 LAN969x | 两份各审各的器件。同一主题的数值不同（例如大地禁布带 20 mil 对 0.250 inch），不要交叉引用。 |
| 要审 AM64x、AM243x 处理器的 DDR | 用 [review-am64x-ddr-layout](../review-am64x-ddr-layout/SKILL.md)。那是另一款处理器的 DDR 指南，限值与 LAN969x 的 DDR 条目不能互换。 |
| 要给差分对、时钟、等长网络布线 | 做不到。[route-selected-nets](../route-selected-nets/SKILL.md) 只处理普通双焊盘信号。 |
| 要算阻抗、眼图、时序裕量或电源完整性 | 做不到。需要叠层参数、场求解器和仿真工具，本 Skill 只核对有没有相应的报告。 |
| 板上的单片机或 Wi-Fi 模组的布局 | [review-avr-hardware](../review-avr-hardware/SKILL.md)、[review-esp32s3-layout](../review-esp32s3-layout/SKILL.md)。 |
| 只想查一条规则的原文出处 | [lookup-pcb-knowledge](../lookup-pcb-knowledge/SKILL.md)。 |

## 第 1 步：确认审的是什么

缺哪项就问用户，不要猜。

1. **器件**：PHY 或交换芯片的完整料号和位号。据此选检查表。料号不在上表范围内就停下，回答“不适用”。
2. **速率和接口**：每个端口是 10/100M、1G 还是更高；MAC 侧接口是 MII、RMII、RGMII、SGMII、QSGMII 还是 10G 类 SerDes。SNLA387 的等长限值分 1G 和 100M/10M 两档；LAN969x 的端口映射和带宽上限随料号变化。
3. **应用类别**（只对 SNLA387）：汽车应用还是标准应用。变压器等元件下方挖空几层取决于它。
4. **网络清单**：哪些网是 MDI 差分对（PHY 到变压器、变压器到 RJ45），哪些是 MAC 接口的 TX 组和 RX 组，哪些是参考时钟、MDC、MDIO。来自原理图网表，不能只凭网名。
5. **LAN969x 还要**：VCORE[3:0] 和 REFCLK_SEL 的配置；内部 CPU 还是外部 CPU；用不用 DDR、PCIe、USB；用了哪些 SerDes 和 GPIO 复用功能。很多条目是否适用取决于这些。
6. **叠层**：层数、每层用途、介质厚度、目标阻抗。来自板厂叠层表，桥接读不到。
7. **审哪些章节**：用户点名的，或“全部”。

## 第 2 步：取证

先按项目约定绑定 session 和 PCB UUID。桥接返回的坐标单位是 mil。SNLA387 用 mil 和 inch，LAN969x 主要用 mm，换算 1 mm = 39.37 mil。

**SNLA387（TI PHY）**

| 检查表主题 | 需要看什么 | 从哪里拿 |
|---|---|---|
| DRC | DRC 规则是否设对，报告是否为零错误 | EDA 的 DRC 报告；`inspectNetRules` 读目标网的线宽、间距规则 |
| 去耦电容、时钟源、RBIAS | 各电容、晶振或晶体、RBIAS 电阻到 PHY 的距离和所在层；晶体是否只驱动一个器件 | 原理图 + BOM；`inspectBoard` 读器件坐标；`inspectNet` 读相关网的线段 |
| MDI 走线 | 每条线的总长、同一对两条线的长度差、过孔和残桩数、同层地铜到走线的距离、下方一层是否连续 | `inspectNet` 逐网读取并沿 `cursor` 取完；`inspectRegion` 取走线所在层和相邻层的铺铜；`inspectNetRules` 读线宽 |
| 元件下方挖空、变压器隔离 | 变压器、共模扼流圈、交流耦合电容、ESD 二极管投影范围内每一层的铜 | `inspectBoard` 读元件位置和外形；逐层 `inspectRegion` |
| MII 走线 | TX 组、RX 组各网的长度、过孔数、周围地铜距离 | `inspectNet`；`inspectRegion` |
| 信号走线通则 | 相邻差分对的距离、跨层交叉处有没有地层、等长补偿放在哪一端、信号过孔旁的地过孔 | `inspectRegion`；`capture_board_view` 看绕线位置 |
| ESD 器件 | 接在变压器哪一侧，工作电压 | 原理图 + ESD 器件数据手册 + PHY 数据手册 |
| 电源、地平面、大地隔离 | 电源和地的铺铜与缝合过孔；大地铜皮周围每层的最小间距；跨接的电容和电阻 | `inspectRegion`；`inspectNet`；原理图 + BOM |

**DS00005358A（LAN969x）**

| 检查表章节 | 需要看什么 | 从哪里拿 |
|---|---|---|
| 2 配置脚 | VCORE[3:0]、REFCLK_SEL、JTAG_SEL 的上下拉和阻值 | 原理图 + BOM |
| 3 电源与地 | 表 3-1 每一路的电压、去耦电容、磁珠；VSSPLL 没有接 GND；上电顺序和 500 ms；地平面是否完整 | 原理图 + BOM + 电源时序设计；`inspectBoard` 的铜层清单；`inspectRegion` 取地层；`inspectNet` 查 VSSPLL |
| 4 参考时钟 | 振荡器频率、交流耦合电容、REFCLK_SEL 与实际时钟是否一致、抖动指标 | 原理图 + 振荡器数据手册 + LAN969x 数据手册 |
| 5 CPU 系统 | QSPI、eMMC、SD 的连接与启动方式是否一致；DDR 的端接、电源、RZQ；PCIe 的交流耦合 | 原理图；DDR 各网长度用 `inspectNet` 或 EDA 等长报告 |
| 6 端口配置 | 端口规划对照表 6-1 至 6-3；SerDes 的方向、极性、交流耦合；未用 SerDes 悬空；SFP 各信号的上拉和 RX_LOS 去向 | 端口规划表 + 原理图；`inspectNet` 读 10G 网所在层和过孔 |
| 7 并行 MAC | RGMII 的 TX 组、RX 组长度；相邻层地平面是否连续；对端 I/O 电压；内部延时配置 | `inspectNet`；`inspectRegion`；原理图 + 软件配置 |
| 8–13 外设与 GPIO | Flexcom、USB ULPI、SGPIO、MDC/MDIO、JTAG 的连接、上拉、端接、1.8 V 电平；GPIO 复用有没有冲突 | 原理图对照表 12-1 |
| 14 CAT5 介质 | 中心抽头的接法、75 Ω 和 1000 pF/2 kV；变压器到 RJ45 区域各层的信号地；机壳地周围 0.250 inch 内的图元 | 原理图 + BOM + 变压器数据手册；逐层 `inspectRegion` |
| 15 布局 | 过孔数、拐角、跨分割、差分对间距与线宽之比、保护铜的接地过孔、P/N 长度差、时钟菊花链、电源平面与过孔 | `inspectNet`；`inspectRegion`；`inspectNetRules`；`capture_board_view` |

LAN969x 检查表里约一半的条目是原理图层面的。没有原理图和 BOM 时，这些条目一律是证据不足。

## 第 3 步：逐条对照

打开检查表，一行一行过。每行给出四种结论之一：

| 结论 | 含义 |
|---|---|
| **满足** | 设计符合原文，并且能指出具体的网、段、器件或图元。 |
| **不满足** | 设计与原文相反或超出限值，并且能指出具体的网、段、器件或图元，给出实测值。 |
| **证据不足** | 判断所需的资料没有。写明缺什么。 |
| **不适用** | 这一条的前提在本板不成立，例如不用 DDR、没有分立变压器、不是汽车应用。 |

两份文档共同的规则：

- **区分要求、建议和典型值。** 检查表的“类型”一列标了每条是哪一种。设计偏离建议或典型值时，照实写出数值并注明原文的措辞，不要直接判“不满足”。
- **阻抗需要叠层和场求解器。** 差分 100 Ω、单端 50 Ω 都要用叠层参数计算。只有线宽和线距时写“证据不足”，列出缺的介质厚度、Dk、铜厚。
- **“靠近”“尽量短”“尽量少”没有阈值。** 报告实测距离、长度或数量，结论写“原文未给阈值”。
- **器件数据手册优先。** 两份文档都把自己定位成数据手册的补充。数据手册有不同要求时，以数据手册为准并在报告里写明。

SNLA387 特有的坑：

- **20 mil 和 50 mil 是两档。** 1G 用 20 mil，100M 或 10M 用 50 mil。先确认端口速率再比较。
- **等长的对象没有写死。** MDI 的 20/50 mil 按上下文是同一对内两条线的差；MII 明确要求 RX 与 RX 比、TX 与 TX 比，没有要求 RX 组与 TX 组互比。报告时写明比的是哪几个网。
- **3*w 和 5*w 量的是同层地铜到走线的距离**，不是差分对之间的距离。差分对之间另有 30 mil 的要求，原文没说是边到边还是中心到中心。
- **挖空层数分应用。** 汽车应用：全层挖空是建议，两层挖空是最低要求。标准应用：两层挖空是建议。同时“变压器下方任何层都不应有金属”是另一条，两条都要报。
- **集成变压器的 RJ45 是例外**，它下方允许有金属。先确认连接器型号。
- **原文把 MAC 侧接口统称 MII。** 它没有给 RGMII 时钟延时、SGMII 差分阻抗这类接口专属的数值，这些看 PHY 数据手册。

LAN969x 特有的坑：

- **原文有十几处自相矛盾或疑似排印错误**，检查表末尾有汇总表。最要紧的三处：DDR 走线阻抗三种说法（40–80 Ω、“6–120 Ω”、40–60 Ω）；RGMII 的接口编号和 GPIO 在表 7-1 与表 12-1 里相反；DDR 等长条目列了器件并不存在的字节通道 2–4。遇到这些条目，把几种说法都列出，结论写“原文不一致，以数据手册和参考设计为准”。
- **3 mm、20 ps 是示例，不是限值。** 差分对内偏斜原文只说“必须尽量小”。不要拿 3 mm 当上限判定。
- **3*W 量的是差分对之间的间距**，并且是绝对下限；5*W、10*W 是建议。这与 SNLA387 的 3*w（地铜到走线）不是同一个量。
- **RGMII 的 7 mm 只在组内比。** TX 组与 RX 组之间不需要匹配。2.0 ns 走线延时只在两端都没开内部延时时才需要，要先问软件配置。
- **“不用也要接”的引脚。** 不用 PCIe 时 VDDHS_PCIE、VDDHV_PCIE 仍要上电；不用 DDR 时 VDDPLLDDR 仍要接 1.8 V、DDR_RZQ 仍要经电阻接 VSS；VSSPLL 任何时候都不能接系统地。反过来，不用的 SerDes 必须悬空。
- **第 14、15 节的变压器、ISET、Ref_Rext 条目属于外接 PHY**，原文写明针对 VSC 和 LAN88xx。板上外接的是别家 PHY 时，这些条目不适用。
- **DDR 条目不要和 AM64x 的指南混用。** LAN969x 用 mm 表示偏斜，[review-am64x-ddr-layout](../review-am64x-ddr-layout/SKILL.md) 用 ps 归一化长度，拓扑和限值都不同。

引用原文句子时用知识库取带页码和哈希的出处：

```powershell
python knowledge/kb.py search "千兆 MDI 差分对等长要求多少" --scope ti-ethernet-phy --limit 1
python knowledge/kb.py search "变压器下面能不能铺铜" --scope ti-ethernet-phy --limit 1
python knowledge/kb.py search "RGMII 走线等长多少" --scope lan969x --limit 1
python knowledge/kb.py search "不用 DDR 时电源怎么接" --scope lan969x --limit 1
```

在 Harness 里对应 `kb_search({query, scope})`。范围填错（例如拿别家 PHY 去查这两个范围）时，结果不能当作该器件的依据。

## 第 4 步：回报

一行一条，按下面的格式。表中数字仅示意格式。

| 条目 | 原文内容（类型） | 板上实测 | 结论 | 出处 |
|---|---|---|---|---|
| SNLA387 M2 | 1G 时 MDI 长度匹配在 20 mil 内（建议） | MDI0_P 812.4 mil、MDI0_N 809.1 mil，差 3.3 mil | 满足 | SNLA387 第 2 页 |
| SNLA387 M4 | 差分阻抗典型 100 Ω ±10%（典型值） | 线宽 5 mil、线距 6 mil，无叠层参数 | 证据不足：缺介质厚度、Dk、铜厚 | SNLA387 第 2 页 |
| LAN969x P12 | VSSPLL 不能接系统地（要求） | U1 的 VSSPLL 球在网 GND 上 | 不满足 | DS00005358A 第 4 页 |
| LAN969x D3 | DDR 走线阻抗（建议） | 目标 50 Ω | 原文不一致：第 8 页 40–80 Ω，第 33 页印作 6–120 Ω，第 37 页 40–60 Ω；以数据手册为准 | DS00005358A 第 8、33、37 页 |
| LAN969x L10 | 对内偏斜尽量小（要求，无限值） | S8_TX_P/N 长度差 0.4 mm | 原文未给阈值；3 mm/20 ps 只是示例 | DS00005358A 第 33 页 |

表格之后再写三段：

1. **不满足项**：每项指出网名、器件位号、所在层和位置。
2. **还缺的资料**：合并成一张清单，通常是器件数据手册、叠层表、原理图或 BOM、端口规划和软件配置、仿真报告。
3. **审查范围**：器件料号和位号、用的是哪份检查表、PCB UUID、端口速率和接口类型、审了哪些章节、长度和间距的量法。

## 出处

- TI SNLA387《Ethernet PHY PCB Design Layout Checklist》，2021 年 6 月，官方 PDF 的 SHA-256 为 `6c8682fdb4e3db76352a8d77abec00bcfe4d1b2b84553bf81194aa6f89162b12`。[原文 PDF](https://www.ti.com/lit/an/snla387/snla387.pdf)
- Microchip《LAN969x Hardware Design Checklist》，DS00005358A（2024），官方 PDF 的 SHA-256 为 `4987b738ec399fff3881c3745e346c8ee052ddb91f72233601fa0ee92b9f12da`。[原文 PDF](https://ww1.microchip.com/downloads/aemDocuments/documents/UNG/ProductDocuments/DesignChecklist/LAN969x-Hardware-Design-Checklist-DS00005358.pdf)
- [知识库命令](../../../knowledge/README.md)
