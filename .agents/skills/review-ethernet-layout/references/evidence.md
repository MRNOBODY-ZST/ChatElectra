# 以太网 PHY 与交换芯片的硬件设计 · 取证与出处

## SNLA387（TI PHY）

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

## DS00005358A（LAN969x）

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

## 出处

- TI SNLA387《Ethernet PHY PCB Design Layout Checklist》，2021 年 6 月，官方 PDF 的 SHA-256 为 `6c8682fdb4e3db76352a8d77abec00bcfe4d1b2b84553bf81194aa6f89162b12`。[原文 PDF](https://www.ti.com/lit/an/snla387/snla387.pdf)
- Microchip《LAN969x Hardware Design Checklist》，DS00005358A（2024），官方 PDF 的 SHA-256 为 `4987b738ec399fff3881c3745e346c8ee052ddb91f72233601fa0ee92b9f12da`。[原文 PDF](https://ww1.microchip.com/downloads/aemDocuments/documents/UNG/ProductDocuments/DesignChecklist/LAN969x-Hardware-Design-Checklist-DS00005358.pdf)

用 `ti-ethernet-phy`、`lan969x` 限定 [知识库](../../../../knowledge/README.md) 的检索范围。用 `kb_search`、`kb_show` 核引文、页码和哈希。
