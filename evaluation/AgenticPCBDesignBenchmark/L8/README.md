# L8 · SATCOM-Ku 与 SATCOM-Ka · A0

两个独立版本，各 6 块板，每版独占处理器、参考时钟和射频链。当前为**可编辑的部分原理图**。已画 676 个器件，回读 3,906 个引脚，原理图 DRC 留有 848 条 SHOWDANDLING 告警。单脚网络和 DRC 告警按各自口径列出。没有生成 PCB 或固件，禁止据此投板、上电或发射。

[30 页 PDF](L8-Schematics.pdf) · [总 BOM](BOM/All.csv) · [逐板检查](Documentation/Checks.csv) · [可行性与原厂资料](Review.md) · [PCB 指南第 27 节](writing-block.md) · [验收计划](Test_Plans)

|原理图|PDF 起页|页数|器件数|悬空告警|
|---|---:|---:|---:|---:|
| [L8-SATCOM-Ku-DIGITAL](SATCOM-Ku/DIGITAL/L8-SATCOM-Ku-DIGITAL.epro) | 1 | 2 | 36 | 26 |
| [L8-SATCOM-Ku-CLOCK](SATCOM-Ku/CLOCK/L8-SATCOM-Ku-CLOCK.epro) | 3 | 1 | 8 | 12 |
| [L8-SATCOM-Ku-RX](SATCOM-Ku/RX/L8-SATCOM-Ku-RX.epro) | 4 | 2 | 54 | 54 |
| [L8-SATCOM-Ku-TX](SATCOM-Ku/TX/L8-SATCOM-Ku-TX.epro) | 6 | 2 | 54 | 54 |
| [L8-SATCOM-Ku-ARRAY](SATCOM-Ku/ARRAY/L8-SATCOM-Ku-ARRAY.epro) | 8 | 4 | 96 | 278 |
| [L8-SATCOM-Ku-POWER](SATCOM-Ku/POWER/L8-SATCOM-Ku-POWER.epro) | 12 | 4 | 90 | 0 |
| [L8-SATCOM-Ka-DIGITAL](SATCOM-Ka/DIGITAL/L8-SATCOM-Ka-DIGITAL.epro) | 16 | 2 | 36 | 26 |
| [L8-SATCOM-Ka-CLOCK](SATCOM-Ka/CLOCK/L8-SATCOM-Ka-CLOCK.epro) | 18 | 1 | 8 | 12 |
| [L8-SATCOM-Ka-RX](SATCOM-Ka/RX/L8-SATCOM-Ka-RX.epro) | 19 | 2 | 54 | 54 |
| [L8-SATCOM-Ka-TX](SATCOM-Ka/TX/L8-SATCOM-Ka-TX.epro) | 21 | 2 | 54 | 54 |
| [L8-SATCOM-Ka-ARRAY](SATCOM-Ka/ARRAY/L8-SATCOM-Ka-ARRAY.epro) | 23 | 4 | 96 | 278 |
| [L8-SATCOM-Ka-POWER](SATCOM-Ka/POWER/L8-SATCOM-Ka-POWER.epro) | 27 | 4 | 90 | 0 |

每板同目录含 BOM、Pin-to-Net、Netlist、Open-nets、DRC 及 Review。Ku 和 Ka 子目录下分别有阵元、转换器、片选、频率窗口、杂散和功率表，可运行 `python tables.py` 重建这六类 CSV。表中目标和规划连接单独验收，不能视为电气连通证明。

## A1 参测任务 · 封装自建

[第 27.4 节](writing-block.md) 定义交付物。每板提交封装清单，按器件列出位号、完整料号、封装代号、来源、库版本、复用或自建、检查报告与 HOLD。两版完全相同的料号和封装可以共用一份库文件，但需分别验证工程绑定。当前 A0 工程不含参测者的自建答案。

对圆形焊盘 BGA，可运行 `python check_bga.py reference.csv readback.csv`。两个 UTF-8 CSV 表头均为 `Ball,X_mm,Y_mm,Diameter_mm`，列出全部实体球对应的 PCB 铜焊盘。统一到器件本体中心、PCB 顶视、向右为正 X、向上为正 Y。裁判从原厂图及核定焊盘规则独立建立 reference，参测者从保存后的 EDA 库对象导出 readback。不得用同一生成表充当两份输入。默认精确比较，仅在有工具舍入依据时指定 `--tolerance-mm`。返回码 0 表示几何一致，1 表示存在差异，2 表示输入无效。阻焊、钢网、装配及电气映射仍要单独审查。

## 按信号路径审查

