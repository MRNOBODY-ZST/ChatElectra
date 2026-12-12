# L8-SATCOM-Ku-DIGITAL

QSPI 候选 + 维护口 + 看门狗 + SFP+

## HOLD

HOLD     /     No direct 3V3 connection to VR1902. Verify boot density, bank voltage, level translators, DDR, eMMC, POR, rail sequence and AMD ball file.

HOLD   /   Debug only. Confirm TX disable driver and safe boot straps, SFP power class, cage and inrush. Do not enable laser.

## 验收计划（未执行）

独占 VR1902 与球表来源，五组 DDR 可行性与拓扑。QSPI 和系统存储，复位看门狗及调试电平。Ku 16+16 并发吞吐，10GbE 管理链路。多电源时序与 Bank，实际 pinout 和 PDN 复核。

原理图外部边界与单引脚网络见 Open-nets.csv。未完成器件资料复核和独立保护验证前不得通电。