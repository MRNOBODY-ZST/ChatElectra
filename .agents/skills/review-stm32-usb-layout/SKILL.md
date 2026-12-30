---
name: review-stm32-usb-layout
description: 按 AN4879 只读核 STM32 USB FS、内置 HS 或 ULPI 外接 PHY 的时钟、VBUS 检测、供电、上拉和 PCB 保护。
---

# 审查 STM32 的 USB 硬件设计

先用 [AN4879 Rev 13](references/an4879.md) 表 1、3–6 确认型号、封装和 PHY 能力。表格与器件手册冲突时列出冲突并按手册判断。用引脚和端点确认 device、host 或 OTG，区分总线供电、自供电和电压范围。

查实际差分线时，按[逐段路径与参考](../review-highspeed-layout/references/signal-paths.md)复核离对、换层和邻网。

## 先查可能损坏器件的状态

- 自供电需检测 VBUS，总线供电按适用条件核查。VDD=0 且 VBUS=5 V 时，PA9 要低于 4 V。此工况下直连不合格。
- 核分压电阻上下臂、容差、供电范围及 GPIO 额定。推荐电阻组合要求 GPIO 最大工作条件 ≥ VDD + 3.6 V。另按 FAQ 验断电限压、上电高电平 > 0.7 × VDD 及典型 200 μA 的适用性。低耐压脚查 MOSFET 方案，VBUS 在位为低电平。

## 按型号与速度分支

- 只对表 3 指定型号要求 D+ 外加 1.5 kΩ，内置上拉重复外接要指出。按封装核 VDDUSB 及电源时序。F7x3 内置 HS PHY 的 2.2 µF 和 3 kΩ 不外推。内置匹配无需串阻，有串阻时列阻值与位置。
- 分清 HSI 与内部 48 MHz 加 SOF 同步，免晶体仅适用支持的 device 模式。host 另核时钟精度。ULPI 核 12 根信号、外接 PHY 的晶体、ESD 和 VBUS 电容。PHY 自身布局另查对应手册。
- 量 ESD 到插座距离、VBUS 与 DP/DM 的间距。原文没有走线阻抗、长度、等长和间距阈值。45 Ω ±10% 是驱动器输出阻抗。控阻抗核 USB-IF、叠层及场求解。[Type-C](../review-highspeed-layout/references/usb-type-c.md) 和 CC、PD 另审，ESP32-S3 查[原生 USB](../review-esp32s3-layout/SKILL.md)。

绑定 session、PCB UUID 和版本，按[取证表](references/evidence.md)逐项报网络、位号、实测、页码和满足／不满足／证据不足／不适用，区分建议和要求。不据此签核合规性，不把差分对或 ULPI 交给[普通双焊盘找路](../route-selected-nets/SKILL.md)。
