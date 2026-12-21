# L3 · STM32F411CEU6 双层开发板 · Run02

**一颗 TI TPS25730AD 取代原 PD 控制器、Q1、Q2 和栅极控制电路。** 主控转到 45°，按出脚顺序重排 J1、J2。28 条 GPIO 主线全在顶层直达排针，板框面积缩小 9.0%。与 [Run01](../L3-STM32F411-Run01/README.md) 相比，**两排共 32 个位置中有 29 个换了信号，旧底板和线束需按[迁移表](Pinout.csv)重新核对。**

[配对工程](L3-STM32F411-Run02.epro) · [交互板图](Review.html) · [嘉立创画布](Preview.png) · [主控原理图](CoreSheet.png) · [电源原理图](PowerSheet.png) · [电源计算与样板验收](Power.md) · [BOM](BOM.csv) · [检查记录](check.json)

![正面，左边为 USB-C 与功率输出，中间为 SWD，右边是 45° 放置的主控和两组晶体](Front.png)

在嘉立创 EDA 专业版的 `AgenticPCBDesignBenchmark` 工程中打开 **L3-STM32F411-Run02**。Run01 保持原样。本地查看时把 `Review.html`、`Front.png` 和 `Back.png` 放在一起，用浏览器打开 HTML。点「TI 受电」切到背面定位 U3，搜 `J1.2` 可沿 PA5 追到 U1.15。交互图可查看 8 个功能分组、70 组引脚路径和 58 个网络。

## 电源改了哪里

