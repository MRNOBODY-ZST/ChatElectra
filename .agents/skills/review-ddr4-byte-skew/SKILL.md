---
name: review-ddr4-byte-skew
description: 只读核 TI AM64x/AM243x 单个 DDR4 byte 的 DRS37。按同版引脚映射和报告中 DQ 对 DQS 差分对的归一化 PCB 偏斜逐位查 ±2 ps。
---

# 核对一个 DDR4 byte 的 DQ–DQS 偏斜（DRS37）

依据 [TI SPRACU1A p.20 表 2-7，注 2、3、10](https://www.ti.com/lit/an/spracu1a/spracu1a.pdf#page=20)，只查 DDR4 单 rank、单 x16 或两只同料号 x8、数据点对点且已用的 byte。其他规则见 [AM64x DDR 审查](../review-am64x-ddr-layout/SKILL.md)。

## 先核报告身份

1. 用 BOM 查位号、料号、宽度和数量。网表核本 byte 的 8 条 DQ 与 DQS± 两端球号。byte 0 取 DQ0–7，byte 1 取 DQ8–15。两只 x8 时第二只本地编号从 DQ0 开始，允许 byte 内位交换，不能由网名推断。在线绑定 session、PCB UUID，`inspectNet` 复核端点。
2. 只接收同版报告已有的**每条 DQ 相对所属 DQS 差分对**归一化 PCB 偏斜 ps。报告口径为 (外层 mil ÷ 1.1 + 内层 mil) ÷ 5。保留精度、符号、方向、参考定义和原行号。总铜长、单腿、跨 byte、含封装或 die 的延时及眼图均不能替代。
3. 按[字段表和命令](references/observation.md)调用 `kb_check_ddr4_skew({observation})`。它只比对输入的数值和身份，不读板或换算。缺资料列出缺项，勿用[合成数据](../../../knowledge/examples/ddr4-drs37.synthetic.json)补齐。

## 逐位报告

给板号、版本、byte、DQS、`rule.inclusiveMaxAbsPs`（±2 ps 含边界）、`reportedPeak.absoluteSkewPs` 和 `reportedPeak.bits`。按 `rows` 列位号、网、两端球号、原值、绝对值、出处行和 `withinLimit`。

`within_reported_limit` 仅代表 8 位均在限内。`outside_reported_limit` 逐位列超限，`unknown` 报缺项或矛盾，`inapplicable` 说明范围。DQS 两腿 0.4 ps、过孔、间距、位交换和 DM 另核。