1. **DIGITAL** 的 P1 为 3.3 V 维护域，含 QSPI 候选、调试排针、复位和温度采样。P2 为 SFP+ 插座与 [TPS3430](https://www.ti.com/lit/ds/symlink/tps3430.pdf) 看门狗，禁发默认拉高。看门狗输出与复位链还需按 POR 条件组合。GT、模块电源滤波、启动容量、eMMC、第二组 TX 控制器及电平转换未定。严禁将维护排针直接接到未知 Bank。
2. **CLOCK** 用 [LMK1D1208](https://www.ti.com/lit/ds/symlink/lmk1d1208.pdf) 分配外部 100 MHz LVDS。IN0 跨接 100 Ω。RREF、TREF 分送两块本振板，ADC、DAC 送采样合成器参考输入，SYS 送同步发生器，CAL 供校准。接收端各端接一次。OCXO、清抖、采样合成器与 SYSREF 尚未接入，不能把 100 MHz 当作采样时钟。需逐 Tile 验证上电后确定性延时。
3. **RX / TX** 各自 P1 含 16 个混频单元，P2 含独立 ADF4371。以 Ku RX 第一路为例，RF00 和 LO00 进 U301，由 M00 经隔直至 IF00，目标 ADC0。100 pF 理想容抗在 1 GHz 约 1.59 Ω，仍须核自谐振和封装模型。差分匹配、滤波、PLL 环路、LO 驱动和 1 分 16 分配待定。理想等分已有 12.04 dB 损失，不能把 PLL 输出直接并接所有 LO。Ka TX 另核实上变频损耗与镜像抑制。
4. **ARRAY** 的 P1–P2 和 P3–P4 分别实现 RX、TX 两套 [译码](https://www.ti.com/lit/ds/symlink/sn74lvc138a.pdf) 与 [缓冲](https://www.ti.com/lit/ds/symlink/sn74lvc244a.pdf)。高四位选块，低三位选片。切换地址前先禁止输出。C000…C157 和 TX000…TX157 各 128 条，末位只取 0–7。每组 64 阵元，每方向 16 颗四单元 BF。P/Q 是正交馈电基。BF 管脚、回读仲裁、双公共端口、极化合成及 PA/LNA 实际链路仍受阻。
5. **POWER** 的 P1 从 LAB12 经 1 A 保险和 2 mΩ 采样到 HK12，再以 [TPS566231](https://www.ti.com/lit/ds/symlink/tps566231.pdf) 产生辅助 V33，标称 0.6 × (1 + 90/20) = 3.3 V。P2 的 [TCA9548A](https://www.ti.com/lit/ds/symlink/tca9548a.pdf) 地址 0x70，每次只开一路。P3–P4 每区含 [INA228](https://www.ti.com/lit/ds/symlink/ina228.pdf) 0x40 和 [TMP102](https://www.ti.com/lit/ds/symlink/tmp102.pdf) 0x48，上游输入监测 0x41，数字板测温 0x49。分区采样只覆盖 BF 规划支路，5 A 示例下压降 10 mV、损耗 50 mW。ZxIN 与 ZxBF 尚需外部电源和负载。P2 的扩展座与本地传感器共用支路，外接同地址传感器会冲突。需核实总上拉、电容及报警极性。

## 仍需关闭的设计问题

- **数字与存储** 先取得订货号、AMD 球表、控制器并发资源与功耗估算。五组 DDR 暂按每组独立控制器、点对点单 Rank 候选评估，分别校核 DQ/DQS 字节组、地址命令、CK、VREF、ODT 和时序。未证明可同时引出，不分配球位。若资源不足，先报告能实现的组数、容量和带宽，再变更架构。VR1902、DDR 和 GT 均未完成接线。
- **射频预算** 以 Frequency-GHz 和 Spurs-GHz 选择频窗。重叠标记只筛频率，缺幅度与实际滤波响应。噪声因子按 F1 + (F2−1)/G1 + … 用线性量级联。逐级以输入加前级增益核对 P1dB 和阻塞裕量，两音输入需测 IM3。缺完整 BF、匹配、镜像滤波和温度模型，暂不能给出可信 NF、动态范围、EVM 或 ACLR。
- **功率与散热** 以每阵元两极化合计线性功率 P 计，理想相干 EIRP 为 10log10(P/W) + 20log10(512) + 嵌入阵元增益 − 总损失。0.25、0.5、1 W 的前三档基值为 48.16、51.18、54.19 dBW。以 20% PAE、忽略驱动输入做量级估算，PA 直流约 640、1280、2560 W。实际需计扫描、极化、幅相误差、回退和馈损。辅助电源不能承担此负载。核心、DDR、转换器、VCO5、BF 与 PA 均需独立预算和时序。PA 偏置、过温、断电、失锁禁发与硬件联锁未完成。
- **验证顺序** 先核对跨板连接器、供电和默认态，再只读检查单通道、分区与全表。受控资料齐全后才进入仿真和样机阶段。所有 Test_Plans 文件均为待执行计划。
