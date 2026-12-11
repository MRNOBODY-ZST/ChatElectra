---
name: review-ddr4-byte-skew
description: 按 TI SPRACU1A 表 2-7，只读复核 AM64x、AM243x DDR4 某一 byte 内 DQ 对所属 DQS 差分对的归一化 PCB 偏斜。适用于已有原理图引脚映射与同版布线报告，需逐位找出超限或缺失证据的工程。
---

# 核对一个 DDR4 byte 的 DQ–DQS 偏斜（DRS37）

## 这个 Skill 做什么

只查一条规则：TI SPRACU1A 表 2-7 的 **DRS37**，同一个 byte 里每条 DQ 相对所属 DQS 差分对的偏斜，绝对值不超过 **2 ps**。

你把板子的引脚映射和布线报告里的数值整理成一份 JSON，交给检查器 `kb_check_ddr4_skew`，它逐位比较并返回结论。检查器不读板、不算延时，只核对你给的数字和身份信息。

要审 DDR 的其他规则（叠层、旁路电容、CK/ADDR_CTRL、过孔数、间距、LPDDR4），用 [review-am64x-ddr-layout](../review-am64x-ddr-layout/SKILL.md)。

## 开始前必须有的三样东西

| 需要什么 | 从哪里来 | 没有时怎么办 |
|---|---|---|
| **处理器和 SDRAM 的身份**：位号、完整料号、SDRAM 位宽和数量 | 本板 BOM 的具体文件版本和行 | 停下来问用户要 BOM |
| **引脚映射**：本 byte 的 8 条 DQ 和 DQS+、DQS− 各自接到处理器哪个球、SDRAM 哪个球 | 原理图网表或引脚映射报告 | 停下来问用户要原理图网表。只有网名不够 |
| **偏斜报告**：同一板版本上，每条 DQ 相对所属 DQS **差分对**的归一化 PCB 偏斜，单位 ps | EDA 的等长或延时报告 | 见下面“报告不符合要求时” |

适用范围只有：AM64x 或 AM243x，DDR4，单 rank，1 只 x16 或 2 只同料号 x8（表 2-1），数据线点对点直连，目标 byte 已使用。

## 第 1 步：整理引脚映射

逐位写出处理器 DQ0–7（byte 0）或 DQ8–15（byte 1）接到本 byte 对应 SDRAM 的哪个球，再写出 DQS+、DQS− 两端。

注意两点：

- 用 2 只 x8 时，处理器的 DQ8 接的是**第二只** SDRAM 自己的 DQ0。按实际器件和球号填，不要按处理器的位号去猜 SDRAM 的位号。
- DDR4 允许 byte 内数据位交换，所以 SDRAM 一侧的 DQ 编号可能与处理器不一致。这是允许的，照实填写。

在 LCEDA 活动工程里按项目约定绑定 session 和 PCB UUID，用 `inspectNet` 核对每个目标网的端点确实落在这两个器件的这些焊盘上。

## 第 2 步：从报告里取偏斜

对每条 DQ，从报告里取它相对所属 DQS 差分对的偏斜，并记下四件事：

1. 数值，**照报告原样**，保留精度和正负号。
2. 这一行在报告里的位置（表名、行号）。
3. 报告对“偏斜”的定义和参考编号。
4. 符号方向：DQ 减 DQS 对，还是 DQS 对减 DQ，还是报告只给了绝对值。

“归一化”的意思是带状线等效长度换成 ps：外层（微带线）段长除以 1.1，加上内层（带状线）段长，再按 5 mil = 1 ps 换算。**检查器只接收报告已经给出的归一化 ps**，不替你换算。

### 报告不符合要求时

下面这些情况都**不能**拿来对 DRS37，要告诉用户缺什么：

| 手里只有 | 为什么不行 |
|---|---|
| 每个网的 PCB 总铜长，没有分内外层 | 不能做速度补偿，换不成归一化 ps |
| DQS+、DQS− 各自的单端延时 | 表 2-7 的参考是差分对，不是某一条腿 |
| 跨 byte 的比较 | DRS37 只在 byte 内成立，原文不要求也不建议跨 byte 匹配 |
| 含封装、die 内延时的 die-to-die 结果 | 表 2-7 计的是 PCB 走线 |
| 眼图或温度扫描结果 | 不是长度偏斜 |

