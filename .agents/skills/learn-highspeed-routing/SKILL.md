---
name: learn-highspeed-routing
description: 仅用于受托高速训练，核实信号用途，对比插向、连续参考、换层与时钟代价。
---

# 先证实高速路径存在

按[高速专项](../review-highspeed-layout/SKILL.md)和[实际信号路径](../review-highspeed-layout/references/signal-paths.md)先确认实际数据链、时钟及适用预算。只有供电的 Type-C 退出数据比较，继续查 CC 和供电。存储接口另按[字节组和公共时钟](../review-highspeed-layout/references/ddr-checks.md)逐脚比较。

有可比方案时先指定共同端点、观察范围和否决条件。保留预检、重开后的路径差异、参考铜与最差邻网变化。资料不足或模型不支持的单列。按[每轮复核](../learn-review-checklist/SKILL.md)交接，几何改善不作合规签核。
