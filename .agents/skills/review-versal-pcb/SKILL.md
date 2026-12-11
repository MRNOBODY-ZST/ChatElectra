---
name: review-versal-pcb
description: 按 AMD UG863 (v1.12)《Versal 自适应 SoC PCB 设计用户指南》只读审查 Versal 自适应 SoC 的板级设计。覆盖配电与去耦方法、远程感测线、DDR4/DDR5/LPDDR4/LPDDR5/RLDRAM3/QDR-IV 的阻抗、长度、间距、过孔和偏差限值，PMC 专用管脚与 MIO、MIPI、MMI 接口规则，以及封装移植检查，逐条给出板上实测、表号页码和还缺的资料。
---

# 审查 Versal 自适应 SoC 的 PCB 设计

## 这个 Skill 做什么

把 AMD UG863 (v1.12) 的每一条规则对照到当前原理图和板子上，输出“条目 → 板上实测 → 结论 → 表号与页码”。全程只读，不改板。

**只适用于 AMD Versal 自适应 SoC。** 这里的 DDR 数值不能与 UltraScale/UltraScale+ 的数值混用（那是 review-ultrascale-memory 的范围），也不能与 TI AM64x 的数值混用（见 [review-am64x-ddr-layout](../review-am64x-ddr-layout/SKILL.md)）。三份文档的阻抗目标、偏差定义、是否计入封装延迟都不同。

逐条检查表分五册，**开始审查前先读用得到的那几册**，本文件只讲流程。

| 分册 | 内容 | 原文页 |
|---|---|---|
| [references/ug863-pds.md](references/ug863-pds.md) | 第 1、2 章：电源轨、VID、未用 bank、去耦方法、目标阻抗、平面电阻、远程感测线、VCCINT 与 VCC_RAM 降噪 | 4–21 |
| [references/ug863-memory.md](references/ug863-memory.md) | 第 3 章：所有存储器接口的 24 条必需准则、参考材料、DDR4、LPDDR4/4x、RLDRAM3、QDR-IV、HBM2e | 22–36、51–84 |
| [references/ug863-ddr5.md](references/ug863-ddr5.md) | 第 3 章：DDR5、LPDDR5/5x，以及四种 DDR 接口的差别速查 | 37–51 |
| [references/ug863-interfaces.md](references/ug863-interfaces.md) | 第 4 章：PMC 专用管脚、RGMII、I2C、MIPI C-PHY/D-PHY、UFS、OSPI、QSPI、eMMC、SD、SelectMAP、SPI、USB 2.0/3.2 等 | 85–107 |
| [references/ug863-migration-materials.md](references/ug863-migration-materials.md) | 第 5 章封装移植检查、附录 A 材料与插入损耗表 | 108–118 |

本 Skill 只审，不布线。ChatElectra 的路由器（[route-selected-nets](../route-selected-nets/SKILL.md)）不布差分对、时钟、受控阻抗和等长网络。存储器、MIPI、USB、收发器这些网只能在这里核对，不能交给它去改。

## 什么时候不要用

| 情况 | 去哪里 |
|---|---|
| 器件是 UltraScale、UltraScale+、Zynq UltraScale+ | 用 review-ultrascale-memory。UG863 的数值不适用。 |
| 处理器是 TI AM64x、AM243x | [review-am64x-ddr-layout](../review-am64x-ddr-layout/SKILL.md) |
| 只想看 BGA 出线、过孔阵列、狗骨与盘中孔 | 用 review-bga-fanout。UG863 只在参考资料里列了 UG1099，正文没有出线规则。 |
| 要审 GTY、GTYP、GTM 收发器差分对的阻抗、损耗、交流耦合电容 | 做不到。UG863 把收发器整体交给 AM002，本地库没有那份文档。 |
| 要每条电源轨的电容数量、容值清单 | 做不到。UG863 不给固定数量，数量来自 Power Design Manager（PDM）。拿到 PDM 结果后可以核对板上是否照做。 |
| 存储器是 DDR3、DDR3L、QDR-II+ | 不适用。UG863 的 Versal 存储器列表里没有它们。 |
| 要查没有器件专用指南的通用高速规则 | [lookup-pcb-knowledge](../lookup-pcb-knowledge/SKILL.md) |
| 要算眼图、时序裕量、PDN 阻抗曲线 | 做不到。本 Skill 只核对布局规则，并检查用户是否提供了原文要求的仿真报告。 |

