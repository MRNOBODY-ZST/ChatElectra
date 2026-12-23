# STM32 单片机的硬件设计 · 取证与出处

| 检查表章节 | 需要看什么 | 从哪里拿 |
|---|---|---|
| AN5373 §2.1 – 2.2 供电与去耦 | 每个 VDD 引脚有没有 100 nF；整包的 10 µF；VDD11 的电感和电容、电容地端接哪里；VCAP 电容；VDDA、VREF+、VBAT、VDDIO2、VDDUSB 的电容；不用 SMPS 时相关引脚的处理 | 原理图 + BOM 逐引脚核对；`inspectBoard` 读电容、电感的位置与所在面；`inspectNet` 读电容到引脚的线段和过孔 |
| AN5373 §2.3 上电顺序 | 各路电源谁先上、谁先掉；各路去耦电容总量 | 电源树和使能关系来自原理图；波形由工程师实测 |
| AN5373 §2.4 复位 | NRST 上接了什么，是否接到调试连接器和其他器件 | 原理图；`inspectNet` 读 NRST 网 |
| AN5373 §3 封装 | 料号、封装库、原理图符号是否同为带 SMPS 或不带 SMPS 的版本 | BOM + 数据手册；`inspectBoard` 读封装名 |
| AN5373 §5 启动 | PH3-BOOT0 接了什么；选项位配置 | 原理图；选项字节由工程师提供 |
| AN5373 §6 调试 | PA13、PA14（以及 JTAG 的 PA15、PB3、PB4）是否引出；外加上下拉的方向；连接器上有没有 NRST | 原理图 |
| AN5373 §7、AN1709 §5.1.2 – 5.1.3 去耦与地 | 电容到电源、地引脚的距离和线长；VSS 引脚到地过孔的线长；地平面上有没有槽和分割 | `inspectBoard`、`inspectNet`；`inspectRegion` 限定地层取 MCU 区域的铺铜和非地图元 |
| AN2867 §3.3 – 3.5、§4.2 振荡器计算 | CL1、CL2、RExt 的值；晶体 CL、C0、ESR、DL；MCU 的 gm 或 Gm_crit_max | 原理图 + BOM；晶体数据手册；MCU 数据手册 |
| AN2867 §7 振荡器布局 | 晶体到 OSC 引脚的线长；CL1 与 CL2 是否对称；保护环和接地过孔；晶体下方的局部地及其与主地的连接点；附近的其他网；测试点 | `inspectNet` 读 OSC_IN、OSC_OUT（或 OSC32）两个网，沿 `cursor` 取完；`inspectRegion` 逐层取晶体区域；`capture_board_view` 看当前画布 |
| AN1709 §5.1.7 高速走线 | 层数和每层用途；高速线有没有跨平面缺口；过孔数；走线总长；到板边的距离 | `inspectBoard` 的铜层清单；`inspectNet`；`inspectRegion` 取相邻平面层；每层用途以工程师的叠层表为准 |
| AN1709 §5.1.4、AN5373 §7.6 未用 I/O | 未用引脚的硬件处理和软件配置 | 原理图；软件配置由工程师提供 |

## 算负载电容和增益裕量

晶体换型或 MCU 出线受阻时，按[时钟与调试区](../../place-interface-group/references/clock-debug.md)分别检查 HSE、LSE 的实际占地及 SWD、BOOT 贯通孔。复查下面的参数和走线，列出可尝试的方案。只读审查不改板。

用户问“晶体配多大电容”“这只晶体能不能起振”时，按 [an2867.md](an2867.md) §3.3 和 §3.4 的公式算：

```text
CL      = (CL1 × CL2) ÷ (CL1 + CL2) + Cs          CL1 = CL2 = C 时：C = 2 × (CL − Cs)
gm_crit = 4 × ESR × (2πF)² × (C0 + CL)²
判据    = gm_crit < Gm_crit_max        或        gm ÷ gm_crit > 5
RExt 初值 = 1 ÷ (2π × F × CL2)        加了 RExt 后把 gm_crit 里的 ESR 换成 ESR + RExt 重算
```

