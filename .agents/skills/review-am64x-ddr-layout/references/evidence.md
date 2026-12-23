# AM64x / AM243x 的 DDR 布局 · 取证与出处

| 章节 | 需要的证据 | 来源 |
|---|---|---|
| 1.3 叠层 | 层数、信号层数、参考层是否与信号层直接相邻、参考层有无切缝 | `inspectBoard` 的铜层清单；`inspectRegion` 限定参考层，取 DDR 区域内的铺铜和非地图元；叠层表由工程师提供 |
| 1.4 旁路电容 | 每只电容的位号、封装、容值、中心坐标；最近的电源或地球坐标；电容焊盘到过孔的线长；每只电容的过孔数 | BOM 与原理图；`inspectBoard` 的器件坐标；`inspectNet` 读 VDDS_DDR 和地网在电容附近的线段与过孔 |
| 2.5 / 3.5 摆放 | 处理器与 SDRAM 的位置关系 | `inspectBoard`。x1、y1 等尺寸的起止点只画在原文图 2-3、图 3-2 里，先看图再量 |
| 2.6 / 3.6 禁布区 | DDR 区域内各层有哪些非 DDR 网络 | `inspectRegion` 逐层取 DDR 区域 |
| 2.10 VREF | VREFCA 线宽、各连接点附近的 0.1 µF | `inspectNet` |
| 2.13 / 2.14 / 3.11 / 3.12 拓扑 | 每个网连到几个焊盘、走线顺序、有无分叉 | `inspectNet` 的线段端点和焊盘 |
| 2.15 / 2.16 / 3.13 / 3.14 走线规格 | 每个网、每一段的长度和所在层；过孔数；相邻走线中心距 | `inspectNet` 逐网读取并沿 `cursor` 取完；或 EDA 的等长报告 |
| 2.17 / 3.15 位交换 | 处理器引脚与 SDRAM 球的对应 | 原理图网表 |

## 出处

TI SPRACU1A，2021 年 6 月修订版，官方 PDF 的 SHA-256 为 `2e070dcb654ee57e5614a22ddad0ccb6873fd90c805308aa8ac39a77b4bf7bb0`。[原文 PDF](https://www.ti.com/lit/an/spracu1a/spracu1a.pdf)

用 `am64x-am243x-ddr4`、`am64x-am243x-ddr-board`、`am64x-am243x-lpddr4` 限定 [知识库](../../../../knowledge/README.md) 的检索范围。用 `kb_search`、`kb_show` 核引文、页码和哈希。
