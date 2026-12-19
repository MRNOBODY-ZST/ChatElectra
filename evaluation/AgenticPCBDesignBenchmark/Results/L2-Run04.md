# L2 USB 转 TTL · Run04

两款板均为两层、单面贴装，USB-C 在左，右侧排针从上到下为 **5V 输出、TX、RX、GND**，串口电平为 **3.3 V**。与 [Run03](L2-Run03.md) 相比，CP2102 版板框面积缩小 **41.1%**，CH340N 版缩小 **35.7%**。两版保存重开后，原理图 DRC、PCB DRC 和飞线均为零。

| 版本 | 可编辑工程 | 整板与局部 | 板框长 × 宽 | 面积 | 导线总长 | 过孔 |
|---|---|---|---|---:|---:|---:|
| CP2102 | [PCB](L2A-CP2102-Run04/L2A-CP2102-Run04-PCB.epro) · [原理图](L2A-CP2102-Run04/L2A-CP2102-Run04-SCH.epro) | [整板](L2A-CP2102-Run04/Preview.png) · [去耦与复位](L2A-CP2102-Run04/Power.png) | 25.146 × 13.538 mm | 340.43 mm² | 196.41 → 157.61 mm | 27 → 20 |
| CH340N | [PCB](L2B-CH340N-Run04/L2B-CH340N-Run04-PCB.epro) · [原理图](L2B-CH340N-Run04/L2B-CH340N-Run04-SCH.epro) | [整板](L2B-CH340N-Run04/Preview.png) · [LDO 与去耦](L2B-CH340N-Run04/Power.png) | 25.806 × 14.402 mm | 371.66 mm² | 174.56 → 143.75 mm | 19 → 20 |

原板均为 30.734 × 18.796 mm。面积按板框中心线计算，USB-C 伸出部分另计。导线总长统计铜层 LINE，包含 USB 和接地支路，排除铜皮和垂直孔长。在线工程中打开 `L2A-CP2102-Run04` 或 `L2B-CH340N-Run04` 即可查看配对设计。表中原理图和 PCB 是分别导出的文档。

## CP2102

![CP2102 板正面](L2A-CP2102-Run04/Preview.png)

