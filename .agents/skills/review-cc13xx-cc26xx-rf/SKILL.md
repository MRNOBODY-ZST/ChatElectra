---
name: review-cc13xx-cc26xx-rf
description: 对照 TI SWRA640H 和同器件参考板，只读核 CC13xx/CC26xx 巴伦、匹配、天线、DC/DC、时钟及 RF 实测证据。
---

# 审查 CC13xx / CC26xx 的射频硬件与 PCB

按[SWRA640H 表 1-1 与专项条目](references/swra640h.md)核完整料号、封装、频段、单／双频和 +20 dBm PA。确认前端差分或单端、偏置与固件 `frontEndMode`、`biasMode`。其他器件另查专用资料，如 [ESP32-S3](../review-esp32s3-layout/SKILL.md)。

## 射频对照

以对应版本的 TI 原理图、BOM、Gerber 和叠层核巴伦、匹配、滤波元件的封装、摆法和连接。缺图时 L1、L7、L10 等对照项标证据不足。图 4-3 的 2.4 GHz 引线可能特意加长，缩短后需重新调谐。射频器件下地平面须连续，射频通路下不得布线。

分别给 L4 几何长度差与 L6 电气失衡（1.5 dB、10°）。量线长无法证明幅相。LC 滤波器到天线的较长 50 Ω 线要核叠层和场求解，不套给巴伦内部短线。更换器件、封装或布局时列出偏差、与参考板对比的 S21、S22 仿真及调谐、谐波、功率、灵敏度实测缺口。不凭几何放行，不替代法规测试。

## 电源与时钟

核 VDDS 范围、实际引脚与 CCFG。DC/DC 要靠近 DCDC_SW，经电感到 VDDR，输出电容短直回地。Global LDO 的 VDDS_DCDC 接 VDDS，DCDC_SW 悬空。外部稳压器模式只适用于 CC26x0，VDDS_DCDC 接地，VDDS 与 VDDR 共轨。boost 要求 VDDS ≥ 2.1 V。分清表中示例值与硬要求。

核 TCXO 适用系列、24/48 MHz 内置电容阵列和[32.768 kHz 负载计算](references/evidence.md)。**禁止在 X24M、X48M 加测试点或直接探测。**

在线核 session 和 PCB UUID，用[取证表](references/evidence.md)记录位号、网络、层、实测、原文图号页码和满足／不满足／证据不足／不适用，单列需仿真或实测的差异。
