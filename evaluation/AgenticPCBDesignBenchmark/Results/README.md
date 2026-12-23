# L0 至 L3 的 PCB 实跑结果

这里收录 5 块板的 17 版 PCB。点击版本查看嘉立创 EDA 专业版工程、设计说明和检查记录。

## L3 双层 STM32F411 开发板

[Run05 双层无盘中孔](L3-STM32F411-Run05/README.md) · [配对工程](L3-STM32F411-Run05/L3-STM32F411-Run05.epro) · [交互板图](L3-STM32F411-Run05/Review.html) · [孔位对照](L3-STM32F411-Run05/U3.png) · [手焊和钢网](L3-STM32F411-Run05/Assembly.md)

保持 Run04 的 43 个接口针位，移除 8 个盘中孔，新增 4 个盘外地孔。普通线宽和线距下限 4 mil，12 处铺铜直连。重开后 DRC、飞线和 Gerber 连通性异常均为零。常规 OSP 裸板打样需核文件及券资格。U3 裸盘仍需焊接，15 W 条件和温升待验证。

[Run04 从 GPIO 排针取电](L3-STM32F411-Run04/README.md) · [配对工程](L3-STM32F411-Run04/L3-STM32F411-Run04.epro) · [交互板图](L3-STM32F411-Run04/Review.html) · [针位变化](L3-STM32F411-Run04/Pinout.csv) · [电流分配与上电验证](L3-STM32F411-Run04/Power.md)

取消 J5。J2 前四针依次为 GND、GND、3V3、3V3，原有 15 路信号移到第 5–19 针。28 路 GPIO 主路径合计缩短 15.92 mm，重开后 DRC 和飞线均为零。15 W 为两根 3V3 合计的最大供电目标，分流、温升和 PD 合同仍需实测。Run01–03 对应旧版题面。

[Run03 板边调试接口与晶振换型](L3-STM32F411-Run03/README.md) · [配对工程](L3-STM32F411-Run03/L3-STM32F411-Run03.epro) · [交互板图](L3-STM32F411-Run03/Review.html) · [TI 示例逐图核对](L3-STM32F411-Run03/Power.md)

49.530 × 31.242 mm，顶面 51 件、底面 18 件。U3 回到顶面，SWD 与 BOOT 在右板边。四条晶体主路径合计缩短 10.6%，调试线变长。沿用 Run02 的 42 个连接器针位网络。重开后 DRC 和飞线均为零，盘中孔、丝印、钢网及持续输出仍需复核。

[Run02 双面布局与验收](L3-STM32F411-Run02/README.md) · [两页原理图与 PCB](L3-STM32F411-Run02/L3-STM32F411-Run02.epro) · [双面交互板图](L3-STM32F411-Run02/Review.html) · [TI 电源设计](L3-STM32F411-Run02/Power.md) · [新旧排针映射](L3-STM32F411-Run02/Pinout.csv)

51.308 × 31.242 mm，顶面 47 件、底面 16 件。TPS25730AD 集成 PD 受电与输入开关。主控转至 45° 并调整排针脚序，GPIO 总线长减少 21.4%，只在两条 EEPROM 分支上保留换层孔。保存重开后整板 DRC 和飞线均为零。旧底板需重新核对脚序。D2 丝印和 R13 钢网有待确认，J5 持续 15 W 待实测。

[Run01 布局与验收](L3-STM32F411-Run01/README.md) · [两页原理图与 PCB](L3-STM32F411-Run01/L3-STM32F411-Run01.epro) · [正面](L3-STM32F411-Run01/Front.png) · [背面](L3-STM32F411-Run01/Back.png)

56.388 × 31.242 mm，器件全在顶面。三路 VDD 旁路均短于 1.4 mm，USB 保护器件至 MCU 两线等长。保存重开后整板 DRC 和飞线均为零。下载结果目录后打开 `Review.html`，可逐条查看去耦、时钟、USB 和 Buck 的走线。J5 持续输出 15 W 需样板验证。

## L0 和 L1

|版本|主要变化|PCB|原理图|预览|
|---|---|---|---|---|
|[L0 Run01](L0-RGB-Run01/README.md)|三键混色，顶层完成布线，零过孔|[PCB](L0-RGB-Run01/L0-RGB-Run01-PCB.epro)|[原题](../L0/L0.epro)|[整板](L0-RGB-Run01/L0.png)|
|[L1 Run01](L1-Heart-Run01/README.md)|30 颗灯沿心形排列，补齐 ATtiny85 控制电路|[PCB](L1-Heart-Run01/L1-Heart-Run01-PCB.epro)|[SCH](L1-Heart-Run01/L1-Heart-Run01-SCH.epro)|[整板](L1-Heart-Run01/PCB.png)|
|[L1 Run02](L1-Heart-Run02/README.md)|调整去耦方向，按键与上拉电阻的信号焊盘中心距从 35.04 mm 缩到 2.40 mm|[PCB](L1-Heart-Run02/L1-Heart-Run02-PCB.epro)|[SCH](L1-Heart-Run02/L1-Heart-Run02-SCH.epro)|[控制区](L1-Heart-Run02/Control.png)|
|[L1 Run03](L1-Heart-Run03/README.md)|保持第二版布局，最长斜段从 12.75 mm 缩到 1.98 mm|[PCB](L1-Heart-Run03/L1-Heart-Run03-PCB.epro)|[SCH](L1-Heart-Run03/L1-Heart-Run03-SCH.epro)|[控制区](L1-Heart-Run03/Control.png)|

L0、L1 四版保存时均为 0 条飞线、0 项 PCB DRC 违规。每版目录中的 `check.json` 记录焊盘、网络和检查结果。L1 的后两版包含人工评审反馈。各版均未做实物测试。


## L2 双方案

[Run04 紧凑布局、去耦与回流](L2-Run04.md) · [CP2102 整板](L2A-CP2102-Run04/Preview.png) · [CH340N 整板](L2B-CH340N-Run04/Preview.png)。两层、单面贴装，板框面积较 Run03 分别缩小 41.1% 和 35.7%。九组供电支路及四条 USB 主线均已复查，保存重开后飞线与 DRC 均为零。

[Run01 实机检查、板文件和原理图](L2-Run01.md) · [四页审查稿](L2-Run01.pdf)

CP2102 和 CH340N 两版均已在在线副本中完成布局布线，保存重开后全板 DRC 通过、飞线为零。未做实物验证。

[Run02 Type-C 修订与正反插路径](L2-Run02.md) 保留 Run01 的器件摆放，调整 ESD 附近的差分走线并加宽 CC1、CC2。两版保存重开后均为 0 条飞线、0 项 PCB DRC 违规。

[Run03 全板走线修订与几何统计](L2-Run03.md) · [四页审查稿](L2-Run03.pdf)。两版普通走线均无超过 2 mm 的斜段，保存重开后飞线和 DRC 违规均为零。

**Run03 绕行与过孔复核**　[L2A 整板](../../../docs/evidence/route-audit/L2A.md) · [L2B 整板](../../../docs/evidence/route-audit/L2B.md) · [RXD 和 RX_L 方案对照](../../../docs/evidence/route-audit/L2A-options.md) · [复算命令](../../../docs/Agent_Handoff_2026-12-19.md#复算)。这些离线候选未写入原板，也未继承原板的 DRC 结论。
