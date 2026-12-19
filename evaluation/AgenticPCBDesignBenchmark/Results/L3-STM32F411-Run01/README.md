# L3 · STM32F411CEU6 双层开发板 · Run01

**56.388 × 31.242 mm，66 个器件全部在顶面。** 嘉立创 EDA 专业版保存重开后，整板 60 个网络、0 条飞线、0 项 PCB DRC 违规。两页原理图 DRC 均为零。板框面积 1,761.67 mm²，USB-C 外壳伸出部分另计。

[配对工程](L3-STM32F411-Run01.epro) · [交互板图](Review.html) · [嘉立创画布](Preview.png) · [正面](Front.png) · [背面](Back.png) · [BOM](BOM.csv) · [完整回读](check.json)

![L3 正面，左侧为电源和 USB-C，右侧为 STM32 和时钟](Front.png)

在在线工程 `AgenticPCBDesignBenchmark` 中打开 **L3-STM32F411-Run01**。原题 `L3-STM32F411` 保持原样。下载本目录后，保留 `Review.html`、`Front.png`、`Back.png` 在同一目录，用浏览器打开 `Review.html`。点选功能组与引脚对可单独高亮一条支路，搜索位号或网名可查料号、引脚和整网走线。正反面底图依据 Gerber 绘制，颜色用于区分铜、阻焊与丝印。

## 从哪里接线

| 接口 | 连接与用途 |
|---|---|
| USB1 | USB-C 同时接 USB 2.0 FS 数据、逻辑电源和 PD 控制器。普通电脑口用于逻辑与通信。大功率输出需要明确支持 5 V / 5 A 的电源和带电子标记的 5 A 线缆。 |
| J5 | **大电流输出**。正面朝上、USB-C 在左时，上端 1 脚为 `3V3_HP`，下端 2 脚为 GND。 |
| J1、J2 | 两排 1×16，间距 2.54 mm，排距 27.94 mm。J1.1 的 `+3V3` 来自 U5 逻辑 LDO，和 J5 正极分开。PB6、PB7 与 32 KiB EEPROM U2 共用，PB2 兼作 BOOT1。 |
| J3 | 从方焊盘起依次为逻辑 3V3、SWDIO、SWCLK、NRST、GND。调试器用 3V3 作目标电压参考。 |
| J4、SW1 | J4 中脚为 BOOT0。跨接 2–3 拉低，从主 Flash 启动。跨接 1–2 拉高，保持 PB2 为低后按 RESET 进入系统存储器。 |
| D1 | 显示逻辑 3V3 供电状态。判断 PD 合同和 J5 是否供电要另测。 |

![从背面正读排针、SWD、BOOT0 和功率输出标注](Back.png)

## 四处关键布局

### STM32 去耦

[查看 MCU 局部](MCU.png) · [按焊盘复算支路](PinPaths.json)

U1 旋转 90°，让 USB 引脚朝左，HSE、LSE 朝右。三个 VDD 分别配一颗 100 nF，电源焊盘朝向芯片，地焊盘朝外。下表按保存后的顶层导线中心线计长，均未换层。电容地端至地孔按显式走线统计。

| U1 引脚 | 电容 | 供电支路 | 地端至地孔 |
|---|---|---:|---:|
| 24 · VDD | C1 · 100 nF | 1.325 mm | 0.774 mm |
| 36 · VDD | C2 · 100 nF | 1.363 mm | 0.831 mm |
| 48 · VDD | C3 · 100 nF | 1.381 mm | 1.207 mm |
| 9 · VDDA | C5 · 10 nF | 1.866 mm | 0.762 mm |
| 1 · VBAT | C7 · 100 nF | 1.348 mm | 0.824 mm |
| 22 · VCAP1 | C12 · 4.7 µF | 1.439 mm | 1.332 mm |