## 第 1 步：确认审的是什么

缺哪项就问用户，不要猜。

1. **器件**：完整料号（系列、器件、封装，如 XCVM1802-VFVC1760）和位号。确认是 Versal 自适应 SoC。是否第二代 AI Edge 或 Prime（决定 MMI USB、UFS 小节是否适用）。是否 SSI 器件（决定多 REF_CLK、GT_RCAL 条目）。
2. **审哪些部分**：配电、存储器（哪一种、组件还是 DIMM、几只、单列还是双列、是否蛤壳或管脚高效型）、哪些 MIO/MIPI/MMI 接口、是否要做封装移植检查（另一个目标器件是什么）。
3. **叠层表**：层数、每层用途、介质厚度、Dk、Df、铜厚、成品板厚、板材牌号。桥接读不到这些。存储器规则里的 `H`、阻抗、板厚门限、背钻都依赖它。
4. **原文要求的外部输入**，它们都不在本地知识库：
   - Power Design Manager（PDM）工程或导出结果：去耦数量、电流、合轨方案、上电顺序。
   - 器件的 Versal 数据手册：电压范围、最大存储器速率、PSIO 电平、接口时序参数。
   - 《Versal 自适应 SoC 原理图审查检查表》XTP546 的填写结果。
   - Vivado 导出的 I/O 端口 CSV：每个管脚的封装延迟。所有存储器偏差和 MIPI 偏差都要它。
   - 做移植检查时要 AM013；审 MIPI 片上端接时要 AM010；审启动模式时要 AM011。
   - 钻孔表和背钻表：LPDDR5/5x、UFS、USB 3.2 的背钻或盲孔条目要它。
   - 有违例时的信号完整性仿真报告、PDN 仿真报告。

   任务书里提到的 EMPP 工具 XTP667 在 UG863 v1.12 全文中没有出现。用户若有这份工具的结果，按用户提供的附加资料记录，不要说成 UG863 的要求。

## 第 2 步：取证

先绑定 session 和 PCB UUID。坐标单位是 mil，与原文的长度单位一致。

| 检查表部分 | 需要的证据 | 来源 |
|---|---|---|
| 配电：电源轨、未用 bank、VID（表 1、表 2） | 每个 VCCO、VCC 管脚接哪条轨，电压多少；稳压器型号 | 原理图、BOM、数据手册 |
| 配电：去耦数量与位置 | 各电源轨上电容的位号、容值、封装、坐标 | BOM；`inspectBoard` 的器件位置；数量基准来自 PDM |
| 配电：平面电阻、平面颈缩 | 电源层在 BGA 区域的铺铜形状、过孔反焊盘；铜厚 | `inspectRegion` 逐层取铺铜；铜厚来自叠层表 |
| 配电：感测线 | 感测网的线段、所在层、0 Ω 电阻位置、落在哪颗球 | `inspectNet`、`inspectBoard` |
| 存储器通用准则 G2–G10、G14–G16、G24 | 每个网的线段所在层、过孔坐标；参考层的挖空和分割；信号过孔 50 mil 内的地过孔；300 mil 内的 0.1 µF | `inspectNet` 沿 `cursor` 取完；`inspectRegion` 取参考层和过孔 |
| 存储器物理规则表（表 8、13、18、24、27、31） | 每个网的 PCB 长度、过孔数、用到的层；相邻走线间距；阻抗 | `inspectNet`；`inspectRegion`；`inspectNetRules` 读线宽和间距规则；阻抗要叠层加场求解 |
| 存储器偏差表（表 10、14、20、21、25、28、29、32、33） | 每个网的板上延时加封装延迟 | EDA 等长报告或 `inspectNet` 分段长度；Vivado CSV |
| 存储器端接（表 7、11、15、22、26、30） | 端接电阻阻值、接到哪条轨、在链上的位置 | 原理图；`inspectNet` 确认位置 |
| PMC 专用管脚、MIO 接口 | 上拉、下拉、串联电阻；各信号对时钟的线长差；RTC 走线长度 | 原理图；`inspectNet` |
| MIPI、UFS、USB（表 34–39） | 走线是否全在内层、间距与线宽之比、对内长度差、过孔数、地过孔 | `inspectNet`、`inspectRegion`；阻抗和插入损耗要叠层与仿真 |
| 封装移植 | SoC 周围器件到较大封装外框的间隙；保留感测管脚是否悬空 | `inspectBoard`、`inspectRegion`、`inspectNet`；兼容关系查 AM013 |
| 版面截图 | 存储器区域、端接排、SoC 下方过孔 | `capture_board_view` |

