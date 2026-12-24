# STM32F411xC/xE 的 I²C 时钟与 ROM 入口

核实完整料号、封装复用表、硅版本及实际启用的启动程序。下表仅适用于以 PCLK1 驱动旧式 CCR/TRISE 控制器的 F411 示例。不同系列的时序寄存器和 ROM 引脚另查。

## 从总线指标反查时钟树

[DS10314 Rev 8](https://www.st.com/resource/en/datasheet/stm32f411ce.pdf) 表 58 注 2 与 [RM0383 Rev 4](https://www.st.com/resource/en/reference_manual/rm0383-stm32f411xce-advanced-armbased-32bit-mcus-stmicroelectronics.pdf) 第 108–109、499–500 页要求，400 kHz 快速模式的 PCLK1 必须是 10 MHz 的整数倍。SYSCLK 96 MHz 经 AHB 和 APB1 合法预分频无法得到该值。核 RCC 实际时钟源、分频及各外设上限，不能把 APB 定时器的倍频用于 I²C。

以下以 HSE 8 MHz、AHB 不分频、主 PLL 同时提供 USB 48 MHz 为例。频率单位为 MHz，SCL 周期按理想计数计算。FREQ 为 I2C_CR2 对应字段。CCR 是计数值，模式位另列。

| 目的 | M/N/P/Q | SYSCLK | APB1 分频 | FREQ | CCR | TRISE | 理想高 / 低时间 |
|---|---|---:|---:|---:|---:|---:|---|
| 标准 80 kHz，F/S=0 | 4/96/2/4 | 96 | 4 | 24 | 150 | 25 | 6.25 / 6.25 µs |
| 快速 400 kHz，F/S=1、DUTY=1 | 4/120/4/5 | 60 | 2 | 30 | 3 | 10 | 0.90 / 1.60 µs |

高、低时间各为 CCR × PCLK1 周期，快速 16/9 占空设置时再分别乘 9、16。保持 PE=0 写入 CCR 和 TRISE。换主频需重核稳压档、闪存等待周期、所有定时与看门狗。降速后用完整事务的时钟数和最坏伸展重算超时，包含重复起始、重试和其他任务阻塞。

[ES0287 Rev 6](https://www.st.com/resource/en/errata_sheet/es0287-stm32f411xcxe-device-errata-stmicroelectronics.pdf) §2.9.4 指出控制器标准模式 88–100 kHz 的重复起始风险，检查目标伸展或无伸展且 SCL 上升超过 300 ns 的条件。80 kHz 是留裕量的试算值。还需按适用版本核勘误、总线上拉和电容，实测两端高低电平、边沿及重复起始。目标器件标称支持 400 kHz 不能证明整条总线满足时序。

## 区分应用复用与 ROM 检测

- DS10314 表 9 的应用映射中，PB10 AF4 为 I²C2 SCL，PB9 AF9 为 I²C2 SDA，PB9 AF4 则属于 I²C1。逐个核引脚、开漏与两侧供电域。
- [AN2606 Rev 71](https://www.st.com/resource/en/application_note/an2606-introduction-to-system-memory-boot-mode-on-stm32-mcus-stmicroelectronics.pdf) 第 49–50、190–194 页的 F411 ROM 另用 PB10/PB3 检测 I²C2，USART1_RX 的 PA10 采用无上下拉输入。排针悬空可能影响 ROM 选口。按目标启动方式检查 BOOT0、PB2、重置时序、外设静默和 USB 数据线。仅需夹具 DFU 时，可由夹具提供 PA10 空闲高电平并隔离冲突源，结合漏电、驱动和电源时序定阻值。要求裸板下载时另核无夹具状态。应用初始化发生在 ROM 检测后。
- 分开记录固件配置、原理图约束和实测结果。核对正常与异常上电、掉电、重新枚举和反复复位时的实际选口与负载禁用状态。
