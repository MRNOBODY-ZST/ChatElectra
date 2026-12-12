# L7-TB4-MAIN

TB4 受控区 → USB7206 → 双 Hub、USB-C、USB 网卡

## HOLD

HOLD     /     JHL8440 pin map, PD controller, NVM, retiming, native USB availability and external PCIe bridge need platform approval.

HOLD     /     A/B to separate USB5744 ports, C to HD3SS3220, N to NIC. X and port 6 unused. Verify strap timing and unused PF pins.

HOLD     /     VCORE first or concurrent. Verify delayed release, XI amplitude, boot configuration, ramp, UVLO and power fail behavior.

HOLD     /     Validate total AC capacitance and channel loss with selected blind-mate interconnect. P1 to P6 control wiring under review.

## 验收计划（未执行）

核平台下行资源，再验证枚举树、两路独立 DP、PCIe 拓扑、主机授权及 USB 降级行为。

原理图外部边界与单引脚网络见 Open-nets.csv。未完成器件资料复核和独立保护验证前不得通电。