## 第 3 步：逐条对照

打开对应分册，一行一行过。每行给出四种结论之一：

| 结论 | 含义 |
|---|---|
| **满足** | 实测在限值内，并且能指出具体的网、段或器件。 |
| **不满足** | 实测超出限值，并且能指出具体的网、段或器件，给出实测值和超出量。 |
| **证据不足** | 判断所需的资料没有。写明缺什么。 |
| **不适用** | 这一条的前提在本板不成立，例如 DIMM 接口没有板上 VTT 端接，不做移植就没有飞行时间差。 |

这份文档特有的易错点：

- **偏差必须计入封装延迟。** 所有存储器偏差表的注 1 和 MIPI 表的注 2 都这样写。只有板上线长时，偏差类条目一律“证据不足：缺 Vivado 导出的管脚封装延迟”。封装延迟有最小和最大值时取中点。
- **偏差是 ps，原文不给 ps 与 mil 的换算系数。** 只给了 T_PD = √DK ÷ c。用本板叠层的 Dk 换算，并在回报里写出用的 Dk。不要借用 TI 文档的“除以 5”规则。
- **最小值、最大值都是负数的行不是笔误。** DDR4 组件“地址到时钟”是 −34、−50 ps，意思是地址线比时钟短 34 到 50 ps。DDR4 DIMM 是 ±8 ps，DDR5 是 ±50 ps。三者不能互换。
- **目标栏是“-”的行比的是 P 与 N。** 最大 2 ps，不分谁快谁慢。
- **“时钟到 DQS”是窗口，逐器件判。** DDR4、DDR5 组件是 −149 到 +1796 ps，DIMM 是 ±150 ps。不要拿最远器件和最近器件互比。
- **LPDDR5 的“数据到 RDQS”是 0 到 +80 ps**，单边；“数据到 WCK”才是 ±50 ps。
- **间距用 H 表示，器件下方有例外值。** H 是走线到最近地层的距离，要叠层表。只有间距的 mil 数时写“证据不足”。原文没说边到边还是中心距，回报时写明量法。
- **器件下方的阻抗允许更高。** DDR4、DDR5、RLDRAM3、QDR-IV 是 60 Ω 单端、120 Ω 差分；LPDDR5/5x 是 55 Ω、100 Ω；LPDDR4/4x 原文未给。出线区阻抗偏高先对照这一条。
- **阻抗需要叠层和场求解。** 只有线宽时写“证据不足”。
- **“必须遵循”带放宽条件。** 各存储器小节都说：有个别违例时要用系统级通道信号完整性仿真评估取舍。超限并且用户有仿真报告时，结论写“超出准则，需核对仿真报告”，不要直接判不满足。
- **盲孔或背钻：LPDDR5/5x 是要求，LPDDR4/4x 和 DDR5 是建议，DDR4 原文未提。** 不要把建议升级成要求。
- **DDR4 的 VTT 端接只属于组件接口。** DDR5、LPDDR4、LPDDR5 的 CAC 在板上没有 VTT 端接，靠 ODT。
- **DDR4 板厚两个说法并存。** 正文门限是 131 mil，表 19 的列界是 100、145、275 mil。两处都引，不要只挑宽的一个。
- **第 4 章的偏差多数是“应”，属于建议**，而且原文没有说明是否计入封装延迟。建立/保持公式里的时序参数全部在数据手册里，没有数据手册时写“证据不足”。
- **电容数量不能凭经验判。** UG863 不给数量表。没有 PDM 结果时，去耦数量一栏只能写“证据不足：缺 PDM 导出”。
- **附录 A 的损耗表是典型值，且没有说明走线结构。** 可以用来粗估，不能用来判定“奈奎斯特频率下插入损耗小于 6 dB”满足。
- **中文版有几处明显的翻译或排版问题**，分册里已逐处标出（例如表 9 标题“HAS”、HSCL/HSDA 的“工作频率 1.0 V”、SD 一节的“Zynq MPSoC/RFSoC”、表 38 的“间距 < 0.5 mm”）。原文第 1 页声明以英文版为准，遇到这些条目时提示用户核对英文 UG863。

