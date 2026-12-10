# A · 两层 ATmega328P 低速接口板

自制 PCB 用 3.3 V 稳压输入和 MCU 内部 RC 时钟，留出 AVR ISP 接口。U1 为 ATMEGA328P-AU，32 引脚 TQFP。8 个双针接口各引出一根信号和地，覆盖 UART RX/TX、两路 ADC 输入及四路 GPIO。每路串接一只 33 Ω 电阻。J9 为稳压电源输入，J10 的 1–6 脚依次为 MISO、VCC、SCK、MOSI、RESET、GND。RESET 有 10 kΩ 上拉。C1–C4 为 100 nF，C5 为输入端 10 µF，AVCC 接 VCC，AREF 仅通过 C4 旁路到地。连接外部 ADC 信号时需满足 MCU 的电气额定值。板上共 25 个器件、4 个 2.5 mm 非金属化固定孔，板框为 1800 × 1600 mil。[布板输入](board.json)

## 元件及引脚来源

MCU 采用芯片资料图 1-1 的 **32 TQFP Top View**。数据手册镜像文件的 SHA-256 为 `29fd4feb39bbbb559e38affe8174f99e9c0827cb2b2b002a5975065301f65d0d`。引脚映射保存在输入的 `channels`、`mcuSupportPins` 与 `intentionallyUnusedPins`。8 个信号各分为 MCU 至串阻、串阻至接口两条目标网，共 16 条。编译输入时由 EDA 在自己的系统库按 MPN 和 LCSC 编码双重比对，实例化后逐位号、逐焊盘读取。仓库记录型号、输入规格和自己的构建程序，运行时使用该用户有权访问的库。[Microchip 产品页](https://www.microchip.com/en-us/product/ATmega328P) · [Atmel 原厂数据手册镜像，第 2 页图 1-1](https://cdn-shop.adafruit.com/datasheets/ATMEGA328P.pdf#page=2)

## 生成源板

需要安装嘉立创专业版，终端可运行 `lceda-pro`，系统器件库可查询。命令在指定新目录创建并保存文件夹工程。打开输出的 `.eprj3` 后双击其 PCB。生成器为该工程建立独立隐藏会话，放置 25 个器件并分配各脚网络，在两层上连接支持网络，锁定其铜与连接器、MCU、去耦件。R1–R8 在输入状态留出整理空间。导出目录同时包含 BOM 和输入验收摘要。

```powershell
npm --prefix extension ci
npm --prefix extension run build
node extension/scripts/mcu-2l.mjs --export ./mcu-input
```

每次生成新的工程、PCB 和图元 UUID。支持网络的几何冻结在输入中，由最初自制方案的原生布线结果提取，共 101 根线段和 4 个过孔。生成器用宿主 SDK 重建并锁定这些记录，再重开源板核对飞线。该夹具检验现有 PCB 的局部改版；随原生工程生成的空原理图页只用于宿主的工程层次。实物供电、ADC 噪声、信号完整性、固件和生产测试另需验证。[冻结的支持铜](protected-copper.json) · [位号与 BOM](bom.csv)
