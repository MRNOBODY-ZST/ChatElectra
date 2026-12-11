# Microchip《LAN969x Hardware Design Checklist》逐条检查表

这是原文的中文整理，供审原理图和 PCB 时逐条对照。数值和表号照原文，说明用自己的话写。

- 文档：LAN969x Hardware Design Checklist，文档号 DS00005358A，初版，修订记录日期 04-05-24，版权年 2024，共 44 页（正文到第 39 页，第 40 页是修订记录，其后是通用声明）
- 原文：<https://ww1.microchip.com/downloads/aemDocuments/documents/UNG/ProductDocuments/DesignChecklist/LAN969x-Hardware-Design-Checklist-DS00005358.pdf>
- 官方 PDF 的 SHA-256：`4987b738ec399fff3881c3745e346c8ee052ddb91f72233601fa0ee92b9f12da`
- 版权归 Microchip Technology Inc. 及其子公司。本文件只转述事实和数值，核对图表时请打开原页。

**适用对象**：Microchip **LAN969x 系列以太网交换芯片**。原文点名的料号是 LAN9691、LAN9692、LAN9693、LAN9694、LAN9696、LAN9698（表 6-1）。第 14、15 节里关于外接铜缆 PHY 的条目，原文写明针对 **VSC 和 LAN88xx** 系列 PHY。其他交换芯片、其他厂商的 PHY 不适用，这里的数值不能外推。

**这份文档的定位**：新设计使用 LAN969x 时要遵循的硬件检查表。原文要求手边同时有 LAN969x 数据手册、勘误表、EV23X71A（LAN9696 24 口）参考原理图和布局文件、EVB-LAN9696-24port 硬件手册（§2.1）。引脚号、时钟抖动限值、电源容差、各 SerDes 支持的协议都以**数据手册**为准。

**怎么读这张表**