- `CL`：晶体数据手册的标称负载电容。`CL1`、`CL2`：两只外接电容。
- `Cs`：从晶体两端看的合计杂散电容（引脚电容加 PCB 寄生）。AN2867 没给通用值，只在算例里用了 5 pF。它与 AN2519 里“每个引脚的 CS”不是同一个量，两份文档的公式不能混用。
- `ESR`：晶体最大等效串联电阻，Ω。`F`：标称频率，Hz。`C0`：晶体并联电容，F。
- `gm`、`Gm_crit_max`：MCU 数据手册给其中一个，A/V。两者的换算是 Gm_crit_max = gm ÷ 5。

**示例（晶体参数是为演示编的，不是任何真实料号）**

HSE：假设晶体 F = 16 MHz、CL = 10 pF、C0 = 3 pF、最大 ESR = 60 Ω，假设 Cs = 4 pF，MCU 是 STM32U5（表 6：HSE 的 Gm_crit_max = 1.5 mA/V，gm 最小 7.5 mA/V）。

1. 负载电容：C = 2 × (10 − 4) = 12 pF，所以 CL1 = CL2 = 12 pF。验算：12 × 12 ÷ 24 + 4 = 10 pF。
2. gm_crit = 4 × 60 × (2π × 16×10⁶)² × (3×10⁻¹² + 10×10⁻¹²)² = 240 × 1.0106×10¹⁶ × 1.69×10⁻²² ≈ 4.10×10⁻⁴ A/V = 0.41 mA/V。
3. 判据：0.41 mA/V < 1.5 mA/V，通过。换成增益裕量是 7.5 ÷ 0.41 ≈ 18，大于 5。
4. 如果实测驱动功率超标而要加 RExt：初值 1 ÷ (2π × 16×10⁶ × 12×10⁻¹²) ≈ 829 Ω。带上它重算，gm_crit = 4 × (60 + 829) × … ≈ 6.1 mA/V，已经超过 1.5 mA/V，增益裕量只剩约 1.2。这个初值在本例里不能用，要减小 RExt 或换晶体。这一步说明 RExt 不能只按公式取值，必须回头重算。

LSE：假设晶体 F = 32.768 kHz、CL = 7 pF、C0 = 1.2 pF、最大 ESR = 70 kΩ。gm_crit = 4 × 70000 × (2π × 32768)² × (8.2×10⁻¹²)² ≈ 0.80 µA/V。对照表 5 的 U5 一行：中低驱动档 Gm_crit_max = 0.75 µA/V，不通过；中高驱动档 1.7 µA/V，通过。结论要写明依赖软件选的驱动档。

回答时还要说明四点：Cs 是估计值，算出的电容只是起点，AN2867 要求再用实测频率微调；跨导要以该器件数据手册为准；驱动功率和安全系数需要实测；AN2867 不建议在 32 kHz 振荡器上加外接电阻。

## 出处

- ST AN5373 Rev 7（2023 年 11 月），SHA-256 `03d7110a104179d6ced7633ff3ed56d3445045181943c2df651d1c9dc4daa4b1`。[原文 PDF](https://www.st.com/resource/en/application_note/an5373-getting-started-with-stm32u575585-mcu-hardware-development-stmicroelectronics.pdf)
- ST AN2867 Rev 25（2026 年 10 月），SHA-256 `cc868fd2b301d422bb4f58c11c8d9f7214037ae4414a2da56ab9c55f78b5d578`。[原文 PDF](https://www.st.com/resource/en/application_note/an2867-guidelines-for-oscillator-design-on-stm8afals-and-stm32-mcusmpus-stmicroelectronics.pdf)
- ST AN1709 Rev 5（2026 年 5 月），SHA-256 `1ad74c7aad92364cd2f64b10dd6a8507aa1c9e6768d49df0809566cbfad3e9f0`。[原文 PDF](https://www.st.com/resource/en/application_note/an1709-emc-design-guide-for-stm8-stm32-and-legacy-mcus-stmicroelectronics.pdf)

用 `stm32u5-hardware`、`stm32-oscillator`、`stm32-emc` 限定 [知识库](../../../../knowledge/README.md) 的检索范围。用 `kb_search`、`kb_show` 核引文、页码和哈希。