## 第 3 步：调用检查器

调用知识服务的 `kb_check_ddr4_skew({observation})`。`observation` 的字段如下，完整样例见[合成示例 JSON](../../../knowledge/examples/ddr4-drs37.synthetic.json)。

| 字段 | 填什么 |
|---|---|
| `boardId`、`boardRevision` | PCB UUID 和固定的板版本 |
| `bomReport` | BOM 文件的版本和器件所在行 |
| `pinMapReport` | 原理图网表或引脚映射报告的位置 |
| `controller` | `ref`、`part`、`family`（`AM64x` 或 `AM243x`） |
| `memory` | `type: "DDR4"`、`ranks: 1`、`devices` 数组，每项 `ref`、`part`、`widthBits` |
| `dataTopology` | `"point-to-point"` |
| `byte` | `0` 或 `1` |
| `dqs` | `id`、`byte`、`dramRef`，以及 `plus`、`minus` 各自的 `net`、`controllerBall`、`dramBall` |
| `dq` | 8 项，每项 `bit`、`net`、`controllerBall`、`dramRef`、`dramBall` |
| `timing` | `report`、`boardId`、`boardRevision`、`basis: "ti-stripline-equivalent-pcb"`、`unit: "ps"`、`measurement`、`direction`、`referenceId`、`referenceDefinition`、`rows` |
| `timing.rows` | 8 行，每行 `net`、`dqsPair`、`referenceId`、`sourceRow`、`skewPs` |

填写要求：

- `skewPs` 用**十进制字符串**，例如 `"-0.875"`，保留报告的精度和正负号。
- `direction` 取 `dq-minus-pair`、`pair-minus-dq`，或报告只给绝对值时取 `magnitude`。
- 不知道的字段照实留空或写 `unknown`，不要编。检查器会把它列为缺项。
- 检查器只用料号前缀核对处理器家族。料号和封装是否正确要由 `bomReport` 指向的 BOM 保证。

命令行用同一个检查器，可以先用合成示例熟悉输入输出：

```powershell
python knowledge/kb.py check ti.ddr4-byte-skew --input knowledge/examples/ddr4-drs37.synthetic.json
```

这份示例是合成数据，不代表任何实板。

## 第 4 步：读结果

`status` 有四种：

| `status` | 含义 | 你该怎么报 |
|---|---|---|
| `within_reported_limit` | 8 条 DQ 的报告绝对值都不超过 2 ps | 报通过，并给出最大值 |
| `outside_reported_limit` | 至少一条超过 2 ps | 列出每条超限线的位号、网名和带符号原值 |
| `unknown` | 有缺项或相互矛盾的记录 | 把检查器返回的缺项逐条转给用户 |
| `inapplicable` | 处理器或拓扑不在该表的范围内 | 说明哪一点不符，不给出通过或不通过 |

从结果里取这几个字段：

- **允许上限**：`rule.inclusiveMaxAbsPs`（等于 2，含边界，正负 2 ps 都算在限内）。
- **本 byte 最大绝对偏斜**：`reportedPeak.absoluteSkewPs`，对应的位号在 `reportedPeak.bits`。
- **逐位明细**：`rows` 里每行的 `bit`、`net`、两端球号、`skewPs`、`absoluteSkewPs`、`sourceRow`、`withinLimit`。

## 第 5 步：回报

交付内容：

1. 审的是哪块板、哪个版本、哪个处理器、哪个 byte、哪一对 DQS。
2. 一张 8 行的表：位号、网名、处理器球、SDRAM 位号与球、报告原值（带符号）、绝对值、是否在限内、报告行号。
3. 允许上限和本 byte 最大绝对偏斜。
4. 超限位或缺项。
5. 出处：SPRACU1A 第 20 页，表 2-7 和脚注 2、3、10。

通过 DRS37 **不等于** DDR 布局通过。同一张表里的 DQS 正负腿 0.4 ps（DRS36）、过孔数（DRS38、DRS39）、间距（DRS310–313），以及位交换限制和 DM，都要另外检查。[TI 指南第 20 页](https://www.ti.com/lit/an/spracu1a/spracu1a.pdf#page=20)
