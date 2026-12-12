# L7-PD-EPR-240

保险支路 → 硬件保护 → 待补 16 V 预升压 → BQ25756 → 待补隔离 → 48 V / 5 A

## HOLD

HOLD     /     Service header carries logic only. Dedicated power blades and returns require mechanical approval.

HOLD     /     Verify startup SOA, input TVS, inductive clamp, backfeed and fuse selectivity. No live insertion.

HOLD     /     GPIO0 / 1 mapping provisional. No contract until patch, VBUS disconnect, discharge, OVP and connector qualified. Never tie VB_PORT to VB_LV.

HOLD     /     VAC floating from USB until isolation is approved. Verify bootstrap drive, filtering, AC bulk, TS, current limit and reverse-only start.

HOLD     /     PP5V only. Size VAC reservoir and damping after control-loop verification. 5 V path must disconnect before EPR.

## 验收计划（未执行）

先核反向限流和无合同关断。再用协议仪及电子负载验证 48 V / 5 A 合同、断线放电、过温、过流、CC 短路和禁用不合格线缆。

原理图外部边界与单引脚网络见 Open-nets.csv。未完成器件资料复核和独立保护验证前不得通电。