- “页”是 PDF 的物理页码，与页脚的 “DS00005358A-page N” 一致，可以直接用在 `#page=N`。
- “类型”一列区分四种说法：**要求**（must、required、crucial）、**建议**（should、recommended）、**典型值**（typically、approximately、example）、**说明**。转述时不要把建议说成要求。
- 长度单位照原文，主要是 **mm**，少数带 mil 或 inch。桥接返回的坐标是 mil，换算 1 mm = 39.37 mil。
- 原文有几处自相矛盾或疑似排印错误，本文件**照原样记录并标注**，汇总在[原文内部不一致的地方](#原文内部不一致的地方)。遇到这些条目时结论写 “原文不一致，以数据手册为准”。

## 目录

| 章节 | 主题 | 页 | 知识库范围（`kb_search --scope`） |
|---|---|---|---|
| [2](#2-通用事项) | 参考资料、引脚核对、配置脚，表 2-1 | 1–2 | `lan969x` |
| [3](#3-电源与地) | 电源域、上电顺序、地，表 3-1 | 3–4 | `lan969x` |
| [4](#4-参考时钟) | 参考时钟，表 4-1 | 5 | `lan969x` |
| [5](#5-cpu-系统) | QSPI、DDR、SDMMC、外部 CPU、PCIe，表 5-1 至 5-6 | 6–12 | `lan969x` |
| [6](#6-端口配置) | SerDes、端口映射、MAC 直连、SFP，表 6-1 至 6-5 | 13–15 | `lan969x` |
| [7](#7-并行-mac-接口) | RGMII、RMII，表 7-1 | 16–17 | `lan969x` |
| [8](#8-flexcom-接口) | USART、TWI、SPI，表 8-1 至 8-4 | 18–20 | `lan969x` |
| [9](#9-usb-ulpi-接口) | USB ULPI，表 9-1、9-2 | 21–22 | `lan969x` |
| [10](#10-串行-gpio-控制器-sgpio) | SGPIO，表 10-1 | 23–24 | `lan969x` |
| [11](#11-mii-管理接口) | MDC/MDIO，表 11-1 | 25 | `lan969x` |
| [12](#12-gpio-复用) | GPIO 复用，表 12-1 | 26–28 | `lan969x` |
| [13](#13-jtag-接口) | JTAG，表 13-1 | 29 | `lan969x` |
| [14](#14-cat5-介质接口) | 变压器、RJ45、机壳地 | 30–32 | `lan969x` |
| [15](#15-布局注意事项) | 高速布局、差分对、DDR 等长、电源 | 33–34 | `lan969x` |
| [16](#16-其他功能) | CAN、风扇、SyncE、功能安全、PTP、中断，表 16-1 至 16-7 | 35–36 | `lan969x` |
| [17](#17-硬件检查表汇总) | 表 17-1 | 37–39 | `lan969x` |

## 2. 通用事项

（第 1–2 页）

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| G1 | 对照数据手册核对器件引脚：每个引脚都与数据手册一致，输入、输出、双向的方向符合设计意图。 | 要求（原文用祈使句） | 1 | 原理图符号 + 数据手册引脚表 |
| G2 | 强烈建议以参考设计原理图为基础，尽量沿用参考设计的 GPIO（并行和串行）用法，减少软件改动。把端口编号、PHY 地址、GPIO、SGPIO 等主要改动记成清单，设计评审或软件定制时提供。 | 建议 | 1 | 原理图与参考设计的差异清单 |
| G3 | 配置脚（strapping pin）在 **nRESET 上升沿**锁存。 | 说明 | 1 | 原理图 |
| G4 | 配置脚上拉或下拉建议用 **1 kΩ 或 4.7 kΩ** 电阻。所有 GPIO 引脚都有内部上拉。 | 建议 | 1–2 | 原理图 + BOM 阻值 |

**表 2-1 配置脚说明**（第 2 页）

| 引脚 | 说明 |
|---|---|
| VCORE[3:0] | 启动方式。0000：从 eMMC 启动，FLEXCOM0 输出启动跟踪。0001：从 QSPI0 启动，FLEXCOM0 输出启动跟踪。0010：从 SD 卡启动，FLEXCOM0 输出启动跟踪。0011：从 eMMC 启动。0100：从 QSPI0 启动。0101：从 SD 卡启动。1000：FLEXCOM0 上的 TF-A Monitor，OTP 仿真数据从 QSPI-HS 载入。1010：FLEXCOM0 上的 TF-A Monitor。1011：FLEXCOM0-HS 上的 TF-A Monitor，原文印作 “921600 kbps”。1101：从 QSPI-HS 启动。1111：内部 CPU 关闭（外部主机），这是默认值，QSPI0/SI 配置为 SPI 从端。 |
| REFCLK_SEL | 内核参考时钟选择。低：REFCLK1 提供内核参考时钟。高：REFCLK0_N/REFCLK0_P 提供内核参考时钟。 |
| JTAG_SEL | 选择 CPU 还是测试 TAP 控制器。低：CPU TAP。高：测试 TAP。 |

脚注：TF-A（Trusted Firmware for ARM）和启动跟踪的 UART 配置为 115200 波特、8 位、无校验（注 1）。REFCLK0_N/REFCLK0_P 始终用作 SerDes 参考时钟（注 2）。

表 2-1 没有列出的 VCORE 组合（0110、0111、1001、1100、1110），原文未说明。

## 3. 电源与地

### 3.1 电源（第 3–4 页）

**表 3-1 电源说明**（第 3 页）

| 引脚 | 电压 | 说明 |
|---|---|---|
| VDD | 0.9 V | 数字内核电源 |
| VDDHS | 0.9 V | SerDes 驱动器电源 |
| VDDHV | 0.9 V | SerDes PLL（VCO）电源 |
| VDDH18_PCIE | 1.8 V | PCIe SerDes 电源 |
| VDDHV_PCIE | 0.9 V | PCIe SerDes PLL（VCO）电源 |
| VDDHS_PCIE | 0.9 V | PCIe SerDes 驱动器电源 |
| VDDIODDR | 1.2 V、1.35 V 或 1.5 V | DDR I/O 电源 |
| VDDPLLDDR | 1.8 V | DDR PLL 电源 |
| VDDH18 | 1.8 V | SerDes 电源 |
| VDDIO | 1.8 V | LVCMOS I/O 电源 |
| VDDPLL | 1.8 V（模拟） | 系统 PLL 电源 |
| VSSPLL | 模拟 | 系统 PLL 回流，在芯片内部与 VSS 相连 |
| VSS | GND | 公共地 |

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| P1 | 每一路电源电压都应同时有大容量电容和高频去耦电容。推荐值：大容量 **10 µF**，高频去耦 **0.1 µF**。 | 建议 | 4 | 原理图 + BOM，按表 3-1 逐路核对 |
| P2 | 贴片去耦电容尽可能靠近交换芯片的电源引脚。 | 建议 | 4 | `inspectBoard` 读电容与芯片坐标和所在层；`inspectNet` 读电源网在球附近的线段与过孔 |
| P3 | 模拟电源**必须**用铁氧体磁珠与板上其余电源隔离。 | 要求 | 4、34 | 原理图：VDDPLL、VDDPLLDDR 等模拟电源入口有没有磁珠。哪些电源算模拟，原文只在表 3-1 给 VDDPLL 标了 “Analog”，其余看数据手册和参考设计 |
| P4 | 不用 DDR 时，VDDIODDR 可以接 VSS。VDDPLLDDR **仍然必须**接 1.8 V。 | 要求 | 4、9 | 原理图 |
| P5 | 即使不用 PCIe，VDDHS_PCIE 和 VDDHV_PCIE 两路**也必须**上电。 | 要求 | 4 | 原理图 |

未给数值：每路电源的电容数量、磁珠型号和阻抗、去耦电容到引脚的最大距离。图 3-1 是参考板的电源引脚原理图，球号请看原页或数据手册。

### 3.2 上电顺序（第 4 页）

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| P6 | 所有电源电压达到推荐工作条件之前，nRESET 和 JTAG_nTRST **必须**保持低电平。 | 要求 | 4 | 复位电路、电源时序设计或上电波形 |
| P7 | 总体原则：不让电压较高的电源通过内部保护二极管给电压较低的电源网络供电。一般顺序是 **0.9 V → 1.2 V/1.35 V/1.5 V → 1.8 V**。 | 要求（原文称 general power sequence） | 4 | 电源使能链路或时序器配置 |
| P8 | 从 0.9 V 到 1.8 V **最长 500 ms**。 | 要求 | 4 | 上电波形 |

### 3.3 地（第 4 页）

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| P9 | 叠层里至少有一层**不间断**的地平面。 | 要求（原文用祈使句） | 4 | `inspectBoard` 的铜层清单；`inspectRegion` 取地层的铺铜和切缝；叠层表由工程师提供 |
| P10 | 通常每个外层下面都应有一层完整的地平面，让外层信号有良好的参考平面。 | 典型值（typically） | 4 | 叠层表 + 第 2 层、倒数第 2 层的铺铜 |
| P11 | 信号层上的屏蔽地应作为铜缆 PHY 介质信号和 SFP 笼子的 “安静地”。它与地平面容性耦合，给高频噪声提供低阻抗回流路径。 | 建议 | 4 | `inspectRegion` 取 RJ45、SFP 区域的屏蔽地铜 |
| P12 | VSSPLL **不能**接系统地。图 3-1 的标注也写着不要把 VSSPLL 接 GND。 | 要求 | 3–4 | 原理图：VSSPLL 所在网；`inspectNet` 确认该球没有连到 GND 网 |

图 3-2 是参考板的地球清单，没有转录。

## 4. 参考时钟

（第 5 页）

**表 4-1 参考时钟说明**

| 引脚 | 缓冲类型 | 说明 |
|---|---|---|
| REFCLK0_P/N（球 B4/A4） | CML | SerDes 接口的参考时钟，也可以选作内核参考时钟。频率固定为 **156.25 MHz**，建议用高质量振荡器。P、N **必须交流耦合**。建议用 LVPECL 或 CML 信号。 |
| REFCLK1（球 K17） | LVCMOS，1.8 V | REFCLK_SEL 为低时的 **25 MHz** 单端内核参考时钟。REFCLK_SEL 为高时不使用。 |
| REFCLKPCIE_P/N（球 R18/R19） | 输入 | PCIe SerDes 参考时钟。不用时可以悬空或上拉到 VDDIO18。频率固定为 **100 MHz ±300 ppm**，建议用高质量振荡器。P、N **必须交流耦合**。建议用 LVPECL 或 CML 信号。 |

注 1：选时钟源（振荡器）和时钟分配器件（缓冲器）时，板级设计必须满足数据手册对最大时钟抖动的要求。

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| C1 | REFCLK0_P/N 频率固定 156.25 MHz，两条线都要串交流耦合电容。 | 要求 | 5 | 原理图 + 振荡器料号 |
| C2 | REFCLK1 是 25 MHz、1.8 V LVCMOS 单端时钟，只在 REFCLK_SEL 为低时使用。 | 说明 | 5 | 原理图：REFCLK_SEL 的上下拉与实际提供的时钟是否一致 |
| C3 | REFCLKPCIE_P/N 为 100 MHz ±300 ppm，交流耦合。不用时悬空或上拉到 VDDIO18。 | 要求 | 5 | 原理图 |
| C4 | 时钟源和缓冲器的抖动要满足数据手册的最大抖动要求。 | 要求 | 5 | 振荡器、缓冲器数据手册 + LAN969x 数据手册 |
| C5 | §4.1：REFCLK0_P/N 和 REFCLKPCIE_P/N 是 CML 类型，兼容 LVDS。每个 P、N 引脚内部有 50 Ω（原文印作 50R）端接到共模电压，等效为 P、N 之间 **100 Ω** 差分端接。 | 说明 | 5 | 板上不需要再加差分端接电阻；有外加端接时向用户确认 |
| C6 | §4.1：这两路时钟输入的共模电压是 **0.9 V**，差分峰峰摆幅 **600 mV 到 1600 mV**。 | 说明 | 5 | 振荡器输出电平和耦合方式 |

未给数值：交流耦合电容的容值（图 4-1 的参考板在 PCIe 时钟上画了 0.1 µF，这是参考电路的值，不是正文要求）、时钟走线的长度或阻抗（差分对通则见第 15 节）。

## 5. CPU 系统

交换芯片可以由内部 VCORE CPU 管理，也可以由外部 CPU 管理，由 VCORE[3:0] 选择（第 6 页）。

### 5.1 内部 CPU 自动启动（第 6 页）

内部 CPU 是 ARM Cortex-A7，1 GHz，支持 16 位 DDR4、DDR3、DDR3L，以及 Quad SPI、eMMC、SD 卡。上电后从内部 ROM 启动，按 VCORE[3:0] 选择第二级启动来源（eMMC、QSPI0 NOR Flash 或 SD 卡）。也可以进入 TF-A Monitor，通过 Flexcom0 上的 UART 从外部载入第二级启动程序。这一节没有布局条目。

### 5.2 QSPI 接口（第 6–7 页）

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| Q1 | 有两个 QSPI 接口。VCORE[3:0] 为 0001、0100、1000、1101 时由 QSPI0 承担第二级启动，工作在串行存储器模式。 | 说明 | 6 | 配置脚与 Flash 连接是否一致 |
| Q2 | 建议在烧录 Flash 时把 nRESET1V8 拉低，让交换芯片保持复位、不驱动 QSPI 线。否则交换芯片和烧录器同时驱动，烧录会失败。也可以把 VCORE[3:0] 拨到不从 QSPI0 启动的模式。 | 建议 | 6 | 原理图：烧录座旁有没有复位跳线或等效措施 |
| Q3 | SPI 从端接口与 QSPI0 共用引脚，在 VCORE[3:0] = 1111 时启用，这时内部 CPU 关闭，需要外部 CPU 通过 SPI 从端接口配置交换芯片。 | 说明 | 6 | 原理图 |
| Q4 | QSPI0 用专用引脚。QSPI1 复用 GPIO。QSPI0 还支持 Octal 模式，QSPI0_DQS 和 QSPI0_D4–D7 复用 GPIO20–GPIO24。注意 QSPI0_D4–D7 在引脚排列上跟在 QSPI1_D0–D3 后面，但它们属于 QSPI0。 | 说明 | 7 | 原理图网名与表 12-1 |

**表 5-1 QSPI0 在各模式下的引脚定义**（第 7 页）

| 引脚 | Quad SPI | Dual SPI | 单线 SPI | SPI 从端 |
|---|---|---|---|---|
| SI_CLK | QSPI 时钟输出 | Dual SPI 时钟输出 | SPI 时钟输出 | 从端 SPI 时钟输入 |
| SI_nCS0 | QSPI 片选输出 | Dual SPI 片选输出 | SPI 片选输出 | 从端 SPI 片选输入 |
| SI_D0 | 数据 0 双向 | 数据 0 双向 | MOSI 输出 | MISO 输出 |
| SI_D1 | 数据 1 双向 | 数据 1 双向 | MISO 输入 | MOSI 输入 |
| SI_D2 | 数据 2 双向 | 不用 | 不用 | 不用 |
| SI_D3 | 数据 3 双向 | 不用 | 不用 | 不用 |

**表 5-2 QSPI1 的 GPIO 位置**（第 7 页）

| 复用功能 | SCK | nCS | IO[3] | IO[2] | IO[1] | IO[0] |
|---|---|---|---|---|---|---|
| ALT2 | GPIO14 | GPIO15 | GPIO19 | GPIO18 | GPIO17 | GPIO16 |
| ALT4 | GPIO25 | GPIO26 | GPIO30 | GPIO29 | GPIO28 | GPIO27 |

图 5-1 是 QSPI0 接 16 Mb NOR Flash 的参考电路，没有转录。

### 5.3 DDR3/3L/4 存储控制器（第 7–9 页）

存储控制器最高工作在 600 MHz，对应 DDR 接口 2400 MT/s。支持**两个字节通道（16 位数据总线）**，SDRAM 数据宽度 x8 或 x16。每个字节通道最多接 1 GB，合计 2 GB。

**表 5-3 DDR 控制器接口**（第 7–8 页，表题原文印作 “DRR”）

| DDR 接口 | 方向 | 备注 |
|---|---|---|
| DDR_A[17:0] | 输出 | 地址总线 |
| DDR_BA[1:0]、DDR_BG[1:0] | 输出 | Bank 地址、Bank 组 |
| DDR_Ck_t/c、DDR_CKE[1:0] | 输出 | DDR_CK_t/c **必须**按 **100 Ω 差分对**走线 |
| DDR_3WE_n、DDR_3CAS_n、DDR_3RAS_n | 输出 | 低有效命令信号：写使能、列地址选通、行地址选通 |
| DDR_DQ[7:0]、DDR_DM0 | 双向 | 数据总线。**最大偏斜 1 mm** |
| DDR_DQ[15:8]、DDR_DM1 | 双向 | DQ 的片上端接按需使用。字节通道内所有位允许交换，字节通道之间可以自由交换。但取决于所用 RAM，设计需要 write leveling 时 DQ0 可能需要直连 |
| DDR_DQS[1:0]_P/N | 输出 | DDR_DQSx_P/N **必须**按 **100 Ω 差分对**走线 |
| DDR_CS_n[1:0] | 输出 | 低有效片选 |
| DDR_ODT[1:0] | 输出 | 片上端接控制 |
| DDR_PAR | 输出 | — |
| DDR_ALERT_n | 输出 | 上拉到 VDDIODDR |
| DDR_RESET_n | 输出 | — |
| DDR_RZQ | 输出 | 偏置：**240 Ω 到 VSS**。即使不用 DDR 接口，也**必须**始终通过电阻接 VSS |
| DDR_ZCTRL | 输出 | — |
| DDR_VREFOCA、DDR_VREFODQ | 输出/模拟 | 可以用来产生 VREF 电压，但当前软件版本不支持，引脚应悬空 |
| DDR_VTT | — | 由外部产生 |

“方向”一列照原表。表里把 DDR_DQS、DDR_ALERT_n 标为输出，与常规 DDR 信号方向不符，以数据手册为准。

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| D1 | 命令通道信号**必须**在走线末端使用中点端接（VTT 端接）。 | 要求 | 8、33 | 原理图：地址、控制、时钟线末端到 VTT 的电阻。与 D5 一起看 |
| D2 | 到每只 DDR RAM 的走线长度也**必须**相互匹配，**最大偏斜 1 mm**。 | 要求 | 8、33 | `inspectNet` 逐网读线段求和；或 EDA 等长报告 |
| D3 | DDR 走线阻抗应在 **40 Ω 到 80 Ω** 范围内（第 8 页）。第 33 页同一句印作 “6 Ω 到 120 Ω”，表 17-1 印作单端 “40 Ω ~60 Ω”。三处不一致。 | 建议；原文不一致 | 8、33、37 | 叠层表 + 场求解器。结论里把三处原文都列出，以数据手册和参考设计为准 |
| D4 | 时钟 CK_t/c 和 DQS 差分对的差分阻抗 **100 Ω**。 | 要求（表 5-3 用 must，第 33 页用 should） | 7、33 | 叠层表 + 场求解器 |
| D5 | 端接电阻可能不需要。DDR RAM 离交换芯片足够近时，走线长度**最长可以到 35 mm**。原文这两句连在一起，没有写明 35 mm 是不是免端接的条件。 | 说明 | 8 | 每个网的总长；与 D1 的 “必须端接” 有张力，按参考设计和仿真结果判断 |
| D6 | DDR 器件的 VDD 和 VDDQ 引脚上需要多只 **1 µF** 去耦电容。DDR 器件的 VDD 上还建议一只 **22 µF** 大容量电容。 | 1 µF 是要求（needed）；22 µF 是建议 | 8 | 原理图 + BOM |
| D7 | 建议使用与参考设计相同的 DDR 器件，或者确认替代料完全兼容。否则可能需要通过 FWU 细调 DDR 参数。参考板用单颗 DDR4 AS4C512M16D4（512M × 16 位 = 1 GB）。 | 建议 | 8 | BOM |
| D8 | 强烈建议针对具体应用和拓扑仿真 DDR 接口。出问题时 Microchip 软件团队不提供调通支持。 | 建议 | 8 | 仿真报告 |
| D9 | 交换芯片的 DDR 电源 VDDIODDR 要与 DDR RAM 一致：DDR3 用 1.5 V，DDR3L 用 1.35 V，DDR4 用 1.2 V。 | 要求（原文用祈使句） | 8 | 原理图电源网 |
| D10 | 不用 DDR 的情况：交换芯片由外部 CPU 管理，或者 LAN9691/2/3 在内部 CPU 上运行 LMStaX。这时 VDDIODDR 可以接 VSS，VDDPLLDDR 仍必须接 1.8 V。DDR_RZQ 上的电阻（图 5-2 的 R77）不必是 240 Ω，**200 Ω 到 1 kΩ** 之间任意值都可以。 | 要求（VDDPLLDDR、RZQ 电阻）；阻值范围是说明 | 9 | 原理图 |

第 15 节还有一组 DDR 等长条目，见 [L15–L22](#ddr-sdram第-3334-页)。

**与其他 DDR 指南的关系**：[review-am64x-ddr-layout](../../review-am64x-ddr-layout/SKILL.md) 是另一款处理器（TI AM64x/AM243x）的 DDR 指南。两份文档的限值、单位（那一份用 ps 归一化长度，这一份用 mm）和拓扑要求都不同，**数值不能互换**。

### 5.4 SDMMC 控制器（第 10–11 页）

有 SDMMC0 和 SDMMC1 两个控制器，支持 eMMC V5.01、SD 存储卡 V3.0、SDIO V3.0。引脚复用 GPIO。SDMMC0 支持 8 位数据，或 4 位数据加 SD 控制信号。SDMMC1 不支持 8 位模式。

**表 5-4 SD 卡模式下的信号与 GPIO**（第 10 页）

| SD 接口 | 方向 | 复用功能 | GPIO | 备注 |
|---|---|---|---|---|
| SD0_CMD | 输出 | ALT1 | GPIO14 | 命令 |
| SD0_CLK | 输出 | ALT1 | GPIO15 | 时钟 |
| SD0_DAT[3:0] | 双向 | ALT1 | GPIO[19:16] | 数据位 3:0 |
| CARD0_nDETECT | 输入 | ALT4 | GPIO22 | 低有效卡检测 |
| CARD0_WP | 输入 | ALT4 | GPIO21 | 写保护 |
| CARD0_LED | 输出 | ALT4 | GPIO20 | LED |
| SD0_1V8SEL | 输出 | ALT4 | GPIO23 | SD 卡信号电压选择 |
| SD1_CMD | 输出 | ALT4（表 12-1 把 SDMMC1_CMD 列在 ALT1） | GPIO33 | 命令 |
| SD1_CLK | 输出 | ALT1 | GPIO34 | 时钟 |
| SD1_DAT[3:0] | 双向 | ALT1 | GPIO[38:35] | 数据位 3:0 |
| CARD1_nDETECT | 输入 | ALT1 | GPIO41 | 低有效卡检测 |
| CARD1_WP | 输入 | ALT1 | GPIO40 | 写保护 |
| SD1_1V8SEL | 输出 | ALT1 | GPIO39 | SD 卡信号电压选择 |

**表 5-5 eMMC 模式下的信号与 GPIO**（第 11 页）

| eMMC 接口 | 方向 | 复用功能 | GPIO | 备注 |
|---|---|---|---|---|
| MMC0_CMD | 输出 | ALT1 | GPIO14 | 命令 |
| MMC0_CLK | 输出 | ALT1 | GPIO15 | 时钟 |
| MMC0_DAT[7:0] | 双向 | ALT1 | GPIO[23:16] | 数据位 7:0 |
| MMC0_RSTN | 输出 | ALT1 | GPIO24 | 低有效 |
| MMC1_CMD | 输出 | ALT1 | GPIO33 | 命令 |
| MMC1_CLK | 输出 | ALT1 | GPIO34 | 时钟 |
| MMC1_DAT[3:0] | 双向 | ALT1 | GPIO[38:35] | 数据位 3:0 |
| MMC1_RSTN | 输出 | ALT4 | GPIO39 | 低有效 |

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| M1 | VCORE[3:0] 为 0000 或 0011 时，SDMMC0 作为第二级启动来源，工作在 eMMC 启动模式。 | 说明 | 11 | 配置脚与 eMMC 连接 |
| M2 | VCORE[3:0] 为 0010 或 0101 时，SDMMC0 工作在 4 位 SD 卡启动模式。 | 说明 | 11 | 配置脚与 SD 卡座连接 |

参考板在 eMMC 启动模式下接 IS21ES04G-JCLI（4 GB eMMC），电路见图 5-4，没有转录。

### 5.5 外部 CPU 模式（第 12 页）

外部 CPU 可以通过 PCIe 从端接口、SPI 从端接口，或软件启用的 MIIM_0 从端模式访问 LAN969x 的全部寄存器。

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| E1 | SPI 从端接口在 VCORE[3:0] = 1111 时启用，与 QSPI0 共用引脚。片选信号里只有 **SI_nCS0** 支持这个模式。 | 要求 | 12 | 原理图 |
| E2 | 外部 CPU 读寄存器时，最后一位地址与第一位读数据之间要留出寄存器访问时间。三种做法：用周期至少为访问时间两倍的 SI_CLK（普通交换内核寄存器：1/(2 × 400 ns) = **1.25 MHz** 上限）；在地址位 0 和第一位数据之间暂停 SI_CLK；配置器件在读数据前发送填充字节（例如 1 个填充字节在单主机系统里允许 SI 时钟到 **16 MHz**）。 | 要求（三选一） | 12 | 主机软件配置；与布局无关 |
| E3 | PCIe 是单通道 Gen2 端点控制器，需要由软件启用。用 10G SerDes 宏，专用引脚是 PCIe_Rx P/N、PCIe_Tx P/N、PCIeCLKP P/N。 | 说明 | 12 | 原理图 |
| E4 | 可选的 PERST# 来自可配置的 GPIO，必须由软件启用（表 5-6）。 | 说明 | 12 | 原理图 |
| E5 | 交换芯片与外部 CPU 之间的 PCIe 链路，以及差分 PCIe 参考时钟，都建议**交流耦合**。 | 建议 | 12 | 原理图：PCIe TX、RX、时钟线上的串联电容 |

**表 5-6 PCIe 附加信号的 GPIO**（第 12 页）

| 接口 | 方向 | 复用功能 | PERST# |
|---|---|---|---|
| PCIe | 输入 | ALT3 | GPIO0 |
| PCIe | 输入 | ALT3 | GPIO36 |

未给数值：PCIe 交流耦合电容的容值、PCIe 走线长度。PCIe 差分对的布局通则见 [L7–L10](#高速差分对第-33-页)。PCIe 相关电源见 P5，参考时钟见表 4-1。

## 6. 端口配置

### 6.1 SerDes 接口（第 13 页）

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| S1 | 有 10 个相同的物理 SerDes（S0 到 S9），每个最高 **10 Gbps**。所有料号都有全部 SerDes，区别只在总带宽上限（表 6-1）。 | 说明 | 13 | 料号 + 端口规划 |
| S2 | SerDes 可配置为 100M、1G、2.5G、5G、10G，协议包括 BX、KX、FX、KR、SFI、SGMII、QSGMII、QXGMII、DXGMII、USXGMII。每个 SerDes 支持的速率和协议完整清单看数据手册。 | 说明 | 13 | 数据手册 |
| S3 | SerDes 宏内部有 **100 Ω** 端接和偏置。检查是否需要交流耦合来调整直流电平和抑制 EMI。 | 说明 + 检查项 | 13、15 | 原理图：SerDes 线上的串联电容；不应再有外加 100 Ω 端接 |
| S4 | SerDes 接外部 PHY 时，交换芯片与 PHY 之间建议**交流耦合**。 | 建议 | 13 | 原理图 |
| S5 | 留意交换芯片与 PHY 两侧 Rx、Tx 的命名。PHY 上通常 Rx 是输出对、Tx 是输入对，与交换芯片的命名相反。确认交换芯片的输出对接到 PHY 的输入对，反之亦然。 | 要求（make sure） | 13 | 原理图：按引脚方向核对，不能只看网名 |
| S6 | 强烈建议仿真所有 10G 走线，并走在**顶层或底层**，避免过孔和连接器的残桩造成反射。 | 建议 | 13、15 | `inspectNet` 读 10G 网的线段所在层和过孔数；仿真报告 |
| S7 | 不应出现 90 度拐角。 | 建议（should not） | 13、15 | `inspectNet` 的线段端点计算夹角；`capture_board_view` |

### 6.2 端口映射（第 13–14 页）

器件有 30 个逻辑端口（D0 到 D29），连接到 10 个物理 SerDes 和 2 个 RGMII 接口。D28 固定分配给 RGMII 0，D29 固定分配给 RGMII 1。其余 28 个端口通过 QSGMII 或 USXGMII 扩展以各种复用方式接到 10 个 SerDes，或者其中 10 个端口与 10 个 SerDes 一一对应。

**表 6-1 LAN969x 带宽上限**（第 13 页）

| 料号 | LAN9691/LAN9694 | LAN9692/LAN9696 | LAN9693/LAN9698 |
|---|---|---|---|
| 总 I/O 带宽 | 46G | 66G | 102G |

**表 6-2 逻辑端口**（第 13–14 页）。“√” 表示该端口模块的最高速率。QSGMII、10G-QXGMII、10G-DXGMII 三列在原表里是合并单元格，下表把所属组名写在每一行。

| 逻辑端口 | 2.5G | 5G | 10G | RGMII 1G | SerDes 接口 | QSGMII | 10G QXGMII | 10G DXGMII |
|---|---|---|---|---|---|---|---|---|
| D28 | — | — | — | RGMII0 | — | — | — | — |
| D29 | — | — | — | RGMII1 | — | — | — | — |
| D0 | — | — | √ | — | S0 | QSGMII0 | — | — |
| D1 | √ | — | — | — | — | QSGMII0 | — | — |
| D2 | √ | — | — | — | — | QSGMII0 | — | — |
| D3 | √ | — | — | — | — | QSGMII0 | — | — |
| D4 | — | — | √ | — | S1 | QSGMII1 | — | — |
| D5 | √ | — | — | — | — | QSGMII1 | — | — |
| D6 | √ | — | — | — | — | QSGMII1 | — | — |
| D7 | √ | — | — | — | — | QSGMII1 | — | — |
| D8 | — | — | √ | — | S2 | QSGMII2 | 10G-QXGMII0 | 10G-DXGMII0 |
| D9 | — | √ | — | — | — | QSGMII2 | 10G-QXGMII0 | 10G-DXGMII0 |
| D10 | √ | — | — | — | — | QSGMII2 | 10G-QXGMII0 | — |
| D11 | √ | — | — | — | — | QSGMII2 | 10G-QXGMII0 | — |
| D12 | — | — | √ | — | S3 | QSGMII3 | 10G-QXGMII1 | 10G-DXGMII1 |
| D13 | — | √ | — | — | — | QSGMII3 | 10G-QXGMII1 | 10G-DXGMII1 |
| D14 | √ | — | — | — | — | QSGMII3 | 10G-QXGMII1 | — |
| D15 | √ | — | — | — | — | QSGMII3 | 10G-QXGMII1 | — |
| D16 | — | — | √ | — | S4 | QSGMII4 | 10G-QXGMII2 | 10G-DXGMII2 |
| D17 | — | √ | — | — | — | QSGMII4 | 10G-QXGMII2 | 10G-DXGMII2 |
| D18 | √ | — | — | — | — | QSGMII4 | 10G-QXGMII2 | — |
| D19 | √ | — | — | — | — | QSGMII4 | 10G-QXGMII2 | — |
| D20 | — | — | √ | — | S5 | QSGMII5 | 10G-QXGMII3 | 10G-DXGMII3 |
| D21 | — | √ | — | — | — | QSGMII5 | 10G-QXGMII3 | 10G-DXGMII3 |
| D22 | √ | — | — | — | — | QSGMII5 | 10G-QXGMII3 | — |
| D23 | √ | — | — | — | — | QSGMII5 | 10G-QXGMII3 | — |
| D24 | — | — | √ | — | S6 | — | — | — |
| D25 | — | — | √ | — | S7 | — | — | — |
| D26 | — | — | √ | — | S8 | — | — | — |
| D27 | — | — | √ | — | S9 | — | — | — |

合并单元格的归属是按原页的格线读出的（DXGMII 组占每组的前两行）。用到 QXGMII、DXGMII 复用时请打开第 14 页核对。只有 D0、D4、D8、D12、D16、D20、D24、D25、D26、D27 可以作为单端口接口直连 SerDes。

**表 6-3 支持的最大端口速率**（第 14 页）

| 端口映射 | LAN9691/LAN9694 | LAN9692/LAN9696 | LAN9693/LAN9698 |
|---|---|---|---|
| 最大带宽 [Gbps] | 46 | 66 | 102 |
| 最大端口数 | 30 | 30 | 30 |
| 1G 端口最大数量 | 30 | 30 | 30 |
| 1G SGMII 端口最大数量 | 10 | 10 | 10 |
| 100 FX 端口最大数量 | 10 | 10 | 10 |
| 2.5G 端口最大数量 | 10 个直连，或通过 10G-QXGMII 16+1 | 10 个直连，或通过 10G-QXGMII 16+6 | 10 个直连，或通过 10G-QXGMII 16+6 |
| 5G 端口最大数量 | 8 | 10 个直连，或通过 10G-DXGMII 8+4 | 10 个直连，或通过 10G-DXGMII 8+6 |
| 10G 端口最大数量 | 4 | 6 | 10 |

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| S8 | 确认应用没有超过所用料号的端口速率上限（表 6-3）和总带宽上限（表 6-1），端口映射在表 6-2 支持的组合内。 | 要求 | 14、37 | 端口规划表 + 料号 |

### 6.3 MAC 对 MAC 连接（第 15 页）

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| S9 | 确认信号方向和极性正确。SerDes 宏可以把 P、N 反相，方便布线。 | 要求（make sure）；P/N 可交换是说明 | 15 | 原理图；P/N 交换时确认软件配置了反相 |
| S10 | MAC 对 MAC 或背板连接始终连通，可以省略信号检测。 | 说明 | 15 | — |
| S11 | 不用的 SerDes 接口**必须悬空**。 | 要求 | 15 | 原理图；`inspectNet` 确认未用 SerDes 球上没有接线 |

S3、S6、S7 在这一节原文里又重复了一遍。

### 6.4 SFP 端口（第 15 页）

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| F1 | 逐一跟踪 SFP MSA 要求的各个 SFP 信号。交换芯片不必控制所有信号，但这些信号**必须**全部上拉到 3V3。 | 要求 | 15 | 原理图 |
| F2 | SFP 模块内部按 MSA 要求已有交流耦合电容。 | 说明 | 15 | 板上 SFP 的 RX、TX 线不需要再串电容 |
| F3 | 多数光模块在丢失对端信号时不会静噪 Rx，交换芯片内部的信号检测因此无法向 PCS 报告信号丢失。所以把 SFP 的 **RX_LOS** 接到交换芯片是**至关重要**的，可以走 GPIO 输入（并行）或 SGPIO 输入（串行）。 | 要求（crucial）；表 17-1 写的是 recommended | 15、37 | 原理图：每个 SFP 的 RX_LOS 去向 |
| F4 | 交换芯片应用依靠 MODULE_DETECT 触发 I2C 读取 SFP MSA ROM，自动识别模块类型和速率。 | 说明 | 15 | 原理图 |
| F5 | SGPIO 控制器有 32 × 4 个可编程输入，任意 SGPIO 输入可以映射到任意端口或 SerDes 的信号丢失输入。也可以直接用 GPIO 复用的 SFP_SD0 到 SFP_SD9（表 6-5），这时忽略 SIO 控制器的对应输入。 | 说明 | 15 | 原理图 + 软件配置 |

**表 6-4 从 SFP 笼子看过去的信号**（第 15 页）

| SFP 引脚 | 对 SFP 的方向 | 备注 |
|---|---|---|
| RX | 输出 | 不加交流耦合，模块内已有。P、N 之间不加 100 Ω 差分端接（RX、TX 两行共用这条备注） |
| TX | 输入 | 同上 |
| SCL | 输入 | 应有上拉，或分压式末端端接 |
| SDA | 双向 | 应有上拉 |
| TX_FAULT | 输出 | 4.7 kΩ 上拉到 3V3 |
| TX_DISABLE | 输入 | 应有上拉。但有的用户希望模块发光 LED 保持供电，这时通常需要附加电路（例如反相器），避免复位期间点亮 LED |
| MODULE_DETECT | 输出 | 4.7 kΩ 上拉到 3V3 |
| RATE_SEL1 | 输入 | 应有上拉 |
| RATE_SEL2 | 输入 | 应有上拉 |
| RX_LOS | 输出 | 4.7 kΩ 上拉到 3V3 |

**表 6-5 并行信号检测输入的 GPIO**（第 15 页）

| 复用功能 | SFP_SD0 | SFP_SD1 | SFP_SD2 | SFP_SD3 | SFP_SD4 | SFP_SD5 | SFP_SD6 | SFP_SD7 | SFP_SD8 | SFP_SD9 |
|---|---|---|---|---|---|---|---|---|---|---|
| ALT2 | GPIO44 | GPIO45 | GPIO46 | GPIO47 | GPIO48 | GPIO49 | GPIO50 | GPIO51 | GPIO52 | GPIO53 |
| ALT1 | GPIO57 | GPIO58 | GPIO59 | GPIO60 | — | — | — | — | — | — |

## 7. 并行 MAC 接口

（第 16–17 页）

有两个并行 MAC 接口，复用 GPIO，各自可以单独配置为 RGMII（1000、100、10 Mbps）或 RMII（100、10 Mbps，输入或输出 50 MHz RMII 参考时钟）。RGMII0/RMII0 对应交换端口 28，RGMII1/RMII1 对应交换端口 29。

### 7.1 RGMII（第 16 页）

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| R1 | RGMII 信号走在连续的地平面层上方，做 **50 Ω** 阻抗控制。 | 要求（原文用祈使句） | 16 | `inspectRegion` 取相邻层在走线投影下的铺铜；阻抗需要叠层表 + 场求解器 |
| R2 | RGMII 信号必须过连接器时，用高速连接器，走线要短，保证信号完整性不劣化。 | 要求（原文用祈使句） | 16 | 原理图 + 连接器料号 |
| R3 | 走线长度匹配在 **7 mm（原文括注 300 mil）** 以内，以获得最佳性能。所有发送信号之间匹配，所有接收信号之间匹配。发送组与接收组之间**不需要**匹配。7 mm 实际约等于 276 mil，括注是原文的取整。 | 建议（for best performance） | 16 | `inspectNet` 逐网求和，分 TX、RX 两组各自比较 |
| R4 | 可以对选定的时钟启用内部延时模式，让时钟相对数据偏移。 | 说明 | 16 | 软件配置 |
| R5 | LAN969x 的输出内部默认有约 **32 Ω** 的串联端接，也可以通过寄存器配置成约 **16 Ω** 和约 **11 Ω** 的源端端接。Microchip LAN969x EVB 的 RGMII 输出侧没有外接源端串阻，这一点经过仿真验证。视布局而定，有的设计可能需要外接源端串阻。 | 说明 | 16 | 原理图：输出侧有没有串阻；有无仿真依据 |
| R6 | 两端器件应使用相同的 I/O 电压。LAN969x 的 RGMII 接口固定为 **1.8 V**。 | 建议（should）；1.8 V 是器件事实 | 16、38 | 原理图：对端 PHY 或 MAC 的 I/O 电压，不同则需要电平转换 |
| R7 | 两个 RGMII 接口可以配置成 RGMII-ID 模式，对出口时钟（原文写 RX_CLK）加内部延时。LAN969x 和对端**都没有**启用内部延时时，需要约 **2.0 ns** 的 PCB 走线延时。 | 要求（is required）；2.0 ns 是近似值 | 16 | 软件和对端的延时配置；没有内部延时时量时钟线相对数据线多出的长度。把长度换成时间需要叠层的传播速度，原文未给 |

图 7-1 画了接外部 RGMII MAC 和接外部 RGMII PHY 两种连接，没有转绘。

### 7.2 RMII（第 16–17 页）

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| R8 | RMII 信号走在连续的地平面层上方，做 **50 Ω** 阻抗控制。 | 要求（原文用祈使句） | 16 | 同 R1 |
| R9 | 输出内部默认约 32 Ω 串联端接，可配置成约 16 Ω 和约 11 Ω。RMII 输出侧是否需要外接串阻取决于布局。建议仿真 RMII 信号。 | 说明 + 建议 | 16 | 原理图 + 仿真报告 |
| R10 | 两端器件应使用相同的 I/O 电压，接口固定为 1.8 V。 | 建议 | 16 | 原理图 |
| R11 | RMII 有两种接法（图 7-2）：PHY 模式，LAN969x 内部时钟输出给 RMII 器件；MAC 模式，从 RMII 器件输入外部时钟。核对时钟方向。 | 要求（表 17-1 的检查项） | 17、38 | 原理图：50 MHz 参考时钟由谁输出 |

未给数值：RMII 的长度匹配限值。

### 7.3 MAC 接口的 GPIO 位置（第 17 页）

**表 7-1 MAC 接口的 GPIO 位置**。每个表头单元格上面一行是 RGMII 信号名，下面一行是 RMII 信号名。

| RGMII 信号 | RXC | RXCTL | RXD[3] | RXD[2] | RXD[1] | RXD[0]（原表这一格的表头误印为 “RGMII Interface RMII”，按位置推断） |
|---|---|---|---|---|---|---|
| RMII 信号 | REFCLK | CRS_DV | — | RXER | RXD[1] | RXD[0]（推断） |
| MAC_RX_1（输入） | GPIO58 | GPIO59 | GPIO57 | GPIO56 | GPIO55 | GPIO54 |
| MAC_RX_0（输入） | GPIO46 | GPIO47 | GPIO45 | GPIO44 | GPIO43 | GPIO42 |

| RGMII 信号 | TXC | TXCTL | TXD[3] | TXD[2] | TXD[1] | TXD[0] |
|---|---|---|---|---|---|---|
| RMII 信号 | REFCLK | TX_EN | — | — | TXD[1] | TXD[0] |
| MAC_TX_1（输出） | GPIO60 | GPIO61 | GPIO65 | GPIO64 | GPIO63 | GPIO62 |
| MAC_TX_0（输出） | GPIO48 | GPIO49 | GPIO53 | GPIO52 | GPIO51 | GPIO50 |

**表 7-1 与表 12-1 不一致**：表 12-1 把 GPIO42–GPIO53 标为 **RGMII1**、GPIO54–GPIO65 标为 **RGMII0**，与这里的接口编号相反。发送组内的引脚次序也不同：表 12-1 写 GPIO60–63 是 TX_D0–TX_D3、GPIO64 是 TX_CLK、GPIO65 是 TX_CTL（GPIO48–53 同理）。两张表都照原样转录。实际引脚分配以数据手册为准。

## 8. Flexcom 接口

（第 18–20 页）

最多 4 个 Flexcom 控制器，各自可以配置成 USART/UART、SPI 或 TWI（I2C）。引脚复用 GPIO。每个 Flexcom 有自己的 TXD、RXD、SCK，另有 21 个共享 Flexcom 引脚，可用作 USART/UART 的 RTS、CTS 或 SPI 的片选。

**表 8-1 Flexcom 的 GPIO 映射**（第 18 页，RXD 一列原文印作 “RDX”）

| 接口 | 索引 | 复用功能 | 高速 | SCK | RXD | TXD |
|---|---|---|---|---|---|---|
| Flexcom0 | A | ALT1 | — | GPIO2 | GPIO3 | GPIO4 |
| Flexcom1 | A | ALT2 | — | GPIO27 | GPIO28 | GPIO29 |
| Flexcom2 | A | ALT3 | — | GPIO14 | GPIO15 | GPIO16 |
| Flexcom2 | B | ALT1 | — | GPIO64 | GPIO65 | GPIO66 |
| Flexcom3 | A | ALT2 | — | GPIO54 | GPIO55 | GPIO56 |

**表 8-2 Flexcom 共享引脚的 GPIO 映射**（第 18 页）

| Shared | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| GPIO | 0 | 1 | 12 | 13 | 20/30 | 21/31 | 22/32 | 23/33 | 34 | 35 | 36 |
| 复用功能 | ALT2 | ALT2 | ALT2 | ALT2 | ALT3 | ALT3 | ALT3 | ALT3 | ALT4 | ALT4 | ALT4 |

| Shared | 11 | 12 | 13 | 14 | 15 | 16 | 17 | 18 | 19 | 20 |
|---|---|---|---|---|---|---|---|---|---|---|
| GPIO | 57 | 58 | 59 | 60 | 61 | 62 | 63 | 64 | 65 | 66 |
| 复用功能 | ALT2 | ALT2 | ALT2 | ALT2 | ALT2 | ALT2 | ALT2 | ALT2 | ALT2 | ALT2 |

注 1：FLEX_Shared 信号可以配置并分配给任意一个 Flexcom 接口。

**表 8-3 Flexcom IO 与接口信号的对应**（第 19 页）

| 接口模式 | 信号 | Flexcom 引脚 |
|---|---|---|
| USART | SCK | FLEX_SCK |
| USART | RX | FLEX_RXD |
| USART | TX | FLEX_TXD |
| USART | RTS | FLEX_Shared |
| USART | CTS | FLEX_Shared。用到时必须始终被驱动 |
| TWI/HS | SCL | FLEX_RXD |
| TWI/HS | SDA | FLEX_TXD |
| TWI/HS | SMB Alert | FLEX_SCK |
| TWI/HS | SCL_GATE | 10 个 TWI_SCL_GATE 或 FLEX_Shared。SCL_GATE 只有 FLEXCOM1 支持 |
| SPI 主机 | CLK | FLEX_SCK |
| SPI 主机 | MOSI | FLEX_TXD |
| SPI 主机 | MISO | FLEX_RXD |
| SPI 主机 | CS | FLEX_Shared，始终被驱动 |
| SPI 从端 | CLK | FLEX_SCK |
| SPI 从端 | MOSI | FLEX_TXD |
| SPI 从端 | MISO | FLEX_RXD |
| SPI 从端 | CS | FLEX_Shared。外部主机必须始终驱动这个信号 |

**表 8-4 门控时钟复用的 GPIO**（第 20 页）

| TWI_SCL | GATE 0 | GATE 1 | GATE 2 | GATE 3 | GATE 4 | GATE 5 | GATE 6 | GATE 7 | GATE 8 | GATE 9 |
|---|---|---|---|---|---|---|---|---|---|---|
| 复用功能 | ALT3 | ALT3 | ALT3 | ALT3 | ALT3 | ALT3 | ALT3 | ALT3 | ALT3 | ALT3 |
| GPIO | GPIO57 | GPIO58 | GPIO59 | GPIO60 | GPIO61 | GPIO62 | GPIO63 | GPIO64 | GPIO65 | GPIO66 |

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| X1 | UART 模式用 FLEX_TXD、FLEX_RXD。FLEX_SCK 只在 USART（同步）模式用于数据采样，UART 模式不用。RTS、CTS 用 FLEX_Shared 信号。 | 说明 | 19 | 原理图 |
| X2 | TWI 模式：FLEX_TXD 是数据（SDA），FLEX_RXD 是时钟（SCL）。支持 100 kHz、400 kHz、1 MHz、3.4 MHz 和时钟拉伸。 | 说明 | 19 | 原理图：SDA、SCL 有没有接反 |
| X3 | 多只相同 I2C 地址的器件（例如 SFP 模块）可以用门控时钟 TWI_SCL_GATE[0:9] 加一条共享 SDA 来区分。时钟复用**只有 Flexcom1** 可用。 | 要求 | 20 | 原理图：SFP 的 I2C 接在哪个 Flexcom |
| X4 | SPI 模式：FLEX_TXD 是 MOSI，FLEX_RXD 是 MISO，FLEX_SCK 是时钟。用作 SPI_nCS 的引脚要检查上拉。 | 检查项 | 20 | 原理图 |
| X5 | 表 17-1 的补充：核对所接器件是否支持 1.8 V IO，否则需要电平转换。留出 UART 用于 CLI 调试，优先 Flexcom 0，因为它是启动监控 UART。TWI 必须上拉。 | 要求（上拉、电平）；建议（UART） | 38 | 原理图 |

图 8-1 是 Flexcom 框图，没有转绘。

## 9. USB ULPI 接口

（第 21–22 页）

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| U1 | LAN969x 通过 ULPI 接口支持 USB，**需要外接 USB PHY**（原文举例 USB3343）才能提供 USB 主机或设备接口。支持 USB 2.0 高速。ULPI 复用 GPIO。 | 要求 | 21、38 | 原理图 + BOM |
| U2 | USB 主机模式下的电源使能（USB_POWER_E_O）、过流检测（USB_OVER_DETECT），以及复位外部 USB PHY 的输出（USB2PHY_RESET_O），可以用复用 GPIO 由硬件支持。 | 说明 | 21 | 原理图 |
| U3 | 检查过流检测输入（原文此处写 USB_OC_DET）的电平是否与 **1.8 V** 的 VDDIO 匹配，否则需要电阻分压。图 9-1 的例子里，MIC2039EYM 的 FAULTn 是开漏输出。 | 要求（检查项） | 21 | 原理图：过流信号的上拉电压或分压 |
| U4 | 同时需要 USB 主机和 USB 设备时，可以把外接的 USB 转 UART/I2C 转换器接到某个 Flexcom UART（图 9-2 是参考设计的例子）。 | 说明 | 21–22 | 原理图 |

**表 9-1 ULPI 的 GPIO 位置**（第 21 页）

| 接口 | 复用功能 | USB_CLK | USB_D[0:7] | USB_STP | USB_DIR | USB_NXT |
|---|---|---|---|---|---|---|
| ULPI | ALT2 | GPIO30 | GPIO31~GPIO38 | GPIO39 | GPIO40 | GPIO41 |

**表 9-2 USB 控制信号的 GPIO**（第 21 页）

| 接口 | 复用功能 | USB_POWER_E_O | USB2PHY_RESET_O | USB_OVER_DETECT |
|---|---|---|---|---|
| USB | ALT3 | GPIO1 | GPIO12 | GPIO13 |
| USB | ALT4 | GPIO17 | GPIO18 | GPIO19 |

未给数值：ULPI 走线的长度、等长或阻抗；USB D+/D− 差分对的布局规则。D+/D− 在外接 USB PHY 一侧，按该 PHY 的数据手册审查。图 9-1、图 9-2 的参考电路没有转录。

## 10. 串行 GPIO 控制器 SGPIO

（第 23–24 页）

SGPIO 用四线串行接口扩展通用 I/O，主要用来连接 SFP 模块的控制信号和驱动 LED。

**表 10-1 SGPIO 信号**（第 23 页）

| 信号 | 复用功能 | SGPIO_0 |
|---|---|---|
| SG0_CLK（见注 1） | ALT1 | GPIO5 |
| SG0_DO | ALT1 | GPIO6 |
| SG0_DI | ALT1 | GPIO7 |
| SG0_LD | ALT1 | GPIO8 |

注 1：建议在 CLK 上用分压式末端端接（split end-termination）。

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| SG1 | SG0_CLK 建议用分压式末端端接。 | 建议 | 23 | 原理图：时钟线末端到电源和到地的两只电阻 |
| SG2 | 一次突发最长 128 个数据位周期，按 32 个端口、每端口 4 位组织。每个端口可单独启用，端口位宽统一配置，输入和输出共用这套配置。 | 说明 | 23 | 移位寄存器链的长度 |
| SG3 | SG_LD 可以在突发结束后把数据锁存到移位寄存器的并行输出，保证移位过程中输出稳定（例如 SFP 的 TX_DIS）。74HC595 支持锁存输入。只驱动 LED 时 SG_LD 可选，可以用没有锁存输入的 74HC164。 | 说明 | 23 | 原理图：控制 TX_DISABLE 的移位寄存器是否带锁存 |
| SG4 | 链路/活动 LED 的串行输出与交换端口 1:1 对应：SGPIO 端口 0 显示交换端口 0，依此类推。信号检测（RX_LOS）输入默认也按 1:1 对应，使用每个 SGPIO 端口的位 0。 | 说明 | 24 | 原理图：移位寄存器各位接到哪个端口的 LED 和 RX_LOS |
| SG5 | 输出链和输入链的位数相同，所以需要相同数量的外部移位寄存器。为了节省输入链上用不到的寄存器，可以把 SG_DI 同时接到最后一只移位寄存器的串行输入，形成环路。 | 说明 | 24 | 原理图 |

图 10-1 是 SGPIO 时序图，图中标注了 28 ns，没有转绘。

## 11. MII 管理接口

（第 25 页）

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| MD1 | 软件要访问外部 PHY 寄存器，MIIM 主机接口应从交换芯片接到外部 PHY。支持 Clause 22 和 Clause 45。最高时钟频率 **25 MHz**。 | 建议（should） | 25 | 原理图 |
| MD2 | 有两个 MIIM 主机接口，都复用 GPIO。MIIM_IRQ 输入属于 IO 中断控制器，不属于 MII 管理控制器，这样命名和安排只是为了方便走线。 | 说明 | 25 | 原理图 |
| MD3 | 还有一个 MIIM 从端接口，供外部 CPU 访问交换芯片寄存器，要先由交换应用或 SPI 从端接口启用。配置脚（正文交替写作 MIIMC_ADDR 和 MIIM_0_ADDR）置 0 时应答 PHY 地址 0，置 1 时应答 PHY 地址 31。 | 说明 | 25 | 原理图 |
| MD4 | MDIO 是开漏输出，应通过约 **1.5 kΩ** 的电阻上拉。 | 建议（should） | 25 | 原理图 + BOM |
| MD5 | MDC/MDIO 接多只 PHY 时，建议按图 11-1 布局，并在 MDC 上用 **330 Ω 分压式末端端接**。图 11-1 画的是：MDIO 上 1.5 kΩ 上拉到 VDD_OUT；MDC 在最后一只 PHY 之后接 R1 到 VDD_OUT、R2 到地。 | 建议 | 25 | 原理图：MDC 末端的两只电阻和位置；`inspectNet` 看 MDC 是不是按顺序串接各 PHY |
| MD6 | 同一 MIIM 接口上的每只 PHY 地址必须不同。每个接口最多 32 个地址（0–31）。 | 要求 | 25 | 各 PHY 的地址配置脚 |
| MD7 | 建议把 Clause 22 和 Clause 45 的 PHY 分到两条不同的总线上。有些通常用 Clause 22 的铜缆 PHY 无法与使用 Clause 45 的多千兆 PHY 共存。替代办法是让多千兆 PHY 也跑 Clause 22。 | 建议 | 25 | 原理图：两条 MDIO 总线各挂哪些 PHY |

表 17-1 对这一节的写法是：“MDIO 用 1.5 kΩ 上拉，接多只 PHY 时 MDC 加末端端接，按图 11-1 的布局”。

**表 11-1 MII 管理控制器信号**（第 25 页）

| 信号 | MIIM_0 主机（ALT1） | MIIM_0 从端（ALT2） | MIIM_1 主机（ALT3） | MIIM_1 主机（ALT3） | MIIM_1 主机（ALT1） |
|---|---|---|---|---|---|
| MDC | GPIO9 | GPIO9 | GPIO27 | GPIO39 | GPIO61 |
| MDIO | GPIO10 | GPIO10 | GPIO28 | GPIO40 | GPIO62 |
| MIIM IRQ | GPIO11 | N/A | GPIO29 | GPIO41 | GPIO63 |
| MIIM_0_ADDR | N/A | GPIO11 | N/A | N/A | N/A |

MDC 的走线拓扑另见 [L23](#低速串行接口与电源第-34-页)。

## 12. GPIO 复用

（第 26–28 页）

每个 GPIO 最多可分配给 5 种功能之一。原表用黄色标出配置脚，本文件没有转录颜色，需要时看原页。**确认设计里没有功能重叠。**

**表 12-1 GPIO 复用功能分配**

| GPIO | ALT-RGMII | ALT1 | ALT2 | ALT3 | ALT4 |
|---|---|---|---|---|---|
| GPIO0 | — | IRQ0_IO | FLEX_SHARED0 | PCIE_PERST | — |
| GPIO1 | — | IRQ0_IO（原文如此；表 16-7 写 IRQ1_IO） | FLEX_SHARED1 | USB_POWER_E_O | — |
| GPIO2 | — | FLEX0_SCK | — | — | — |
| GPIO3 | — | FLEX0_RXD | — | — | — |
| GPIO4 | — | FLEX0_TXD | — | — | — |
| GPIO5 | — | SG0_CLK | — | — | — |
| GPIO6 | — | SG0_DO | — | — | — |
| GPIO7 | — | SG0_DI | — | — | — |
| GPIO8 | — | SG0_LD | — | — | — |
| GPIO9 | — | MIIM0_MDC | MIIMC_MDC | CPU_CLK | — |
| GPIO10 | — | MIIM0_MDIO | MIIMC_MDIO | DDR_CLK | — |
| GPIO11 | — | IRQ2_IO / MIIM0_IRQ | MIIMC_ADDR | SWITCH_CORE_CLK | — |
| GPIO12 | — | IRQ3_IO | FLEX_SHARED2 | USB2PHY_RESET_O | — |
| GPIO13 | — | IRQ4_IO | FLEX_SHARED3 | USB_OVER_DETECT | — |
| GPIO14 | — | SDMMC0_CMD | QSPI1_SCK | FLEX2_SCK | — |
| GPIO15 | — | SDMMC0_CK | QSPI1_nCS | FLEX2_RXD | — |
| GPIO16 | — | SDMMC0_D0 | QSPI1_IO0 | FLEX2_TXD | — |
| GPIO17 | — | SDMMC0_D1 | QSPI1_IO1 | PTPSYNC0 | USB_POWER_E_O |
| GPIO18 | — | SDMMC0_D2 | QSPI1_IO2 | PTPSYNC1 | USB2PHY_RESET_O |
| GPIO19 | — | SDMMC0_D3 | QSPI1_IO3 | PTPSYNC2 | USB_OVER_DETECT |
| GPIO20 | — | SDMMC0_D4 | QSPI0_IO4 | FLEX_SHARED4 | SDMMC0_SD_LED |
| GPIO21 | — | SDMMC0_D5 | QSPI0_IO5 | FLEX_SHARED5 | SDMMC0_SD_WP |
| GPIO22 | — | SDMMC0_D6 | QSPI0_IO6 | FLEX_SHARED6 | SDMMC0_SD_CD |
| GPIO23 | — | SDMMC0_D7 | QSPI0_IO7 | FLEX_SHARED7 | SDMMC0_SD_1V8SEL |
| GPIO24 | — | SDMMC0_RSTN | QSPI0_DQS（读数据选通） | — | — |
| GPIO25 | — | PWM | FUSA1 | CANTX0 | QSPI1_SCK |
| GPIO26 | — | TACHO | FUSA2 | CANRX0 | QSPI_nCS |
| GPIO27 | — | SYNCE_RC0 | FLEX1_SCK | MIIM1_MDC | QSPI_IO0 |
| GPIO28 | — | SYNCE_RC1 | FLEX1_RXD | MIIM1_MDIO | QSPI_IO1 |
| GPIO29 | — | SYNCE_RC2 | FLEX1_TXD | IRQ5_IO / MIIM1_IRQ | QSPI_IO2 |
| GPIO30 | — | PTPSYNC0 | USB_CLK | FLEX_SHARED4 | QSPI_IO3 |
| GPIO31 | — | PTPSYNC1 | USB_D0 | FLEX_SHARED5 | — |
| GPIO32 | — | PTPSYNC2 | USB_D1 | FLEX_SHARED6 | — |
| GPIO33 | — | SDMMC1_CMD | USB_D2 | FLEX_SHARED7 | — |
| GPIO34 | — | SDMMC1_CK | USB_D3 | CANTX1 | FLEX_SHARED8 |
| GPIO35 | — | SDMMC1_D0 | USB_D4 | CANRX1 | FLEX_SHARED9 |
| GPIO36 | — | SDMMC1_D1 | USB_D5 | PCIE_PERST | FLEX_SHARED10 |
| GPIO37 | — | SDMMC1_D2 | USB_D6 | CANTX0 | — |
| GPIO38 | — | SDMMC1_D3 | USB_D7 | CANRX0 | — |
| GPIO39 | — | SDMMC1_SD_1v8SEL | USB_STP | MIIM1_MDC | SDMMC1_RSTN |
| GPIO40 | — | SDMMC1_SD_WP | USB_DIR | MIIM1_MDIO | — |
| GPIO41 | — | SDMMC1_SD_CD | USB_NXT | IRQ5_IO / MIIM1_IRQ | — |
| GPIO42 | RGMII1.RX_D0 | PTP.SYNC3 | CANTX1 | — | — |
| GPIO43 | RGMII1.RX_D1 | PTP.SYNC4 | CANRX1 | — | — |
| GPIO44 | RGMII1.RX_D2 | PTP.SYNC5 | SFP_SD0 | — | — |
| GPIO45 | RGMII1.RX_D3 | PTP.SYNC6 | SFP_SD1 | — | — |
| GPIO46 | RGMII1.RX_CLK | PTP.SYNC7 | SFP_SD2 | — | — |
| GPIO47 | RGMII1.RX_CTL | — | SFP_SD3 | — | — |
| GPIO48 | RGMII1.TX_D0 | — | SFP_SD4 | — | — |
| GPIO49 | RGMII1.TX_D1 | — | SFP_SD5 | — | — |
| GPIO50 | RGMII1.TX_D2 | — | SFP_SD6 | — | — |
| GPIO51 | RGMII1.TX_D3 | — | SFP_SD7 | — | — |
| GPIO52 | RGMII1.TX_CLK | PWM | SFP_SD8 | — | — |
| GPIO53 | RGMII1.TX_CTL | TACHO | SFP_SD9 | — | — |
| GPIO54 | RGMII0.RX_D0 | SYNCE_RC1 | FLEX3_SCK | — | — |
| GPIO55 | RGMII0.RX_D1 | SYNCE_RC0 | FLEX3_RXD | — | — |
| GPIO56 | RGMII0.RX_D2 | SYNCE_RC2 | FLEX3_TXD | — | — |
| GPIO57 | RGMII0.RX_D3 | SFP_SD0 | FLEX_SHARED11 | TWI_SCL_GATE0 | PTP.SYNC3 |
| GPIO58 | RGMII0.RX_CLK | SFP_SD1 | FLEX_SHARED12 | TWI_SCL_GATE1 | PTP.SYNC4 |
| GPIO59 | RGMII0.RX_CTL | SFP_SD2 | FLEX_SHARED13 | TWI_SCL_GATE2 | PTP.SYNC5 |
| GPIO60 | RGMII0.TX_D0 | SFP_SD3 | FLEX_SHARED14 | TWI_SCL_GATE3 | PTP.SYNC6 |
| GPIO61 | RGMII0.TX_D1 | MIIM1_MDC | FLEX_SHARED15 | TWI_SCL_GATE4 | — |
| GPIO62 | RGMII0.TX_D2 | MIIM1_MDIO | FLEX_SHARED16 | TWI_SCL_GATE5 | — |
| GPIO63 | RGMII0.TX_D3 | MIIM1_IRQ / IRQ5 | FLEX_SHARED17 | TWI_SCL_GATE6 | — |
| GPIO64 | RGMII0.TX_CLK | FLEX2_SCK | FLEX_SHARED18 | TWI_SCL_GATE7 | — |
| GPIO65 | RGMII0.TX_CTL | FLEX2_RXD | FLEX_SHARED19 | TWI_SCL_GATE8 | — |
| GPIO66 | — | FLEX2_TXD | FLEX_SHARED20 | TWI_SCL_GATE9 | — |

这张表是从第 26–28 页的页面图像逐行读出的。GPIO25 的 ALT4 原文印作 QSPI1_SCK，GPIO26–GPIO30 的 ALT4 印作 QSPI_nCS、QSPI_IO0–IO3，没有带接口编号；按表 5-2 它们属于 QSPI1。表 17-1 对这一节的检查项是：所接器件是否支持 1.8 V IO，是否需要电平转换。

## 13. JTAG 接口

（第 29 页）

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| J1 | JTAG_SEL 为低选 CPU TAP 控制器，为高选测试 TAP 控制器。正文说参考板默认把 JTAG_SEL 上拉，选测试 TAP。图 13-1 里的注释却写 “JTAG_SEL=1: CPU tap”，与正文和表 2-1 相反。 | 说明；图注不一致 | 29 | 原理图：JTAG_SEL 的上下拉是否符合要用的 TAP |
| J2 | JTAG_nTRST 正常工作时用 **10 kΩ 上拉**。上电期间它要保持低电平，见 P6。 | 要求（原文用祈使句） | 29 | 原理图 |
| J3 | JTAG 信号**不耐 5 V**。电平由 VDDIO 决定，是 **1.8 V**。 | 要求 | 29、38 | 调试器接口电平 |
| J4 | 表 13-1 注 2：不用 JTAG 时，把这个引脚接 VSS。原表里没有哪一行标了注 2 的上标，无法确定指哪个引脚。 | 要求；对象不明 | 29 | 以数据手册为准 |

**表 13-1 JTAG（IEEE 1149.1）信号说明**

| JTAG 信号 | 方向 | 备注 |
|---|---|---|
| JTAG_TDI | VIS（PU） | 测试数据输入 |
| JTAG_TDO | VO（PU） | 测试数据输出 |
| JTAG_nTRST | VIS（PU） | TAP 控制器复位。正常工作用 10 kΩ 上拉 |
| JTAG_TCK | VIS（PU） | 测试时钟 |
| JTAG_TMS | VIS（PU） | 测试模式选择 |
| JTAG_CPU_nRST | VIS（PU） | 来自 JTAG 调试器的 CPU 系统复位 |
| JTAG_SEL | VIS（PU） | 0：CPU 子系统 TAP 控制器。1：测试 TAP 控制器 |

## 14. CAT5 介质接口

（第 30–32 页）

LAN969x **没有内置铜缆 PHY**。外部铜缆 PHY 可以接并行或串行 MII 接口。这一节讲的是外部 PHY 到变压器、RJ45 的连接，原文写明针对使用**电压模式驱动器**的 **VSC 和 LAN88xx** PHY，它们的要求与电流模式驱动器不同。

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| T1 | 芯片侧变压器的每个中心抽头都应**各自独立**通过 **0.1 µF** 电容接信号地，因为每对线上的共模电压可能不同。 | 建议（should） | 30 | 原理图：四个中心抽头各有一只电容，不能并在一起 |
| T2 | 许多变压器模块和集成变压器的 RJ45 在内部把中心抽头连在一起，要仔细选型。连在一起可能降低性能。 | 说明 | 30 | 变压器或集成 RJ45 的数据手册内部电路 |
| T3 | **不要**把中心抽头接到电源电压。 | 要求 | 30、38 | 原理图 |
| T4 | 线路侧变压器的每个中心抽头应各自通过 **75 Ω** 电阻端接到一个公共节点，公共节点再通过 **1000 pF、2 kV** 电容接机壳地。 | 建议（should） | 30 | 原理图 + BOM 的阻值、容值和耐压 |
| T5 | ISET：电流校准参考引脚**必须**通过 **6.0 kΩ、1%** 电阻接地。这是所接 PHY 的引脚。 | 要求 | 30 | 原理图 + BOM；对照所用 PHY 的数据手册 |
| T6 | 只需要 10/100 Mbps 链路时，建议关闭 1000BASE-T 能力的自协商通告，避免与千兆对端连接失败。也可以启用 “链路速率自动降速” 功能。 | 建议 | 30 | 软件配置 |
| T7 | 10/100 Mbps 端口（图 14-2）：用差分对 A 和 B，C 和 D 不接。两个芯片侧中心抽头各自独立通过 0.1 µF 接信号地。两个线路侧中心抽头各自通过 75 Ω 到公共节点，再经 1000 pF、2 kV 接机壳地。 | 建议 | 31 | 原理图 |
| T8 | 10/100 Mbps 端口未用的 RJ45 引脚按 (4, 5) 和 (7, 8) 成对短接，各经一只 75 Ω 电阻接到同一个公共节点。 | 建议 | 31 | 原理图 |
| T9 | RJ45 连接器的金属外壳直接接机壳地。 | 建议 | 31 | 原理图；`inspectNet` 读外壳焊盘所在网 |

### 14.2 机壳地（第 31–32 页）

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| T10 | 信号地只延伸到变压器的边缘。变压器下方、连接器下方以及两者之间的区域**不应有信号地**。 | 建议（should） | 31 | 逐层 `inspectRegion` 取变压器到 RJ45 的区域，看有没有信号地铜 |
| T11 | 有真正的机壳地时，连接器外壳和线路侧端接应接到它。没有时，把 “机壳地” 用充足的铜沿板边引到可以连接数字地的地方，最好远离敏感器件，可以靠近电源连接器。 | 建议 | 31 | `inspectNet` 读机壳地网的铜和连接点 |
| T12 | 建议在 RJ45 周围做一块较小的、独立的机壳（大地）平面，并在所有层上镜像这块平面。 | 建议 | 31 | 逐层 `inspectRegion` |
| T13 | 其他电压平面、信号走线、元件都不应在这块机壳地的 **0.250 inch**（250 mil）以内。 | 建议（should） | 31 | 逐层 `inspectRegion` 取机壳地外扩 250 mil 的范围，列出落入的图元 |
| T14 | 放一个大的贴片封装（SMD_1210）连接机壳地和数字地，方便 EMI 测试时尝试不同接地方式：不贴则两地分开，贴 0 Ω 则直连。要得到最佳性能，用电容或铁氧体磁珠连接。 | 建议 | 31–32 | 原理图 + `inspectBoard` 找跨接封装 |

图 14-1（千兆连接）和图 14-2（百兆连接）没有转绘。图 14-1 标注 4 × 0.1 µF 到信号地、4 × 75 Ω 加 1000 pF/2 kV 到机壳地。

**与 TI SNLA387 的差别**：[snla387.md](snla387.md) 的大地禁布带是 20 mil，这里是 0.250 inch。两份文档针对不同厂商的器件，不要互相引用数值。

## 15. 布局注意事项

（第 33–34 页）

### 高速布局通则（第 33 页）

原文说下面这些标准高速布局手法**必须**遵守。

| 编号 | 内容 | 类型 | 页 | 板上取证 |
|---|---|---|---|---|
| L1 | 信号过孔数量减到最少。 | 要求 | 33 | `inspectNet` 的过孔清单 |
| L2 | 不用 90 度拐角。用 45 度拐角，圆弧走线更好。 | 要求 | 33 | `inspectNet` 的线段端点；`capture_board_view` |
| L3 | 走线必须只参考一个电源平面或地平面。高速走线不能跨越相邻层上的平面分割。 | 要求 | 33 | `inspectRegion` 取相邻层在走线投影下的铺铜边界 |
| L4 | 为了减小串扰，信号的特性阻抗应主要由到参考平面的距离决定，而不是由到相邻走线的距离决定。 | 要求（列在 must 清单里，句内用 should） | 33 | 叠层表 + 线距 |
| L5 | 走线之间留尽可能大的间距。不要让两条线以固定的小间距并行很长一段。 | 要求 | 33 | `inspectRegion` + `inspectNetRules` |
| L6 | 尽量缩短走线，尤其是高速单端信号（例如 DDR）和甚高速差分信号（例如 QSGMII、XFI/SFI、SFP28）。 | 要求 | 33 | `inspectNet` 的长度 |

### 高速差分对（第 33 页）

适用于 XFI、SFI、QSGMII、SGMII、PCIe。

| 编号 | 内容 | 类型 | 页 | 板上取证 |
|---|---|---|---|---|
| L7 | **必须**按 **100 Ω** 差分走线。 | 要求 | 33 | 叠层表 + 场求解器 + 线宽线距。只有线宽时证据不足 |
| L8 | 差分对之间留尽可能大的间距。**3*W**（W 是线宽）是**绝对下限**。条件允许时留 **5*W** 甚至 **10*W**。 | 3*W 是要求；5*W、10*W 是建议 | 33 | 相邻差分对最近两条线的距离与线宽之比 |
| L9 | 差分对之间使用保护线或保护铜时，走线到保护铜的间距用与对间相同的限值（3*W、5*W 或 10*W），减小保护铜对阻抗的影响，尤其是靠近它的那一条线。保护铜要沿途**频繁**打孔接到内层地平面。不接地的保护线是很好的天线。 | 要求（原文用祈使句） | 33 | `inspectRegion` 取保护铜和它上面的过孔 |
| L10 | 对内偏斜（P、N 长度差）**必须**尽量小。原文举例：10 Gbit/s 的走线，对内偏斜 **3 mm** 相当于 **20 ps**，即一个比特的 **20%**，会让差分接收端读到过大的抖动。 | 要求尽量小；3 mm/20 ps 是示例，**不是限值** | 33 | `inspectNet` 读 P、N 两个网的长度差 |

未给数值：对内偏斜的上限、差分对的最大长度、过孔数量上限、交流耦合电容的位置。

### 10/100/1000BASE-T 信号（第 33 页）

| 编号 | 内容 | 类型 | 页 | 板上取证 |
|---|---|---|---|---|
| L11 | 从 PHY 到变压器、从变压器到 RJ45，每个端口**必须**按 4 对 **100 Ω** 差分对走线。 | 要求 | 33 | 叠层表 + 场求解器 |
| L12 | 让这些信号远离噪声源。PHY 到变压器之间拾取的差分噪声（以及部分共模噪声）、变压器到 RJ45 之间拾取的差分和共模噪声，最终都变成 UTP 线缆上的辐射。 | 要求（important） | 33 | `inspectRegion` 取 MDI 走线周围的其他网络 |
| L13 | 差分对的两条线保持等长。长度差会把差分信号转成共模，同样变成线缆辐射。 | 要求（important） | 33 | `inspectNet` 读长度差 |
| L14 | Ref_Filt 引脚上的电容用于滤波内部参考偏置。Ref_Rext 引脚上的电阻设定 PHY 的内部参考偏置，**必须**用 **2 kΩ、1%** 电阻。这两个引脚属于外接 PHY。它与 T5 的 ISET 6.0 kΩ 是不同的引脚名和阻值，按实际 PHY 的数据手册确认用哪一条。 | 要求 | 33 | 原理图 + BOM + PHY 数据手册 |

未给数值：MDI 走线长度上限、对内长度差上限、对间间距。

### DDR SDRAM（第 33–34 页）

| 编号 | 内容 | 类型 | 页 | 板上取证 |
|---|---|---|---|---|
| L15 | 字节通道 0（DQ[7:0]、DM0、DQS0_c/t）等长约束：**1 mm**。 | 要求（same-length constraints） | 33 | `inspectNet` 逐网求和，组内最长减最短 |
| L16 | 字节通道 1（DQ[15:8]、DM1、DQS1_c/t）：**1 mm**。 | 要求 | 33 | 同上 |
| L17 | 原文还列了字节通道 2（DQ[23:16]）、3（DQ[31:24]）、4/ECC（DQ[39:32]），各 1 mm。但 §5.3 说控制器只有两个字节通道，表 5-3 也只有 DQ[15:0]。这三行对 LAN969x 没有对应引脚。 | 原文不一致 | 33 | 不适用；报告里注明 |
| L18 | 命令通道（地址、时钟、控制）：**1 mm**。 | 要求 | 33 | 同上 |
| L19 | 到每只 RAM 的走线长度也必须匹配，最大偏斜 **1 mm**。 | 要求 | 33 | 多只 RAM 时分段比较 |
| L20 | 命令通道信号必须在走线末端用中点端接。原文列出的信号：A[17:0]、BA[2:0]、BG[1:0]、Ck_t/c、CKE[1:0]、ODT[1:0]、ACT_n、CS_n[1:0]、PAR。（表 5-3 写的是 BA[1:0]。） | 要求 | 33 | 原理图 |
| L21 | DDR 走线阻抗：这里印作 “**6 Ω 到 120 Ω**”，与第 8 页的 40 Ω 到 80 Ω 不一致，见 D3。CK_t/c 和 DQS 差分阻抗 100 Ω（这里写 DQS[4:0]，器件只有 DQS[1:0]）。 | 建议；原文不一致 | 33 | 见 D3、D4 |
| L22 | DDR_RZQ 偏置 240 Ω 到 VSS。DDR_ALERT_n 上拉到 VDD 或参考电源（表 5-3 写的是 VDDIODDR）。VREFOCA、VREFODQ 是内部产生的参考电源输出，只有一只 16 位 RAM 时可以直接接到 RAM 的参考引脚；当前设计在 DDR4 里不用它们，软件也不支持这两个输出。参考电源也可以从外部供到 ZCTRL，但器件目前不支持，该引脚应悬空。参考设计还演示了用电阻分压做参考电源。 | 说明 | 33–34 | 原理图 |

这一节的等长单位是 mm，没有按内外层折算，也没有给出相对 DQS 还是组内互比。报告时写明量法。另一款处理器的 DDR 指南见 [review-am64x-ddr-layout](../../review-am64x-ddr-layout/SKILL.md)，数值不能互换。

### 低速串行接口与电源（第 34 页）

| 编号 | 内容 | 类型 | 页 | 板上取证 |
|---|---|---|---|---|
| L23 | 低带宽串行接口的边沿也很快。多负载时钟（MDC、I2C_SCL、SGPIO_CLK、SPI_CLK）要避免反射：时钟网按**菊花链**走线，从源到第一个负载，再到下一个负载，最后到并联端接网络。 | 要求（important、祈使句） | 34 | `inspectNet` 读线段端点，看有没有星形分叉或长残桩；端接电阻是否在链的末端 |
| L24 | MDIO 和 I2C_SDA 上的上拉**必须**有，位置可以放在任何方便的地方。 | 要求 | 34 | 原理图 |
| L25 | 所有电源**必须**按平面布线。 | 要求 | 34 | `inspectRegion` 取电源层的铺铜 |
| L26 | 限制过孔共用（多个电源引脚接到同一个过孔）。理想情况是每个电源引脚通过一个专用过孔接到对应的电源平面。 | 建议（ideally） | 34 | `inspectNet` 读电源网在 BGA 区域的过孔与焊盘对应关系 |
| L27 | **必须**使用贴片的本地去耦电容，并尽可能靠近电源引脚。 | 使用是要求；靠近是建议 | 34 | `inspectBoard` + `inspectNet` |
| L28 | 模拟电源**必须**用铁氧体磁珠与其余电源隔离（同 P3）。 | 要求 | 34 | 原理图 |
| L29 | REF_REXT 电阻和 REF_FILT 电容用**同一个接地点**。 | 要求（原文用祈使句） | 34 | `inspectNet` 读这两只元件的地端是否汇到同一点 |
| L30 | 仿真完成的设计，布局过程中也可以仿真选定的信号。电源完整性：压降和电流密度。原文举例，1.0 V 电源上的小压降很快累积到标称电压的百分之几。有问题时可以加宽平面、加厚铜（例如 ½ oz 改 2 oz），或在负载处给 DC/DC 加远端采样点。 | 建议（原文用祈使句，没有 must） | 34 | 仿真报告 |
| L31 | 信号完整性：DDR、SGMII、SERDES、QSGMII、SFI、XFI 速率很高，有时在布局文件上仿真比在实板上测量更合适。做不了完整仿真时，至少仿真多通道接口中的一个通道。Microchip 提供 IBIS 或 IBIS-AMI 模型，适用时对目标信号和相邻串扰源都用更准确的 IBIS-AMI 模型。 | 建议 | 34 | 仿真报告 |

## 16. 其他功能

（第 35–36 页）

这些信号大多是 GPIO 的复用功能，许多有多个可选位置。

**表 16-1 CAN 控制器的 GPIO**（第 35 页）

| 接口 | 索引 | 复用功能 | Rx | Tx |
|---|---|---|---|---|
| CAN FD 0 | A | ALT3 | GPIO26 | GPIO25 |
| CAN FD 0 | B | ALT3 | GPIO38 | GPIO37 |
| CAN FD 1 | A | ALT3 | GPIO35 | GPIO34 |
| CAN FD 1 | B | ALT2 | GPIO43 | GPIO42 |

**表 16-2 风扇控制器的 GPIO**（第 35 页）

| 信号 | 索引 | 复用功能 | GPIO | 备注 |
|---|---|---|---|---|
| TACHO | A | ALT1 | GPIO26 | 硬件脉冲计数输入 |
| TACHO | B | ALT1 | GPIO53 | 同上 |
| PWM | A | ALT1 | GPIO25 | 脉宽调制输出 |
| PWM | B | ALT1 | GPIO52 | 同上 |

图 16-1 是 12 V 风扇电路：风扇接口由 12 V 供电，用 PWM 控制的 FET 做地侧斩波来调节风扇功率。电路没有转录。

**表 16-3 恢复时钟输出的 GPIO**（第 36 页）

| 信号 | 索引 | 复用功能 | RC0 | RC1 | RC2 |
|---|---|---|---|---|---|
| SYNCE_RC | A | ALT1 | GPIO27 | GPIO28 | GPIO29 |
| SYNCE_RC | B | ALT1 | GPIO55 | GPIO54 | GPIO56 |

**表 16-4 功能安全信号的 GPIO**（第 36 页）

| 信号 | 索引 | 复用功能 | FUSA1 | FUSA2 |
|---|---|---|---|---|
| Functional safety | — | ALT2 | GPIO25 | GPIO26 |

FuSa[1] 输出 CPU 时钟 PLL 的 16 分频。FuSa[2] 是 CPU 时钟 PLL 失锁时器件发出的 Dying Gasp 中断输出。

**表 16-5 时钟监视输出的 GPIO**（第 36 页）。PLL 输出信号经 16 分频后输出。

| 信号 | 复用功能 | CPU_CLK | DDR_CLK | SWITCH_CORE_CLK |
|---|---|---|---|---|
| CLK_MON | ALT3 | GPIO9 | GPIO10 | GPIO11 |

**表 16-6 PTP 引擎的 GPIO**（第 36 页）。共 8 个 PTP 引擎，各自可设为输入或输出。

| 引擎 | 索引 | 复用功能 | PTP0 | PTP1 | PTP2 | PTP3 | PTP4 | PTP5 | PTP6 | PTP7 |
|---|---|---|---|---|---|---|---|---|---|---|
| PTP | A | ALT1 | GPIO30 | GPIO31 | GPIO32 | GPIO42 | GPIO43 | GPIO44 | GPIO45 | GPIO46 |
| PTP | B | ALT3 | GPIO17 | GPIO18 | GPIO19 | — | — | — | — | — |
| PTP | C | ALT4 | — | — | — | GPIO57 | GPIO58 | GPIO59 | GPIO60 | — |

**表 16-7 IRQ 的 GPIO**（第 36 页）。共 6 个中断信号，各自可配置为到内部或外部 CPU 系统的中断源或中断目的。

| 中断 | 索引 | 复用功能 | IRQ0_IO | IRQ1_IO | IRQ2_IO | IRQ3_IO | IRQ4_IO | IRQ5_IO |
|---|---|---|---|---|---|---|---|---|
| IRQ_IO | A | ALT1 | GPIO0 | GPIO1 | GPIO11 | GPIO12 | GPIO13 | — |
| IRQ_IO | B | ALT3 | — | — | — | — | — | GPIO29 |
| IRQ_IO | C | ALT3 | — | — | — | — | — | GPIO41 |
| IRQ_IO | D | ALT1 | — | — | — | — | — | GPIO63 |

| 编号 | 内容 | 类型 | 页 | 取证 |
|---|---|---|---|---|
| Z1 | 用到中断信号时，要上拉到对应的电源电压 VDDIO。 | 要求（remember to） | 36、39 | 原理图 |
| Z2 | CAN FD 需要外接收发器。 | 要求 | 38 | 原理图 |
| Z3 | 风扇：表 17-1 建议用兼容 “20 kΩ PWM 控制” 的风扇。原文印的单位是 kΩ，很可能是 kHz 的排印错误，本文件照录。 | 建议；单位存疑 | 38 | 风扇数据手册 |
| Z4 | SyncE：检查是否需要外部 DPLL。 | 检查项 | 38 | 系统时钟方案 |
| Z5 | 功能安全信号和时钟监视输出建议留测试点，用于板级调试。 | 建议 | 38 | `inspectBoard` 找测试点 |
| Z6 | PTP：按客户的 PTP 精度要求决定是否需要外部 DPLL。尽量沿用参考设计的 1PPS 用法。 | 建议 | 39 | 系统时钟方案 |

## 17. 硬件检查表汇总

**表 17-1 硬件设计检查表**（第 37–39 页）。原表还有 “√” 和 “Notes” 两个空白栏，供设计者填写。

| 章节 | 检查项 | 说明 | 页 |
|---|---|---|---|
| 2.0 通用事项 | 2.1 参考资料 | 所有必需文档在手。 | 37 |
| | 2.2 引脚核对 | 引脚与数据手册一致，并沿用参考设计的 GPIO 用法，减少软件工作量。 | 37 |
| | 2.3 配置脚 | 核对 VCORE[3:0] 与启动方式一致，REFCLK_SEL 选择了内核参考时钟源。 | 37 |
| 3.0 电源与地 | — | 每路电源有大容量和高频去耦电容。 | 37 |
| | — | 模拟电源通过铁氧体磁珠与数字电源隔离。 | 37 |
| | — | 核对上电顺序。 | 37 |
| | — | 把裸露焊盘通过散热过孔阵列接到 GND。这一条**只出现在汇总表里**，正文第 3 节没有提到裸露焊盘，图 3-2 画的器件是球栅引脚。 | 37 |
| 4.0 参考时钟 | 4.1 差分时钟 | 检查差分时钟是否符合规格。参考时钟输入电压范围看数据手册。建议用 CML 或 LVPECL（原文印作 LCPECL）。 | 37 |
| 5.0 CPU 系统 | 5.1 内部 CPU 自动启动 | 核对 VCORE[3:0] 配置。 | 37 |
| | 5.2 QSPI 接口 | 核对 NOR Flash 的数据宽度、容量和连接。建议用与参考板同一系列的器件。 | 37 |
| | 5.3 DDR 存储控制器 | 各 DDR 通道之间的走线长度必须匹配，最大偏斜 1 mm。差分信号阻抗 100 Ω，单端 40 Ω ~60 Ω。建议用与参考设计相同的 DDR 器件。仿真该接口的信号完整性。 | 37 |
| | 5.4 SDMMC 控制器 | 确认 SDMMC 的用法与 VCORE[3:0] 启动方式一致。 | 37 |
| | 5.5 外部 CPU 模式 | 核对 VCORE[3:0] 配置。核对用作外部 CPU 管理接口的 SPI 从端或 MIIM 从端。 | 37 |
| 6.0 端口配置 | 6.1 SerDes 接口 | 核对连接和可能需要的交流耦合。 | 37 |
| | 6.2 端口映射 | 启用端口的总带宽不超过所选料号的上限。端口映射在表 6-2 支持的范围内。 | 37 |
| | 6.3 MAC 对 MAC 连接 | 建议交流耦合。核对信号方向。 | 37 |
| | 6.4 SFP 端口 | 逐一核对 SFP 信号。建议把 SFP 模块的 RX_LOS 通过 SGPIO 或 GPIO 接到交换芯片。 | 37 |
| 7.0 并行 MAC 接口 | 7.0 并行 MAC 接口 | 核对对端是否也支持 1.8 V IO，否则需要电平转换。 | 38 |
| | 7.1 RGMII | TX 组内、RX 组内走线长度匹配在 7 mm 以内。没有走线延时时启用 2.0 ns 内部延时。仿真 RGMII 信号。 | 38 |
| | 7.2 RMII | 核对时钟方向是输入还是输出模式。 | 38 |
| 8.0 Flexcom 接口 | 8.0 Flexcom 接口 | 核对所接器件是否支持 1.8 V IO，否则需要电平转换。 | 38 |
| | 8.1 USART/UART | 留出 UART 做 CLI 调试，优先 Flexcom 0，它是启动监控 UART。 | 38 |
| | 8.2 TWI/I2C | 必须上拉。只有 Flexcom 1 支持给相同地址的 I2C 从器件（如 SFP 模块）提供复用时钟输出。 | 38 |
| | 8.3 TWI/I2C 时钟复用 | 原表这一行印的是 “确认 SPI 的用法与 VCORE[3:0] 启动方式一致”，内容与行标题不对应，照录。 | 38 |
| | 8.4 SPI 主机或从端 | 核对所接器件是否支持 1.8 V IO，否则需要电平转换。 | 38 |
| 9.0 USB ULPI | — | 需要外接 USB PHY。 | 38 |
| 10.0 SGPIO | — | 核对交换端口到 SGPIO 端口的映射，用于链路/活动 LED 输出和 RX_LOS 输入。 | 38 |
| 11.0 MII 管理接口 | — | MDIO 用 1.5 kΩ 上拉；接多只 PHY 时 MDC 加末端端接。按图 11-1 的布局。 | 38 |
| 12.0 GPIO 复用 | — | 核对所接器件是否支持 1.8 V IO，是否需要电平转换。 | 38 |
| 13.0 JTAG | — | 不兼容 5 V，只支持 1.8 V 电平。 | 38 |
| 14.0 CAT5 介质接口 | — | 核对变压器连接，中心抽头不接电压。建议做机壳地（原文印作 “chassis group”）。 | 38 |
| 15.0 布局注意事项 | — | 遵守该节的布局规则。 | 38 |
| 16.0 其他功能 | 16.1 CAN FD | 需要外接收发器。 | 38 |
| | 16.2 风扇控制器 | 建议用兼容 20 kΩ PWM 控制的风扇（单位照原文）。 | 38 |
| | 16.3 SyncE 恢复时钟 | 检查是否需要外部 DPLL。 | 38 |
| | 16.4 功能安全 | 建议留测试点用于调试。 | 38 |
| | 16.5 时钟监视输出 | 建议留测试点用于调试。 | 38 |
| | 16.6 PTP 引擎 | 按 PTP 精度要求决定是否需要外部 DPLL。尽量沿用参考设计的 1PPS 用法。 | 39 |
| | 16.7 中断控制器 | 确认要用的中断引脚已上拉。 | 39 |

## 原文内部不一致的地方

审查时遇到这些条目，把原文的几种说法都列出来，结论写 “原文不一致，以数据手册和参考设计为准”。

| 主题 | 说法 A | 说法 B | 页 |
|---|---|---|---|
| DDR 走线阻抗 | 40 Ω 到 80 Ω（§5.3） | “6 Ω 到 120 Ω”（§15）；单端 40 Ω ~60 Ω（表 17-1） | 8、33、37 |
| DDR 字节通道数 | 两个字节通道，16 位（§5.3、表 5-3） | 列出字节通道 0–4、DQ[39:0]、DQS[4:0]（§15） | 7、33 |
| DDR 命令线端接 | 必须在末端用中点端接（§5.3、§15） | 端接电阻可能不需要（§5.3 紧接着的一条） | 8、33 |
| DDR Bank 地址位宽 | BA[1:0]（表 5-3） | BA[2:0]（§15） | 7、33 |
| DDR_ALERT_n 上拉 | 到 VDDIODDR（表 5-3） | 到 VDD 或参考电源（§15） | 7、33 |
| RGMII 接口编号与 GPIO | MAC_x_1 在 GPIO54–65，MAC_x_0 在 GPIO42–53（表 7-1） | RGMII0 在 GPIO54–65，RGMII1 在 GPIO42–53，TX 组内引脚次序也不同（表 12-1） | 17、27–28 |
| SD1_CMD 的复用功能 | ALT4（表 5-4） | ALT1（表 5-5 的 MMC1_CMD、表 12-1 的 SDMMC1_CMD） | 10、11、27 |
| GPIO1 的 ALT1 | IRQ0_IO（表 12-1） | IRQ1_IO（表 16-7） | 26、36 |
| JTAG_SEL 极性 | 高选测试 TAP（表 2-1、§13 正文、表 13-1） | 图注 “JTAG_SEL=1: CPU tap”（图 2-1、4-1、13-1） | 2、5、29 |
| SFP RX_LOS | 接到交换芯片至关重要（§6.4） | 建议接（表 17-1） | 15、37 |
| 外接 PHY 的偏置电阻 | ISET 6.0 kΩ 1%（§14） | Ref_Rext 2 kΩ 1%（§15） | 30、33 |
| RGMII 等长 | 7 mm 括注 300 mil | 7 mm 约为 276 mil | 16 |
| 裸露焊盘 | 正文未提 | 表 17-1 要求经散热过孔接 GND | 37 |

## 本文件不包含的内容

- 所有原理图类的图：图 2-1（配置脚）、3-1（电源引脚）、3-2（地引脚）、4-1（参考时钟）、5-1（QSPI0 接 NOR Flash）、5-2 和 5-3（不用 DDR 时的接法）、5-4（eMMC）、9-1 和 9-2（USB）、13-1（JTAG）、16-1（风扇）。图里的球号、位号和元件值没有转录，需要时打开原页或参考设计原理图。
- 图 7-1、7-2（RGMII、RMII 连接）、图 8-1（Flexcom 框图）、图 10-1（SGPIO 时序）、图 11-1（MDC/MDIO 多 PHY）、图 14-1、14-2（变压器连接）只做了文字说明，没有转绘。
- 表 12-1 里标示配置脚的黄色底色。
- 原文没有给出的数值：SerDes、PCIe、SGMII、QSGMII 差分对的最大长度、对内偏斜上限、过孔数上限、交流耦合电容容值；ULPI 和 USB D+/D− 的布局规则；RMII 的等长限值；去耦电容的数量和到引脚的距离；参考时钟的抖动限值（原文指向数据手册）。
- LAN969x 数据手册、勘误表、EV23X71A 参考设计、EVB-LAN9696-24port 硬件手册的内容。原文只是引用它们。
- 外接铜缆 PHY、USB PHY、DDR 器件、SFP 模块各自的要求。以各器件的数据手册和 SFP MSA 为准。
