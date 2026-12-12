# L8-SATCOM-Ku-POWER

辅助 3.3 V 与分区遥测

## HOLD

HOLD     /     No PA drain or gate outputs. Require independent hardware interlock and verified bias sequence. No full-power connection.

HOLD     /     Confirm bus capacitance, alarm polarity and sensor operating limits. Hardware thermal trips must remain independent of software.

HOLD     /     Verify shunt value after BF current budget. Kelvin pick-up on BF feed only. No PA current or software-only thermal protection.

HOLD     /     Verify shunt value after BF current budget. Kelvin pick-up on BF feed only. No PA current or software-only thermal protection.

## 验收计划（未执行）

Ku 数模和阵面电源树，VR1902 功耗依据。八区温压流采集，故障独立关断。PA 栅漏互锁，过流过压及反灌。三档功率及效率，最差热和压降。

原理图外部边界与单引脚网络见 Open-nets.csv。未完成器件资料复核和独立保护验证前不得通电。