# L7-DISPLAY-IO

两独立流 → 待补切换及转换 → 两组 DP / HDMI

## HOLD

HOLD     /     PS176 and DP lane switch pending verified reference. No passive fan-out. Confirm HPD gating and source display count.

HOLD     /     Confirm DP pin 13 / 14 straps, AUX bias, HPD conditioning and DP_PWR drop at 500 mA. Keep both high-speed paths independent.

HOLD     /     Outputs default off. Connect DDC, HPD, CEC, ON and TMDS only after validating converter voltage domain and sequencing.

HOLD     /     Do not backfeed DP cable power. Confirm PS176 rail needs and monitor open-drain faults at the management slot.

## 验收计划（未执行）

分别验证 DP+DP、HDMI+HDMI 和混合双 4K60，检查 HPD、EDID、HDCP、热插拔及唤醒。

原理图外部边界与单引脚网络见 Open-nets.csv。未完成器件资料复核和独立保护验证前不得通电。