C4 和 C2 两颗 100 nF 电容按 [CP2102](https://www.silabs.com/documents/public/data-sheets/CP2102-9.pdf) 的 VDD、REGIN 脚序并排放，右端接芯片，左端各自落地孔。R9 的信号端正对 9 脚，焊盘边距 0.44 mm。一根垂直线连到 RST。收发灯分列缓冲器两侧，TX_L 和 RX_L 均在顶层直连，省去四颗过孔。

| 比较对象 | Run03 | Run04 |
|---|---:|---:|
| RXD 整网 | 25.50 mm | 10.64 mm |
| RST_N 整网 | 3.73 mm | 1.17 mm |
| REGIN 7 脚至 C2 电源端 | 5.08 mm | 2.34 mm |
| VDD 6 脚至 C4 电源端 | 2.09 mm | 1.41 mm |
| VBUS 整网 | 49.58 mm | 43.16 mm |
| 3V3 整网 | 27.61 mm | 27.85 mm |

100 nF 旁路占据最靠近芯片的位置，4.7 µF 的 C3 在外侧。3V3 另给上拉和缓冲器供电。TXD 在底层水平穿过 RXD 分支下方，两颗换层孔保留。

## CH340N

![CH340N 板正面](L2B-CH340N-Run04/Preview.png)

[TLV75533](https://www.ti.com/lit/ds/symlink/tlv755p.pdf) 的输入、输出电容分别放在 LDO 两侧，均直线接入。[CH340N](https://cdn.sparkfun.com/assets/5/0/a/8/5/CH340DS1.PDF) 的 V3 和 VCC 同接 3V3，C3 从 8 脚直出 1.00 mm，焊盘边距 0.44 mm。TXD 通过底层跨过 RXD，保持两版排针同序。相对 Run03，TXD 增加两个换层孔，供电减少两个孔，地网增加一个孔。

| 比较对象 | Run03 | Run04 |
|---|---:|---:|
| RXD 整网 | 12.14 mm | 9.02 mm |
| TXD 整网 | 11.55 mm | 13.14 mm |
| RX_L / TX_L 整网 | 11.69 / 9.70 mm | 2.71 / 2.05 mm |
| LDO 输入至 C1 电源端 | 2.95 mm | 1.62 mm |
| LDO 输出至 C2 电源端 | 2.06 mm | 1.90 mm |
| VBUS / 3V3 整网 | 42.81 / 24.25 mm | 37.06 / 20.66 mm |

走线复核器在 U4.3 至 U1.7 找到一条短 0.55 mm 的 RXD 候选，最长斜段为 2.87 mm。短角候选能省 0.17 mm，需三个转角。本版采用两个转角，收发线平行出脚。

## 复查

| 检查 | CP2102 | CH340N |
|---|---|---|
| 保存重开 | [24 个器件，97 个焊盘，18 个网络](L2A-CP2102-Run04/check.json) | [23 个器件，77 个焊盘，17 个网络](L2B-CH340N-Run04/check.json) |
| 封装与连接 | [BOM](L2A-CP2102-Run04/BOM.csv) · [焊盘](L2A-CP2102-Run04/Pins.csv) · [网络](L2A-CP2102-Run04/Nets.csv) | [BOM](L2B-CH340N-Run04/BOM.csv) · [焊盘](L2B-CH340N-Run04/Pins.csv) · [网络](L2B-CH340N-Run04/Nets.csv) |
| 去耦与回流 | [5 组焊盘与地孔](L2A-CP2102-Run04/PinPaths.json) | [4 组焊盘与地孔](L2B-CH340N-Run04/PinPaths.json) |
| 最长普通斜段 | [3V3 底层 1.76 mm](L2A-CP2102-Run04/Style.json) | [TXD 底层 1.81 mm](L2B-CH340N-Run04/Style.json) |

两版的 17 颗电阻和 5 颗 100 nF 电容改为英制 0402，1 µF 和 4.7 µF 保持 0603。逐脚核对配对文档和 Run03，网络、器件唯一 ID、阻容值和接口顺序一致。非 USB 导线没有超过 2 mm 的斜段，所有导线均为水平、垂直或 45°。

按[焊盘与回流复查](../../../.agents/skills/pcb-routing-style/references/pin-paths.md)测量引脚到器件的导线，端点偏移另列。9 组电容均为电源端靠近目标脚，各组的电容地孔与芯片地孔之间直线均在底层实填地铜内。按[绕行与过孔检查](../../../.agents/skills/pcb-routing-style/references/route-audit.md)分别指定 RXD、TXD、RX_L、TX_L 为普通信号，USB_P、USB_N 单列。

### USB 两个方向

| 板 | A6 → D+ | A7 → D− | B6 → D+ | B7 → D− | USB-C 到 U2 焊盘铜边距 |
|---|---:|---:|---:|---:|---:|
| CP2102 | 7.243 mm | 7.246 mm | 11.262 mm | 11.664 mm | 1.671 mm |
| CH340N | 6.465 mm | 6.465 mm | 10.483 mm | 10.882 mm | 1.595 mm |

A6、A7 至 U1 的 6 mil 顶层主线投影均落在连续底层地铜内。B6 用两颗过孔跨接 A6，B7 在顶层接 A7。表中长度不含垂直孔长。铜边距按两器件相向焊盘的 X 方向边缘量取。打样前核实层叠与阻抗、USB 壳体及后焊工具空间、LDO 电容直流偏压下的有效容量。实物验证包括两面枚举、收发、ESD 和过流动作。

### 接线

H1.1 取自 USB，经 [F1 自恢复保险丝](https://www.lcsc.com/zh-TW/product-detail/C52748002.html) 输出，保持电流标称 100 mA。外设另有电源时悬空该脚，F1 不提供防倒灌。H1.2 TX 接对端 RX，H1.3 RX 接对端 TX，H1.4 共地。TX、RX 均有 [330 Ω 串阻](https://www.lcsc.com/product-detail/C25104.html) 和接口侧瞬态钳位，按 3.3 V 逻辑使用。
