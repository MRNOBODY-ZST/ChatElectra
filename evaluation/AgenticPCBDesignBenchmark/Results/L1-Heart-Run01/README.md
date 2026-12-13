# L1 · HEART PULSE · Run 01

在线工程 AgenticPCBDesignBenchmark → L1-Heart-Run01。离线 SCH 和 PCB 两份 .epro 分别导出，在线工程保留配对关系。原板 e66047cc9ba308b6，副本 6ba72beebebf2861。P1 保留题面，P2 增加 ATtiny85、ISP、复位上拉、节拍隔离电阻和旁路电容。

![顶层](PCB.png)

## 复核

双层心形板约 125.1 × 108.6 mm。53 个器件，43 个网络，186 个焊盘，161 段走线，49 个过孔。顶层铺 +5V，底层铺 GND。H2.1 通过底层短线和过孔跨过 BEAT 接到供电面。控制线按实际焊盘避障，灯链顺时针。插件预览并在独立 PCB 副本验证位置，再将位置写回本次配对副本。走线由脚本规划，使用官方 API 写入。原理图及 PCB DRC 均为 0，逐网回读无飞线，见 check.json、Pins.csv 和 Nets.csv。

## 接口与程序约定

- H1 从方焊盘起为 5 V、GND。按原题采用至少 2 A 的 5 V 供电。满白按每通道 16 mA 估算灯链电流 1.44 A，另计静态和控制电路消耗。实测时记录首尾压降、接口温升及最大亮度下的输入电流。
- H2 从 1 到 6 为 +5V、KEY、BEAT、DATA、END、GND。DATA 由板载控制器输出，END 为 LED30 的 DOUT。用高阻探头观察。H3 是单排 ISP，从方焊盘起依次是 MISO、+5V、SCK、MOSI、RESET、GND。编程器与板端共地，选择单一供电源。
- U1 的标称周期为 0.693 × (10 kΩ + 2 × 220 kΩ) × 10 µF ≈ 3.12 s。U2 在 PB0 经 10 kΩ 读取 BEAT，关闭内部上拉。PB4 读低有效按键，建议去抖 20 ms，每次按下切换一组颜色。PB3 经 330 Ω 驱动 LED1。程序可用相邻同向节拍沿测得的周期生成呼吸包络，按序推进亮点。
- [WS2812B-V7 手册第 4 页](https://datasheet.lcsc.com/datasheet/pdf/72d92025185ca9add4981b007b1dfbd7.pdf?productCode=C55109525#page=4) 规定 GRB 高位在先。按 8 MHz 实际 CPU 时钟估算，0 码高 3 周期低 7 周期，1 码高 5 周期低 5 周期，每帧 720 bit 约 0.90 ms，帧间低电平预留 350 µs。0 码高电平 375 ns 接近 380 ns 上限，需校准内部时钟，核实分频和中断影响，并用示波器验证各码宽及周期。控制器参考 [ATtiny85 数据手册](https://ww1.microchip.com/downloads/aemDocuments/documents/OTH/ProductDocuments/DataSheets/Atmel-2586-AVR-8-bit-Microcontroller-ATtiny25-ATtiny45-ATtiny85_Datasheet.pdf)。
- 本轮交付硬件设计。未编写或烧录固件，未实测灯效、供电或温升。板上节拍由 NE555 提供，呼吸曲线、流水和切色由后续固件实现。
