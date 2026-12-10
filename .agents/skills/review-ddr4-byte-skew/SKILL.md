---
name: review-ddr4-byte-skew
description: 按 TI SPRACU1A 表 2-7，只读复核 AM64x、AM243x DDR4 某一 byte 内 DQ 对所属 DQS 差分对的归一化 PCB 偏斜。适用于已有原理图引脚映射与同版布线报告，需逐位找出超限或缺失证据的工程。
---

# 核对一个 DDR4 byte 的 DRS37

从 BOM 和原理图确定控制器完整型号、位号、单 rank 的 DDR4 器件配置与引脚映射。`bomReport` 指向该板 BOM 的文件版本及器件行，控制器型号与封装需由此核实；工具只核对料号前缀与所报家族。表 2-1 列出一只 x16 或两只同料号 x8 组成的 16 位接口。目标 byte 必须已使用，数据点对点直达。取 PCB UUID 和固定板版，记下原理图网络表或引脚映射报告的位置。在 LCEDA 活动工程按项目约定绑定 session 与板 UUID，核对目标网和每条网的端点。仅有线名或 PCB 总铜长时，报告缺少的引脚或计时信息。

1. 逐位映射控制器的 DQ0–7 或 DQ8–15 到本 byte 对应 DRAM 的实际 ball，同时映射 DQS+、DQS− 的两端。双 x8 时控制器 DQ8 可以接到第二只器件本地的 DQ0。按实际引脚归属填写，保留原理图证据。
2. 从同板同版本的报告取得每条 DQ 相对所属**差分对**的 PCB 偏斜，注明参考编号、定义、符号方向和每项在报告中的位置。表 2-7 采用归一化 PCB 走线，按指南从长度换算时，带状线等效长度为带状线总长加微带线总长除以 1.1，5 mil 等效长度对应 1 ps。此工具接收报告已给出的归一化 ps。只有 DQS 两条单端延时、跨 byte 比较、未分解的 die-to-die 结果或温度眼图时，无法据此定义表中的配对参考。
3. 调用知识服务的 `kb_check_ddr4_skew({observation})`。用十进制字符串填写每行 `skewPs`，保留原报告精度、正负号和行号。`direction` 可为 `dq-minus-pair`、`pair-minus-dq` 或无符号的 `magnitude`。CLI 和 MCP 共享检查器。合成示例可以从工程根目录运行，并用作输入结构参考。[示例 JSON](../../../knowledge/examples/ddr4-drs37.synthetic.json)

```powershell
python knowledge/kb.py check ti.ddr4-byte-skew --input knowledge/examples/ddr4-drs37.synthetic.json
```

交付所查板版、控制器、byte、DQS 对、每条 DQ 两端与报告值、超限位和出处。表格的“允许上限”取 `rule.inclusiveMaxAbsPs`，“本 byte 最大绝对偏斜”取 `reportedPeak.absoluteSkewPs`，带上 `reportedPeak.bits` 中的位号。每条超限位保留原报告的带符号数值。

`within_reported_limit` 表示所给八条 DQ 的报告绝对值均不超过 2 ps。`outside_reported_limit` 列明超限线。`unknown` 回传缺项或相互冲突的记录，`inapplicable` 表示已识别的控制器或拓扑超出该表。DRS36 对正负腿的 0.4 ps、DM、位交换限制及完整读写时序均需单独检查。[TI 指南第 20 页，表 2-7 和脚注 2、3、10](https://www.ti.com/lit/an/spracu1a/spracu1a.pdf#page=20)