上一版两颗大管用于 USB PD 输入通断。U3 换成 **TPS25730ADREFR**，由内部背靠背开关完成这一段。依据 [TI 典型应用图 9-5 和布局示例](https://www.ti.com/lit/ds/symlink/tps25730a.pdf#page=45) 与 [TPS25730AEVM 设置](https://www.ti.com/lit/ug/slvudq2a/slvudq2a.pdf#page=6) 核对 ADC 分压、开关方向、裸焊盘和电容。原控制器与两管的焊盘外接矩形面积之和为 85.05 mm²，新 U3 为 28.16 mm²，减少 66.9%。此数值不含外围器件、间隙或散热铜。

- **J5 大功率输出**走 USB1 → U3 → `PD_5V` → U6 → L1 → `3V3_HP`。U6 是 [TPS566231RQFR 同步降压器](https://www.ti.com/lit/ds/symlink/tps566231.pdf)，两只功率开关也在芯片内。J5 上端 1 脚为正，下端 2 脚为地。输出 15 W 在 3.3 V 下约需 4.55 A。
- **逻辑供电**从 U3 开关前的 VBUS 经 U5 TLV75533 取得。D1 只显示逻辑轨有电。输入限 5 V，D2 阴极接 VBUS 用于拔线负向钳位。U5 仍有正向过压风险，首板要测热插拔尖峰、逻辑支路电流及温升。
- **大功率输出的条件**是电源明确提供 5 V / 5 A 固定 PDO，使用 5 A 电子标记线并实测协商成功。U3 配置为失配关断。先在 J5 空载下测试普通 USB、低功率合同、掉电和重新协商。确认失配断开、母线安全后再分级加载。板上没有独立的 5 A 精密总限流。
- 本次 [WEBENCH Power Designer](https://webench.ti.com/power-designer/switching-regulator) 求解页维护，采用 TI 原厂资料和计算。**尚未完成实物协商、热稳态和 J5 持续 15 W 验证。** [Power.md](Power.md) 列有电流余量、有效容值要求、铜路压降、失配测试及判退条件。

![背面可见 U3、U2、复位阻容和部分输入电容，U3 的 R7 至 R10 配置分压在正面](Back.png)

## 脚序与双面布局

从正面看，USB-C 朝左。两排针距 2.54 mm，排距 27.94 mm。下表按引脚号递增列出。

| 接口 | 1 脚位置 | 依次连接 |
|---|---|---|
| J1 上排 | 右端 | +3V3、PA5、PA6、PA7、PB0、PB1、PB2/BOOT1、PB10、PB12、PB13、PB14、PB15、PA8、PA9、PA10、GND |
| J2 下排 | 左端 | PA15、PB3、PB4、PB5、PB6/SCL、PB7/SDA、PB8、PB9、PC13、NRST、PA0、PA1、PA2、PA3、PA4、GND |
| J3 调试 | 上端 | +3V3 目标参考、SWDIO、SWCLK、NRST、GND |
| J4 启动 | 左端 | +3V3、BOOT0、GND。短接 2–3 从 Flash 启动。短接 1–2 并保持 PB2 为低，复位进入系统存储器 |

U2 为 24LC256-I/SN，容量 256 Kbit，即 32 KiB。地址脚和 WP 接地，7 位地址为 `0x50`。PB6、PB7 与外接排针共用总线，接外设时需核对地址、上拉和总电容。请勿从调试口或排针反供电。J1.1 和 J3.1 均为逻辑轨，与 J5 的正端分开。

| 指标 | Run01 | Run02 |
|---|---:|---:|
| 板框，mm | 56.388 × 31.242 | 51.308 × 31.242 |
| 顶面 / 底面器件 | 66 / 0 | 47 / 16 |
| 28 个 GPIO 网络总线长，含分支 | 657.825 mm | 517.098 mm |
| GPIO 网络过孔，含分支 | 24 | 2 |
| 整板 LINE / 过孔 | 859 / 108 | 413 / 94 |
| 实填铜内全覆盖线 / 外凸圆头候选 | 30 / 6 | 0 / 0 |

在同一预排中心比较 12 种角度，从原来的 90° 顺、逆各转 45°，也试了绝对角度 60°、75°、105° 和 120° 等摆法。原脚序在 90° 下有 62 对直连线相交。仅换序即可降至 0 对，换序后转至 45° 为 1 对。此处只按焊盘间直线估计，未避障。综合 USB 入口、晶体区和两排出线，最终选 45°，U1 中心移至 (1245, 675) mil。见 [检查记录](check.json) 中的 `layout.orientation`。

实布后 28 条 GPIO 主线都没有换层。两处过孔留在 PB6、PB7 通往背面 EEPROM 的分支上。总线长减少 21.4%。NRST 单独统计，U1.7 至 J3.4 沿下方走 36.47 mm，保留这条较长路径以避开 LSE 下方的参考铜。

## 铺铜、过孔和回流

VBUS、PD_5V、SW 以铜区连接，三个网络的 LINE 数量均为 0。`3V3_HP` 留下 6 段共 10.412 mm 的取样支路，连接 L1.2 与 R13、C29。对照[逐网统计](Nets.csv)和[实填铜复查](Copper.json)可区分取样线、跨缝短线和完全被铜覆盖的重复线。上表两版均按各自保存的实填铜筛查，Run02 另以 Gerber 检查过孔。

整板 94 个过孔中，34 个接地，39 个并联在主功率铜区内，其中 VBUS 21 个、PD_5V 15 个、3V3_HP 3 个。其余 21 个分布在逻辑供电、信号及配置网络。Gerber 两面均查到过孔接铜。并联孔的分流和压降见[电源计算](Power.md)，两面接铜本身无法证明每个孔都必须保留。

### 从芯片引脚查到电容再查地

| 引脚 | 就近电容 | 供电导线 mm | 回地端点 | 沿铜估计 mm |
|---|---|---:|---|---:|
| U1.24 VDD | C1 100 nF | 0.846 | U1.23 | 2.702 |
| U1.36 VDD | C2 100 nF | 1.363 | U1.35 | 2.521 |
| U1.48 VDD | C3 100 nF | 1.275 | U1.47 | 2.468 |
| U1.9 VDDA | C5 10 nF | 1.866 | U1.8 | 1.892 |
| U1.1 VBAT | C7 100 nF | 2.384 | U1.47 | 4.174 |
| U1.22 VCAP1 | C12 4.7 µF | 1.769 | U1.23 | 2.976 |

C4 另提供 4.7 µF，VDDA 另有 C6 1 µF。VCAP1 独立接 C12。核对依据为 [STM32F411 数据手册](https://www.st.com/resource/en/datasheet/stm32f411ve.pdf) 和 [AN4488](https://www.st.com/resource/en/application_note/an4488-getting-started-with-stm32f4xxxx-mcu-hardware-development-stmicroelectronics.pdf)。

[引脚路径](PinPaths.json)统计导线长度。[地回路](GroundPaths.json)沿两层实填铜以 2.5 mil 网格搜索，跨层按 61 mil 估算，检查相邻格之间有无断缝。结果反映几何通路，未模拟高频电流分布。试排时发现部分去耦地脚虽离芯片近，铜却被信号线分割。补上跨缝短接后，三路 VDD、VDDA 的 C5 和 VCAP1 均能在顶层回地。调整 VBUS 边界并加地孔后，C22 到 U5.2 的估计地路径从试排时的 30.78 mm 降到 5.31 mm。

### USB-C 和时钟

- USB 2.0 FS 的 D+、D− 从接口先到 U4 保护器件。主线以 13 mil 线宽、6 mil 间距成对走，局部收至 9 mil。B6、B7 至 MCU 分别为 24.642080、24.642094 mm，均在顶层。A6、A7 经合流点到 MCU 为 28.661、29.060 mm，A6 经两个过孔，长度未含孔深。板厂叠层和实际差分阻抗待确认。
- Y1 为 8 MHz，C8、C9 各 10 pF。Y2 为 32.768 kHz，C10、C11 各 8 pF。按约 3 pF 杂散估计，两组负载分别约为 8、7 pF。按 [ST AN2867](https://www.st.com/resource/en/application_note/an2867-oscillator-design-guide-for-stm8afals-stm32-mcus-and-mpus-stmicroelectronics.pdf) 实测起振裕量与频差。
- B6、B7 到 U1 的两条 USB 主线和两组晶体的四条主线按线宽投到底层，六条均落在实填 GND 内。此项不涵盖 A6 的换层支路。

## 布线风格与候选路径

[整板角度记录](Style.json)以大于 2 mm 为长斜段。连续统计合并了同方向相连的直线，跨线宽变化也计入。原始 LINE 统计供定位到编辑器图元。

| 分类 | 原始长斜段数 / 最长 | 连续长斜段数 / 最长 | 非标准角度 |
|---|---:|---:|---:|
| 普通信号 | 5 / 3.125 mm | 5 / 3.125 mm，PB8 | 0 |
| USB、时钟和电源等受约束网络 | 10 / 6.199 mm | 9 / 7.492 mm，USB_DM | 0 |

PB8 与 PB7 并行出线后接 J2.7。其余四段为 NRST 绕开 J4、PB2_BOOT1 接 R4、SWDIO 避开 C2、PA2 对齐 J2.13。受约束网络中，D+、D− 保持成对进 MCU，晶体走线顺着旋转后的焊盘出线，CC2 和逻辑电源保留局部转接。

[绕行及过孔分析](RouteAudit.json)检查了 157 条支路，标记 18 条几何上更短的候选和 1 处无法唯一拆分的支路。部分候选会增加长斜段或穿过时钟回流区。过孔筛查将 89 个归为受保护网络，5 个为分支或未配对。未找到可直接成对移除的过孔，仍需结合回流、压降和装配复核。

## 保存回读与制造边界

- 嘉立创 EDA 专业版 4.1.128、ChatElectra 0.9.0。原 PCB 为 `f60f8d1526646751`，新 PCB 为 `84c64fd39fe8e8b8`，新原理图为 `5b2045c047f0160d`。在线保存、关闭、重开后核对几何一致。P1、P2 原理图 DRC 各 0 项，PCB 全部 8 组 DRC 共 0 项。按 59 页读完 58 个网络，飞线 0 条。
- [逐脚记录](Pins.csv)覆盖 274 个逻辑引脚和 278 个实物焊盘。U3 有 4 个引脚各对应两个焊盘。最大焊盘位置偏差 0.066 mil 以内，63 个贴装坐标的面别与旋转一致。[离线工程](L3-STM32F411-Run02.epro)由原生导出配对并按 Channel ID 对齐页序，已解包核对，未另建工程测试导入。
- [原始 Gerber](Gerber.zip)有 140 个镀孔，含 94 个过孔、4 个镀槽，另有 2 个非镀孔。连通图得到 58 个网络和 9 个无网焊盘，没有发现断路或短路。投板前还要核对 USB1 壳脚槽、U1 裸焊盘钢网分窗和双面贴装间隙。
- **原始导出仍有两项工艺问题。** D2 顶层丝印与阻焊开窗相交约 0.0288 mm²，R13 顶层锡膏开口越出阻焊开窗约 0.0630 mm²。[DFM 复核包](DFM-review.zip)仅含修订后的 GTO、GTP 两层，与原阻焊叠合复查后两项面积均为 0。修订未回写原生封装，该包不能单独投产。再次导出时须重新核对。

## 复查入口

[电源选型 Skill](../../../../.agents/skills/design-power-supply/SKILL.md) · [排针、旋转、双面与铜区规则](../../../../.agents/skills/pcb-routing-style/references/layout-decisions.md) · [引脚与回流复查](../../../../.agents/skills/pcb-routing-style/references/pin-paths.md) · [题面](../../Prompts.md#l3)

在仓库根目录运行 `python3 -m unittest discover -s tests -p 'test_l3_run02*.py' -v`。实填铜、Gerber 和回地复算需要 Shapely、gerbonara 和 SciPy。检查测试输出中的跳过项。
