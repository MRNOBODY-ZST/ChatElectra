---
name: review-avr-decoupling
description: 按封装引脚与指定去耦电容检查 AVR 板的供电支路、地返回支路和 AREF 旁路，报告同层铜段、实测长度及缺失证据。适用于工程师要核对电容是否实际接近相应电源引脚对、或者要追查某个走线绕远的 AVR 布局。
---

# 检查 AVR 去耦支路

先确认 MCU 的确切 MPN、封装和本板参考电压配置。通过 `chatelectra_knowledge.kb_search` 在 `avr-decoupling` 范围读取 AN2519 第 6 页的适用条件。对照器件手册、BOM 和原理图，列出 MCU 的电源/地引脚号、对应电容位号及两端焊盘号。AVCC 和 VCC 可能同网，共用网名仍需逐一核对物理引脚。未指定的地引脚应保留为未知。[厂商来源及库内引文](../../../knowledge/README.md)

在指定会话用 `bridgeInfo` 和 `inspectBoard` 确认当前 PCB。用 `extension/scripts/board-snapshot.mjs` 取指定窗口的原生区域快照，取得板 UUID 与 revision。为这块板准备引脚对应表，再从仓库根目录运行以下命令。[引脚表示例](../../../tests/cases/mcu-2l/decoupling-pins.json)

```powershell
python companion/decoupling.py region.json pins.json --board <PCB-UUID> --revision <revision>
```

逐个电容报告 `supply` 和 `return`。对 `observed` 给出源焊盘、目标焊盘、同层铜线 ID 与中心线长度，指出较绕的实际段。对 `unknown` 检查读板窗口、T 形接入、过孔、铺铜或焊盘形状，并在需要时定位到原板。仅用矩形、椭圆或长圆 SMD 焊盘的内切圆证明线端接入。一个已观察到的同层通路不能给出回路电感、阻抗、噪声或电源纹波。软件没有通用的合格长度阈值。[可独立重放的 MCU 案例](../../../tests/cases/mcu-2l/decoupling/README.md)
