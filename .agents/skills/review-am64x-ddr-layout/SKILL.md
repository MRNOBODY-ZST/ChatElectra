---
name: review-am64x-ddr-layout
description: 按 TI SPRACU1A 只读核 AM64x、AM243x 的 DDR4/LPDDR4 拓扑、叠层、去耦、分段长度、偏斜和位交换。
---

# 审查 AM64x / AM243x 的 DDR 布局

按 [SPRACU1A 表 2-1、3-1 和脚注](references/spracu1a.md)核控制器及内存完整料号。DDR4 为 1 只 x16 或 2 只同料号 x8，LPDDR4 为 1 只单通道，其他组合不在本指南支持范围。LPDDR4 的 CK 与 ADDR_CTRL 要点对点且无端接，禁止位交换。DDR4 可在 byte 内交换数据位，以网表核每个 DDR0_ 引脚和 SDRAM 球。

查 DDR 实板走线时按[逐字节和逐负载路径](../review-highspeed-layout/references/ddr-checks.md)定位几何代价，限值和报告口径仍用本平台资料。

在线核 session 和 PCB UUID。按[逐章取证表](references/evidence.md)查实际分层、端点、拓扑、旁路、禁布区和电源。对照同版原始 PDF 页图核图 2-3、3-2 的尺寸基准与表注。`kb_pdf_page` 仅取已导入工程文档的物理页文本，缺图时标未核。

## 匹配判据

- 带状线等效 ps = (外层微带 mil ÷ 1.1 + 内层带状线 mil) ÷ 5。每条路径按层取全，不算孔筒，过孔数和数量差另核。仅有全网总长不能换算，归一化结果也不证明 PHY 时序或眼图。
- 表 2-6 每个 ADDR_CTRL 对 CK 比 A1+A2、A3、AS、AT 各适用段，再比到每只 SDRAM 的总和。AT 的 75 ps、14 ps 是典型值。表 2-7 DRS37 只比同 byte 内 DQ 与所属 DQS 对，已有报告用[逐位检查器](../review-ddr4-byte-skew/SKILL.md)。
- 近端 4w、3w 中心距可在累计不超过 500 mil 内收至 2w。长度、孔数放宽按具体脚注核 SI 或三维分析。40 Ω 单端、80 Ω 差分为典型值，按项目目标 ±10% 核叠层和场求解结果。

逐项列网段、端点、层、数值、超出量、表号页码和满足／不满足／证据不足／不适用，单列典型值偏差及待核报告。
