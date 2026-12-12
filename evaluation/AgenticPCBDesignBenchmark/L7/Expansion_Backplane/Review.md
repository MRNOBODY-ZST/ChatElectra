# L7-EXP-BACKPLANE

管理主干 → 双 I²C 开关和三组 GPIO → 10 槽

## HOLD

HOLD     /     Root ID 0x52   /   TCA9535 0x20 - 0x22. Unused grounded GPIO must remain inputs. Isolate before changing banks.

## 验收计划（未执行）

测断电缺省 EN，验证根 ID、逐槽唯一应答、卡死总线隔离、拔出顺序和拒绝超预算模块。

原理图外部边界与单引脚网络见 Open-nets.csv。未完成器件资料复核和独立保护验证前不得通电。