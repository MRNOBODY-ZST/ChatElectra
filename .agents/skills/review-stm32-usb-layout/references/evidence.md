# STM32 的 USB 硬件设计 · 取证与出处

| 检查表章节 | 需要看什么 | 从哪里拿 |
|---|---|---|
| 表 1、2.1 型号对照 | 型号是否适用；所在行的上拉、VDDUSB、免晶体、PHY 类型 | 料号 + 检查表；与数据手册交叉核对 |
| 2.3 ESD | USB 口有没有防护器件及型号；ESD 器件到连接器的距离；DP、DM、VBUS 是先到 ESD 器件还是先到单片机 | 原理图 + BOM；`inspectBoard` 读连接器和 ESD 器件的位置与层；`inspectNet` 读 DP、DM、VBUS 的线段和过孔，沿 `cursor` 取完 |
| 2.4 时钟 | 有没有 HSE 晶体及频率；是否依赖免晶体；ULPI PHY 的晶体；AHB 频率 | 原理图；时钟配置问工程师 |
| 2.5 电源 | USB 供电电压是否在 3.0–3.6 V；VDDUSB 上的 100 nF 和 1 μF；F7x3 的 VDD12OTGHS 上的 2.2 μF；VDDUSB 的上下电顺序 | 原理图 + BOM；`inspectBoard` 读电容位置；`inspectNet` 读 VDDUSB 网；时序要实测波形或电源使能链 |
| 2.6 VBUS 检测 | VBUS 是否直连 PA9 或 GPIO；分压两只电阻的阻值、精度、哪只到地；或 MOSFET 电路；该 GPIO 的输入限值 | 原理图 + BOM；数据手册的绝对最大额定值和 GPIO 输入条件 |
| 3.1 FS 上行口 | D+ 上拉是否需要外加、阻值、接到固定 3.3 V 还是 GPIO；DP/DM 上有没有串阻；总线供电时的 LDO | 原理图 + BOM |
| 3.2 FS 下行口 | 限流电源开关；EN 和过流输出各接哪个 GPIO | 原理图 |
| 3.3 OTG | Micro-AB 与 ID；VBUS 上的总电容；电源开关；VBUS 走线与 DP/DM 的间距 | 原理图 + BOM；`inspectNet` 读 VBUS、DP、DM；`inspectRegion` 取 DP/DM 沿途 bbox 内各层的图元和铺铜；`capture_board_view` 截图辅助 |
| 3.4 ULPI | 12 根 ULPI 信号是否齐全；PHY 的晶体；VBUS 电容；ESD 摆放 | 原理图；`inspectNet` 可以报告各 ULPI 网的长度和过孔，但原文没有可对照的数值 |
| 3.5 内置 HS PHY（F7x3） | VDD12OTGHS 的 2.2 μF；OTG_HS_REXT 的 3 kΩ ± 1% 到地 | 原理图 + BOM；`inspectBoard` 读位置 |
| 差分线的线宽与规则（原文无条目，仅供如实报告） | DP、DM 的线宽、间距、层、是否成对 | `inspectNetRules` 读两网的规则；`inspectNet` 读实际线段 |

## 出处

STMicroelectronics AN4879《Introduction to USB hardware and PCB guidelines using STM32 MCUs》，Rev 13，October 2026，官方 PDF 的 SHA-256 为 `a5fd13b823bcc1d60c118f5320aef16bc332fccdd9b8bc3f898c6096d2251959`。[原文 PDF](https://www.st.com/resource/en/application_note/an4879-introduction-to-usb-hardware-and-pcb-guidelines-using-stm32-mcus-stmicroelectronics.pdf)

用 `stm32-usb` 限定 [知识库](../../../../knowledge/README.md) 的检索范围。用 `kb_search`、`kb_show` 核引文、页码和哈希。
