---
name: review-avr-hardware
description: 按 Microchip AN2519 只读核对 AVR 供电与模拟去耦、RESET、编程接口、晶体负载电容和布局。
---

# 审查 AVR 单片机的硬件设计

用具体 AVR 料号与封装手册确定引脚、熔丝位和频率。按[AN2519 检查表](references/an2519.md)选用对应章节。EMC 另查 AVR040，本表不作认证判断。

| 检查项 | 先确认的条件与取证 |
|---|---|
| 电源 §2 | 用网表、BOM 逐对核 VCC/GND，AVCC 与 AREF 分开查。即使同网也核各电容的面别、接入和回路。量铜路径用 [AVR 去耦追踪](../review-avr-decoupling/SKILL.md) |
| 复位 §3 | 查上拉、保护二极管、按键串阻和对地电容。debugWIRE 的上拉至少 10 kΩ。debugWIRE、PDI 禁用 RESET 电容，SPI ISP 则有 100 nF 推荐电路 |
| 编程 §4 | 区分 SPI ISP、JTAG、PDI、TPI、UPDI。查共用线负载、串阻、多 AVR 的 SCK 选通和 JTAG 滤波 |
| 时钟 §5–6 | 区分外部晶体、陶瓷谐振器、32.768 kHz 和内部 RC。查 XTAL/TOSC 焊盘、两支线长、周边地铜以及未用脚接法 |

公式 2 假设两只电容相等，单只 `C = 2 × CL − CS`。CL 来自晶体手册，CS 是**每脚**杂散，未知时可用 5、10 pF 各估一次并注明假设。普通高频 22–33 pF 仅为建议，ATmega PB 系列另核总电容 22 pF 限制。

在线读板先绑定 session 和 PCB UUID，用 `inspectBoard` 定位，`inspectNet`、`inspectRegion` 查走线和铜区（mil）。按条目给适用配置、引脚和位号、实测、页码及满足／不满足／证据不足／不适用。100 nF、4.7 kΩ、330 Ω 等典型值偏差单列，未给距离阈值时只报实测。知识库范围 `avr-hardware`、`avr-decoupling`。

## 出处

Microchip AN2519，文档号 DS00002519A（2017），官方 PDF 的 SHA-256 为 `6cbc68c178d1dd656f166cc57e272bc99aacce0634f6463ac87253f9f77c736e`。[原文 PDF](https://ww1.microchip.com/downloads/en/Appnotes/00002519A.pdf) · [知识库命令](../../../knowledge/README.md)