引用原文句子时用知识库取带页码和哈希的出处：

```powershell
python knowledge/kb.py search "Versal DDR4 数据线和地址线最长能走多少" --scope versal-pcb --limit 1
python knowledge/kb.py search "LPDDR5 一定要背钻吗" --scope versal-pcb --limit 1
python knowledge/kb.py search "远端采样线要不要串 0 欧电阻" --scope versal-pcb --limit 1
```

在 Harness 里对应 `kb_search({query, scope})` 和 `kb_show({id})`。核对表头和脚注时直接打开 `amd-ug863.pdf#page=N`。更多检索方式见 [lookup-pcb-knowledge](../lookup-pcb-knowledge/SKILL.md)。

## 第 4 步：回报

一行一条，按下面的格式。表中数字仅示意格式。

| 条目 | 原文限值（类型） | 板上实测 | 结论 | 出处 |
|---|---|---|---|---|
| 表 18 数据/选通最大长度 | ≤ 5500 mil（要求） | DDR4_DQ13 板上 4120 mil | 满足 | 第 56 页 |
| 表 20 数据到 DQS | −100 至 +100 ps，含封装延迟（要求） | Byte1 各 DQ 板上延时已知，缺封装延迟 | 证据不足：缺 Vivado I/O 端口 CSV | 第 59 页，注 1 |
| G9 换层缝合过孔 | 信号过孔 50 mil 内有地过孔（要求） | DDR4_A7 在 (3120, 1840) 的过孔，最近地过孔 78 mil | 不满足 | 第 23 页 |
| 表 13 注 5 | LPDDR5/5x 要求盲孔或背钻（要求） | 通孔板，未见背钻表 | 证据不足：缺背钻表 | 第 50 页 |
| ETH1 | TX 数据对 TX_CLK 偏差在 50 ps 内（建议） | 最大线长差 310 mil，按 Dk 3.7 约 50.6 ps | 超出建议值，原文未说明是否计封装延迟 | 第 87 页 |

表格之后再写三段：

1. **不满足项与超出准则项**：每项指出网名、段、器件位号和坐标，并说明原文是要求还是建议。
2. **还缺的资料**：合并成一张清单，按 PDM、数据手册、XTP546、Vivado CSV、叠层表、背钻表、仿真报告、AM 系列手册分类。
3. **审查范围**：器件料号、存储器类型与拓扑、PCB UUID、审了哪些分册和章节、ps 换算用的 Dk 与封装延迟来源、间距的量法。

## 出处

AMD UG863 (v1.12)，2026 年 6 月 16 日，《Versal 自适应 SoC PCB 设计用户指南》简体中文版，共 127 页，官方 PDF 的 SHA-256 为 `ebb7b528662fc3f23e9a99c7765cd11117fadc04915599d5b3d503e0217d8b41`。中文版是译本，与英文版冲突时以英文版为准。[原文](https://docs.amd.com/r/zh-CN/ug863-versal-pcb-design) · [知识库命令](../../../knowledge/README.md)
