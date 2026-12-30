---
name: review-esp32s3-layout
description: 依据乐鑫固定版指南只读审查 ESP32-S3 裸片或模组的电源、天线、存储器、时钟和外部接口 PCB 布局。
---

# 审查 ESP32-S3 的 PCB 布局

只核 ESP32-S3。按封装和原理图引脚确认裸片、模组及真实信号，依[乐鑫 PCB 检查表](references/esp32s3-pcb-layout.md)选节。启动、Strapping、上电时序另查原理图指南。

查实际差分线时，按[逐段路径与参考](../review-highspeed-layout/references/signal-paths.md)复核离对、换层和邻网。

- 裸片查 A–E 叠层、电源与 EPAD、外置晶振、RF 与天线、Flash/PSRAM。模组底板重点核 J 节摆放与天线净空、B 节供电入口，内部已集成的晶振、RF 匹配和 Flash 走线不适用。
- 按实际启用的功能查 F–I 的 UART0、原生 USB、SDIO、触摸，问题回溯看 K。CP2102N、CH340 等桥接芯片另查自身资料。知识库范围 `esp32s3-layout`、`esp32s3-uart`、`esp32s3-native-usb`。

## 核实铜和证据

用 `inspectBoard` 绑定 session、PCB UUID 和版本。`inspectNetRules` 看标称规则与配对，`inspectNet` 取完各层线段和过孔，`inspectRegion` 带 `includePourState:true` 取完相关区域。逐页核实地铜，只有层名、铺铜边框或截图不足以确认实填。

报位号、网、层、端点、实测和原文条目。总线长、两点路径和中心直距分别量，1 mil = 0.0254 mm。定性建议不自设阈值。50、90、100 Ω 需叠层与场求解报告，原生 USB 有报告时可用 `kb_check_impedance({observation})` 核 90 Ω ±10%。

逐项分满足、不满足、证据不足、不适用并列缺项。改位另用[布局](../place-interface-group/SKILL.md)，[普通双焊盘找路](../route-selected-nets/SKILL.md)不处理 USB 差分或 RF。

## 出处与许可

原文版权归 Espressif Systems，按 CC BY-SA 4.0 发布。检查表是其改编，同样按 CC BY-SA 4.0 提供。[固定版本原文](https://github.com/espressif/esp-hardware-design-guidelines/blob/170d5a258999e94495d0f8eb1a2e41196adc8d5c/docs/en/pcb-layout-design.rst) · [知识库命令](../../../knowledge/README.md)
