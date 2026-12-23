# UltraScale / UltraScale+ / Zynq UltraScale+ 的存储器接口布局 · 取证与出处

| 检查表部分 | 需要的证据 | 来源 |
|---|---|---|
| 基准叠层、换叠层调整 | 实际叠层、各段线宽对应的阻抗、内层每英寸传输延迟 | 板厂叠层表和场求解结果，由工程师提供；`inspectBoard` 读铜层清单 |
| 通用准则 1、5、7 | 每个网的分段长度、FPGA 封装延迟、传输延迟 | `inspectNet` 逐网读线段并沿 `cursor` 取完；封装延迟由工程师提供 |
| 通用准则 2、18 | FPGA 下方引出区的线宽、焊盘间走几条线、走线相对过孔空隙的位置 | `inspectRegion` 取 BGA 区域各层；`capture_board_view` 看图 |
| 通用准则 9、10、11 | 每个网各段所在层、过孔坐标；信号过孔 50 mil 内的地过孔 | `inspectNet`；`inspectRegion` 在过孔周围取地网过孔 |
| 通用准则 13、14、21、22 | VREF 引脚接法、系统时钟端接、VTT 端接电阻与电容的配比和位置、DIMM 旁路电容 | 原理图和 BOM；`inspectBoard` 读器件坐标 |
| 通用准则 15、16、17 | 走线下方参考层是否完整、有无分割、到平面边缘和空洞的距离 | `inspectRegion` 限定参考层，取铺铜和挖空 |
| 通用准则 19、20、23 | 存储器和 FPGA 周围的接地缝合过孔、器件摆放 | `inspectRegion`、`inspectBoard`；对照原图 |
| 各接口的连接矩阵和端接 | 端接电阻值、接到哪个电源；ZQ、VRP、reset_n、ALERT_N、ODT 的接法 | 原理图和 BOM |
| 各接口的 L0、L1、L2…走线表 | 每个网按拓扑图分段后的长度、线宽、层、到邻线的间距、过孔数 | `inspectNet`；`inspectNetRules` 读线宽和间距规则；`inspectRegion` 量邻线间距 |
| 各接口的总长和偏差表 | 每个网的总长（含 P0）、组内最长和最短、差分对内差 | `inspectNet` 的分段长度加封装延迟；或 EDA 的等长报告 |
| 附录 A | 三个速率和要放宽的偏差项 | 工程师提供 |

## 出处

AMD/Xilinx UG583《UltraScale 架构 PCB 设计用户指南》v1.19，2020 年 9 月 2 日，简体中文版，第 2 章（第 46–141 页）和附录 A（第 284–291 页）。本机 PDF 的 SHA-256 为 `68ad50406415467b4b2c988958137bd8cbaa9855c3fc061f14583a2313bc6dc7`。[原文](https://docs.amd.com/r/zh-CN/ug583-ultrascale-pcb-design)

用 `ultrascale-memory` 限定 [知识库](../../../../knowledge/README.md) 的检索范围。用 `kb_search`、`kb_show` 核引文、页码和哈希。
