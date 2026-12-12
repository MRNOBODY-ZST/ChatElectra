# L7-MCU-MGMT

AUX3V3 → ESP32-C6 → SPI LCD、风扇、USB 调试

## HOLD

HOLD     /     3.5 in SPI module only. Verify ST7796S carrier, BL driver and fan open collector levels. USB service on P2.

HOLD     /     No VBUS to AUX path. Confirm USB attach sense policy. Fan feed requires separate fused 12 V branch.

## 验收计划（未执行）

验证复位、下载绑带、USB 枚举、屏幕逻辑电平、无线峰值供电、风扇停转和转速反馈。

原理图外部边界与单引脚网络见 Open-nets.csv。未完成器件资料复核和独立保护验证前不得通电。