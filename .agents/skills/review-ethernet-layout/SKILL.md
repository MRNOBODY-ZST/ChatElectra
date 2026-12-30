---
name: review-ethernet-layout
description: 按 TI SNLA387 和 Microchip LAN969x 指南只读核 PHY、以太网交换芯片、MDI、RGMII、磁性器件及相关供电。
---

# 审查以太网 PHY 与交换芯片的硬件设计

按每个芯片及端口匹配检查表。两类器件并存时分开审，同名接口也不要混用限值。料号手册优先，标出冲突。在线核 session、PCB UUID 和版本，用[取证表](references/evidence.md)逐网读完分段、层、过孔与实铜。结合原理图、BOM、时钟和内部延时配置判断。

查实际差分线时，按[逐段路径与参考](../review-highspeed-layout/references/signal-paths.md)复核离对、换层和邻网。

## TI PHY

[SNLA387](references/snla387.md) 的 MDI 对内差按 1G 的 20 mil、10/100M 的 50 mil 分档，注明比较对象。MII 分 RX、TX 组。RGMII 时钟和 SGMII 的专用约束查 PHY 手册。3w、5w 指同层地铜到走线，差分对之间另核 30 mil，注明量测基准。

区分汽车应用的挖空下限两层、全层建议与标准应用的两层建议。独立变压器下方各层无金属另核，集成变压器 RJ45 有例外。

## Microchip LAN969x

[DS00005358A](references/lan969x.md) 的差分对间距下限 3W，5W、10W 为建议，3 mm、20 ps 是示例。RGMII 组内比 7 mm，只有收发两端均未启用内部延时时才需走线提供 2.0 ns。

不用 PCIe 仍供 VDDHS_PCIE、VDDHV_PCIE。不用 DDR 仍接 VDDPLLDDR 至 1.8 V、DDR_RZQ 经电阻接 VSS。VSSPLL 不接系统地，未用 SerDes 悬空。§14–15 相关条目限 VSC、LAN88xx 外接 PHY。DDR 阻抗、字节通道及 RGMII 引脚表矛盾按表末汇总查手册和参考设计，勿套用 [AM64x 的 DDR 归一化](../review-am64x-ddr-layout/SKILL.md)。

逐项列端口、网络和位号、实测、出处及满足／不满足／证据不足／不适用。建议偏差另列。单端 50 Ω 和差分 100 Ω 等目标需叠层和场求解，未给阈值的只报几何事实。
