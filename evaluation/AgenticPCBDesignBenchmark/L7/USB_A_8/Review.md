# L7-USB-A-8

两路上行 → 2 × USB5744 → 8 × TPS2553 + USB-A

## HOLD

HOLD     /     Verify 5 A branch derating at 8 x 900 mA plus hub power. Backplane supplies two independent host ports.

HOLD     /     V5A and V5B must remain separate. Validate startup sequencing with RESET_N held low.

HOLD     /     Upstream A routed to its own root port. Verify clock input swing, reset timing and backplane pairs before release.

HOLD     /     Upstream B routed to its own root port. Verify clock input swing, reset timing and backplane pairs before release.

HOLD     /     Verify effective capacitance, inrush and combined overcurrent response with all eight ports populated.

## 验收计划（未执行）

逐口枚举、双组并发和 900 mA 压降。单口短路需只关故障口，其他七口持续传输。

原理图外部边界与单引脚网络见 Open-nets.csv。未完成器件资料复核和独立保护验证前不得通电。