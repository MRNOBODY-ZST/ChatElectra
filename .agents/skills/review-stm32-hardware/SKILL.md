---
name: review-stm32-hardware
description: 按 ST AN5373 审 STM32U5 供电、启动与调试，查 STM32F411 的 I²C 时钟、引脚复用与 ROM 下载，按 AN2867、AN1709 复核适用的 STM32 时钟和 EMC。只读。
---

# 审查 STM32 单片机的硬件设计

用完整料号、封装手册和原理图确定引脚、选项位和电源状态。先按问题选检查表。USB 另查 [AN4879](../review-stm32-usb-layout/SKILL.md)。

## 供电、启动与调试

[AN5373 Rev 7](references/an5373.md) **限表列 STM32U5**。其他系列查各自硬件指南。F411 的总线速率、引脚复用和下载异常另查 [I²C 时钟与 ROM 入口](references/f411-clock-boot.md)。区分带 SMPS 的 VDD11 与其他封装的 VCAP，核实实际使用 SMPS 还是 LDO，逐轨检查 VDDA、VDDUSB、VDDIO2、VBAT、VREF+ 和上电顺序。明确 BOOT0 的来源、TrustZone、SWD/JTAG 和复位配置。

按物理 VDD 逐脚查 100 nF 和对应 VSS，多个脚共用地也逐支路查。整包 10 µF 为典型值，下限 4.7 µF。VDD11 电容的地端要追到 VSSSMPS。

## 时钟和 EMC

- [AN2867 Rev 25](references/an2867.md) 按 HSE、LSE 区分晶体、外部时钟和未用状态。WB、WB0、WBA、WL 的 HSE 查 AN5042。晶体选型用最大 ESR、CL、C0、频率、额定驱动功率和该 SKU 的 gm 或 Gm_crit_max，LSE 还核软件驱动档。[计算与反例](references/evidence.md)含负载电容、跨导和串阻重算。频率微调、起振安全系数和驱动功率需实测。出线受阻时参照[时钟与调试区](../place-interface-group/references/clock-debug.md)复核。
- [AN1709 Rev 5](references/an1709.md) 审 EMC，不作整机认证。分别核模块回流、整板地连续性和振荡器局部屏蔽，勿把局部示例外推到整板分地。未用 I/O 对照 AN5373 §7.6 和 AN1709 §5.1.4 标出差异。

在线只读绑定 session 和 PCB UUID，按[取证表](references/evidence.md)核 BOM、铜层和实测。逐项给适用条件、位号或引脚、测量值、页码及满足／不满足／证据不足／不适用。建议偏差另列。阻抗须有叠层和场求解依据。