C4 为 4.7 µF 公共储能，C6 为 VDDA 的 1 µF 旁路。VCAP1 使用独立的 C12。选值依据 [STM32F411 数据手册](https://www.st.com/resource/en/datasheet/stm32f411ve.pdf) 和 [AN4488](https://www.st.com/resource/en/application_note/an4488-getting-started-with-stm32f4xxxx-mcu-hardware-development-stmicroelectronics.pdf)。投板前按直流偏压和温度复核 MLCC 的有效容值。

三路 VDD 的对应地孔在底层地铜内连通。C4、C7、C12、C14、C17、C18 的地孔直线投影遇到避让区，已把两面铺铜、过孔和同网导线一起复查。C12 至 U1.23 有约 3.56 mm 的顶层地路。U2 的 VSS 在 SOIC 对角，C14 至 U2.4 的地路估算为 17.75 mm，首板可在此处复测电源扰动。地路长度采用 3 mil 网格估算，不能换算为实际回流电感。

### 两组晶振

| 晶振 | 输入线 / 输出线 | 负载电容 | 标称负载 |
|---|---|---|---|
| [Y1 · 8 MHz](https://mm.digikey.com/Volume0/opasdata/d220001/medias/docus/8882/NX3225GD-Datasheet.pdf) | 4.963 / 5.830 mm | C8、C9 各 10 pF | 8 pF |
| [Y2 · 32.768 kHz](https://item.szlcsc.com/267710.html) | 6.019 / 4.185 mm | C10、C11 各 8 pF | 7 pF |

四条线均在顶层，零过孔。按 6 mil 线宽投到底层，沿途均有实填地铜。两组电容分别串联等效 5 pF 和 4 pF，各按约 3 pF 杂散电容估算。首板按 [AN2867](https://www.st.com/resource/en/application_note/an2867-oscillator-design-guide-for-stm8afals-stm32-mcus-and-mpus-stmicroelectronics.pdf) 检查冷启动、频偏和振荡裕量。

### USB-C 正反插

[查看接口局部](USB.png) · [STM32 USB 设计指南](https://www.st.com/resource/en/application_note/an4879-introduction-to-usb-hardware-and-pcb-guidelines-using-stm32-mcus-stmicroelectronics.pdf)

D+ 接 PA12，D− 接 PA11。两线穿过 [U4 的 ESD 焊盘](https://www.ti.com/lit/ds/symlink/tpd2e2u06-q1.pdf) 后并行进入 MCU。U4 地脚与最近地孔中心距 0.798 mm。主段线宽 13 mil、边距 6 mil，焊盘附近收窄。

| 起点至 U1 | D+ | D− | 换层次数 D+ / D− |
|---|---:|---:|---:|
| U4.1、U4.2 | 26.435 mm | 26.435 mm | 0 / 0 |
| USB1.B6、B7 | 31.150 mm | 31.150 mm | 0 / 0 |
| USB1.A6、A7 | 35.169 mm | 35.568 mm | 2 / 0 |

B 侧两线按 13 mil 宽度投影，完整落在底层 GND 实填铜上。A6 从插座下方换层与 B6 合流。A 侧平面长度差约 0.399 mm，另有两段孔长。CC1、CC2 分别为 15.42 和 8.23 mm，CC1 在插座下换层。

按工程 FR-4 介质厚 59.449 mil、介电常数 4.5 及阻焊参数做二维奇模估算，主段侧铜间距从 10 到 180 mil 时约为 89.6–97.2 Ω。该估算未包含座子、保护器件和换层。投板前用板厂实际叠层复核 90 Ω 差分目标，首板正反插分别检查枚举和传输。PA9 已引到 J1，未接 VBUS 检测，固件按总线供电的 USB 设备配置。

### Buck 的输入、开关和反馈回路

[查看 Buck 局部](Buck.png) · [TPS566231 数据手册 §7.4](https://www.ti.com/lit/ds/symlink/tps566231.pdf) · [L1 规格](https://www.coilcraft.com/en-us/products/power/shielded-inductors/molded-inductor/xal/xal7030/xal7030-222/)

- C25 的 100 nF 旁路紧贴 U6。到 5、6 脚 VIN 分别为 1.192 和 1.401 mm，地端经顶层回 PGND。C23、C24 各 47 µF，接在加宽后的 VIN 铜区。
- U6.8 到 L1.1 的焊盘边距为 2.009 mm。SW 从芯片脚引出后迅速加宽，在电感脚下结束。C26 同层紧靠 BST 和 SW，BST 线宽 15 mil，长度 1.107 mm。
- FB 从 U6 左侧接入 R13、R14，与 SW 分开。按 0.6 V 基准和 90 kΩ / 20 kΩ 分压，设定值为 3.3 V。L1 输出端、C30–C32 和 J5 依次相邻。输出主干宽 60–80 mil，另有同网铺铜。底层的 6 mil `PD_5V` 是 U3.11 检测支路，负载电流从顶层 Q2 进入 U6。

## 15 W 怎样验收

[USB1](https://jlcpcb.com/partdetail/TYPE-C-31-M-12/C165948) 的目录额定电流为 5 A，[J5](https://www.lcsc.com/product-detail/Screw-Terminal-Blocks_DEGSON-DG301-5-0-02P-12-00A-H_C5371917.html) 为 17.5 A。U3 的 VBUS_MIN、VBUS_MAX 接地，ISNK_COARSE 接 VDDD、ISNK_FINE 接地，目标合同为 5 V / 5 A。按 [CYPD3177 表 2–4 及注 2](https://www.infineon.cn/assets/row/public/documents/30/49/infineon-cypd3177-24lqxq-datasheet-en.pdf)，电流配置用于请求合同，系统还要控制实际取电量。选电源时查 [5 V / 5 A 固定 PDO](https://pip-assets.raspberrypi.com/categories/685-app-notes-guides-whitepapers/documents/RP-009856-WP-1-USB%20Power%20delivery%20on%20Raspberry%20Pi%205.pdf#page=8)。

| 输入状态 | 检查及放行条件 |
|---|---|
| 未协商或普通 USB 供电 | U5 直接从 VBUS 给逻辑供电。J5 先空载，检查启动电流、USB 枚举和 Q1/Q2 状态。 |
| 5 V 合同低于 5 A | 检查 U3.3、两颗 [P 沟道 MOSFET](https://www.vishay.com/docs/62860/si7157dp.pdf) 的栅源电压和 `PD_5V`。应切断大功率路径。SAFE_PWR_EN 未接，U6 的 EN 内部上拉。若低功率合同仍能接通 J5，先加联锁或限流，再接负载。5 V / 3 A 的输入功率不足以覆盖 15 W 输出和转换损耗。 |
| 已确认 5 V / 5 A | 在 USB1 和 J5 焊盘分别测压，逐步加载，测整板输入电流。达到热稳态后，要求 **J5 实测电压 × 实测电流 ≥ 15 W**，输入不超合同。复查线损、连接器、Q1/Q2、U6 和 L1 温升，并测试断开与重新协商。 |

3.3 V 输出 15 W 约需 4.55 A。若 Buck 输入为 5.0 V、效率 90%，功率支路约需 3.33 A。若输入降至 4.5 V、效率 85%，约需 3.92 A。两者都要另加逻辑负载和控制器自耗。

按导出的上下铜层及钻孔，取 20 °C、35 µm 铜厚、假设孔铜 20 µm 做直流网格估算。4.55 A 时，L1.2 到 J5.1 约降 8.6 mV。单独注入相同输出电流，J5.2 到 U6.4 的地路约降 8.2 mV。加入 3.33 A 输入回流、两组 USB 地脚均分时，两点地电位差约 3.0 mV。两个地路数值对应不同工况。估算不含焊点、电感、连接器、线缆和温升。TI 的散热示例采用四层板，本版为双层 1 oz，持续输出功率和温升待样板验证。

## 全板回读

| 分类 | 导线段 | 水平 / 垂直 / 45° | 最长斜段 | 超过 2 mm | 非标准角度 |
|---|---:|---:|---:|---:|---:|
| 普通网 | 797 | 232 / 278 / 287 | 3.412 mm | 12 | 0 |
| USB 数据、晶振、SW、BST、FB | 62 | 32 / 10 / 20 | 9.218 mm | 2 | 0 |

- 普通网最长为顶层 SWDIO，坐标从 (1225, 482) 到 (1130, 387) mil。在 USB 和 EEPROM 旁路之间直达 J3，省去换层。底层 PB12–PB15、PC13、NRST 和 `+3V3` 七段在 U1 下并排穿出。PB2_BOOT1 两段绕开扇出孔，PA4、PA8 各一段对准排针。
- 顶层 USB_DP 从 (1011.935, 324.5) 到 (1268.565, 581.13) mil，USB_DM 从 (1004.065, 343.5) 到 (1260.695, 600.13) mil。保留两段平行等长斜线，使差分对连续转向 U1。合并同向共线段后，长斜段数量不变。
- 全板 859 段导线、108 个过孔，其中 59 个地孔。PA2、PA3、PA7、PB4、PB10 的同层候选各可省 0.60–1.90 mm，同时会引入 3.38–6.65 mm 斜穿，保留现有平行走线。详细坐标见 [Style.json](Style.json)。

## 工程与装配复核

- 30 个小信号阻容从 0603 调整到 0402，配对原理图和 PCB 同步换型。[BOM](BOM.csv) 的 `SourceMPN` 列记录原料号。66 个器件的位号、唯一标识、标称值和引脚网络均保留。全板 277 个逻辑引脚对应 [279 块物理焊盘](Pins.csv)，Q1、Q2 的 8 脚各有两块铜。板面保留功能标注，位号见交互板图。
- 在线重开后，分 65 页核对 [60 个网络](Nets.csv)。Gerber 铜层和钻带独立重建出 60 个网络与 12 个独立未接焊盘，未发现分裂网或短接。主镀孔钻带 154 孔，已含 108 个过孔及 4 个槽孔，另有 2 个定位孔。飞针文件中的通孔重复记录按坐标与脚号去重。
- 双面丝印与阻焊开窗重叠面积均为零。USB1 外形线有一部分越过板框，2 脚旁丝印离开窗约 0.034 mm，生产时需核对裁切和对位。USB1 四个外壳槽孔带锡膏开口，按通孔回流或手焊工艺确认是否保留。U1.49 当前为 5.5 × 5.5 mm 整块锡膏开口，钢网制作前确认分窗和覆盖率。USB1 与 U5 之间的估算包络间隙约 0.23 mm，需核对实物公差和插拔空间。
- 在线板 PCB UUID 为 `f60f8d1526646751`，配对原理图为 `3750139d694d71dc`。归档将两页原理图和原生 PCB 合入一个 `.epro`，PCB 文档内容与单独导出一致。已核对页面、器件标识、封装和通道映射。当前在线客户端无法调用离线导入接口，合包未在离线客户端重开。DRC 和飞线结论来自在线保存后重开的副本。
