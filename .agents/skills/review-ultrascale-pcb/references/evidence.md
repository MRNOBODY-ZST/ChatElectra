# UltraScale / UltraScale+ / Zynq UltraScale+ 的 PCB 设计 · 取证与出处

| 检查表章节 | 需要的证据 | 从哪里拿 |
|---|---|---|
| pds 第 2–4 节 去耦数量 | 每条电源轨上各容值电容的只数；每个 I/O bank 的电容；哪些轨共用平面 | 原理图 + BOM 逐轨清点；`inspectNet` 读电源网上的焊盘确认电容确实接在该轨 |
| pds 第 5 节 摆放 | 每只电容的封装、所在面、中心坐标；FPGA 中心和外框 | `inspectBoard`；距离按 1 英寸 = 1000 mil 换算 |
| pds 第 6 节 VCC_PSDDR_PLL | 磁珠和电容的料号；BGA 球到 0603 电容的铜是平面还是走线，宽度和长度 | BOM；`inspectNet` 读线段和过孔；`inspectRegion` 取该网铺铜 |
| pds 第 7 节 VCCINT_VCU | 是否独立供电；表 1-12 的电容；平面最窄处宽度；相邻层是否为地 | 原理图 + BOM；`inspectRegion`；`inspectBoard` 的层清单 + 叠层表 |
| pds 第 9 节 电源整合 | 每个调节器带的轨；ADC 和 PLL 轨的滤波 | 原理图 |
| pds 第 10 节 最大电流 | XPE 估算的 VCCINT 电流 | 工程师提供 XPE 报告 |
| rfsoc 布线 | 模拟对和时钟对的线宽、对内间距、分段长度和层；信号过孔旁的地过孔；防护线和缝合过孔；balun、耦合电容、校准电阻的位置 | `inspectNet` 逐网读取并沿 `cursor` 取完；`inspectRegion` 取周围过孔和铺铜；`inspectBoard`；`capture_board_view` 看整体 |
| rfsoc 隔离度、损耗、纹波 | S 参数、电源纹波 | 仿真或测量报告。板上几何给不出结论 |
| ps-interfaces 各接口 | 上拉、串阻、耦合电容的阻值和位置；每条线的长度和层 | 原理图 + BOM；`inspectBoard`；`inspectNet` |
| ps-interfaces 偏差 | PCB 延时加封装延时 | `inspectNet` 的分段长度 + 叠层给的传播速度 + Vivado 封装延时 |
| ps-interfaces PS-GTR | 差分线宽和间距、P/N 长度、耦合电容、PS_MGTRREF 电阻、电源去耦 | `inspectNet`、`inspectNetRules`；原理图 + BOM；阻抗要叠层和场求解 |
| other 第 5 章 MIPI | 所在层、长度、对内和对外间距、P/N 与通道间长度差 | `inspectNet`、`inspectRegion`、`inspectNetRules` |
| other 第 6–9 章 移植 | 候选器件清单、引脚分配、选装电阻、预留电容焊盘 | 原理图、BOM、引脚分配表；UG575、UG1075 |
| other 第 10 章 SelectIO | 拓扑、端接电阻位置和阻值、残桩长度 | 原理图；`inspectNet` 的线段端点和焊盘 |
| other 第 11–12 章 | VREF 电容、电容是否共用过孔、平面对介质厚度、焊盘下的平面开窗、差分过孔尺寸 | `inspectNet`、`inspectRegion`；叠层表 |

## 出处

AMD/Xilinx UG583《UltraScale 架构 PCB 设计用户指南》，UG583 (v1.19)，2020 年 9 月 2 日，简体中文版，共 296 页，官方 PDF 的 SHA-256 为 `68ad50406415467b4b2c988958137bd8cbaa9855c3fc061f14583a2313bc6dc7`。[原文](https://docs.amd.com/r/zh-CN/ug583-ultrascale-pcb-design)

用 `ultrascale-pcb` 限定 [知识库](../../../../knowledge/README.md) 的检索范围。用 `kb_search`、`kb_show` 核引文、页码和哈希。
