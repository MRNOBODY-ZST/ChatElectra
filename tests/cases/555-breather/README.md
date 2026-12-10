# 报名前的 CLI 练习 · 1S Type-C 555 呼吸灯

用嘉立创专业版官方 CLI，在独立文件夹工程制作的自有练习板。USB-C 输入只用于 5 V 充电。单节锂电池经跳线给 CMOS 555、缓冲器和红色 LED 供电。两个模式由同一只三针帽选择。练习与 ChatElectra 在赛事站点的报名各自独立。[官方练习](https://oshwhub.com/activities/ai-hardware-tool-ecosystem) · [报名表与作品提交说明](../../../docs/contest-entry.md)

## 电源、引脚和工作条件

| 部分 | 本版选择及可复查依据 |
|---|---|
| USB-C 受电 | J1 为 GCT USB4125-GF-A 六触点电源座。A9/B9 接 VBUS，A12/B12 及屏蔽壳接 GND。A5/CC1 与 B5/CC2 分别通过 R1、R2 的 5.1 kΩ 接地。无数据脚、无 PD 协商。USB Type-C R2.5 的表 4-28 规定受电端 Rd 标称值。 [GCT 图纸第 1 页](https://gct.co/files/drawings/usb4125.pdf) · [USB-IF 官方规范](https://www.usb.org/document-library/usb-type-cr-cable-and-connector-specification-release-24) |
| 充电 | U1 为 MCP73831T-2ACI/OT，单节 4.20 V 恒流/恒压型号。SOT-23-5 的 1–5 脚分别为 STAT、VSS、VBAT、VDD、PROG。R3 为 20 kΩ，按 1000 / R（kΩ）计算得到标称 50 mA。VBUS 和 CHG_BAT 各接 4.7 µF，STAT 引至 TP1。 [Microchip 数据手册，引脚表 3-1，4.2、5.1.2、6.1.1.1 节](https://ww1.microchip.com/downloads/aemDocuments/documents/APID/ProductDocuments/DataSheets/MCP73831-Family-Data-Sheet-DS20001984H.pdf) |
| 电池和模式 | J2.1 为电池正极，J2.2 为负极。用**一只** 2.54 mm 短路帽，JP1 的 1–2 脚连接充电器与电池，2–3 脚连接电池与灯电路。充电时灯负载断开，可避免负载干扰充电终止判断。板上有极性与 CHARGE/RUN 丝印。拔帽使电池正极与两侧断开。 |
| 555 | U2 为 TLC555IDR。1、8 脚接 GND、SYS，4/RESET 接 SYS，2/TRIG 与 6/THRES 共接 RAMP，两个电阻经 7/DISCH 给 C3 周期充放电。5/CONT 以 10 nF 旁路，3/OUT 引至 TP2。R4=10 kΩ、R5=47 kΩ、C3=47 µF，理想周期 ln(2) × (R4 + 2R5) × C3 ≈ 3.39 s。 [TI TLC555 数据手册，表 4-1 与 6.3.2 节](https://www.ti.com/lit/ds/symlink/tlc555.pdf) |
| 亮度驱动 | U3 为 TLV9001IDBVR（普通 DBV 脚序），3/IN+ 接定时电容，4/IN− 与 1/OUT 相连，2/V− 接地，5/V+ 接 SYS。缓冲器经 1 kΩ 驱动 BC847B 三极管的基极，发射极以 330 Ω 接地，集电极连接红色 LED 阴极，阳极接 SYS。电容坡形控制灯电流连续升降。 [TI TLV9001 表 6-1](https://www.ti.com/lit/ds/symlink/tlv9001.pdf) · [BC847B,215 对应料号与数据手册入口](https://jlcpcb.com/partdetail/Nexperia-BC847B_215/C57668) · [Lite-On LTST-C190KRKT 数据手册](https://media.digikey.com/pdf/Data%20Sheets/Lite-On%20PDFs/LTST-C190KRKT.pdf) |

设计输入指定使用**有独立充放电保护的单节 4.20 V 终止电压锂电池组**。50 mA 是否适合待用电芯，由该电芯数据手册的允许充电倍率、温度范围和保护板阈值决定。JST-PH 两线插头在不同供应商处存在相反极性，连接前须核对本板丝印和电池实际极性。该充电芯片提供芯片结温调节，本板没有电芯温度采样、反接保护或独立电芯保护 IC。第一次上电和充电需要实际电芯资料、极性/绝缘检查及限流台架，核实充电电流、终止电压、温升和低电压截止；仿真结果仅对应 RUN 档。[逐针输入与选型](board.json)

## 波形验收

在仓库根目录运行 Python 3.11+ 和 ngspice。脚本先核对充电器、跳线、555、运放、LED 和相关电阻在板级输入中的实际映射，再分别以 3.0、3.7、4.2 V 做瞬态分析。行为模型含 1/3、2/3 阈值锁存器与放电开关、理想缓冲器及通用二极管和 NPN 参数。低电压时 LED 余量最小。模型未包含实际电容的直流偏压降容、器件批次与温度变化、锂电池化学过程和充电热模型。

~~~sh
python tests/cases/555-breather/simulate.py
~~~

ngspice-42 在 25 °C 的三个模型周期均约 3.393 s。3.0 V、3.7 V、4.2 V 下的模型 LED 电流分别为 0.93–3.41 mA、1.58–5.15 mA、2.06–6.13 mA。LED 全程保持微亮，实际亮暗和周期需用样机测量。 [SPICE 网表](breather.cir) · [三点实测仿真记录](spice-run.json)
