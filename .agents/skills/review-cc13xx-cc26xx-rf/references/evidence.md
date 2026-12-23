# CC13xx / CC26xx 的射频硬件与 PCB · 取证与出处

| 检查表章节 | 需要看什么 | 从哪里拿 |
|---|---|---|
| 1 参考设计 | 器件、频段与表 1-1 的参考设计是否对应 | 工程师说明；检查表表 1-1 |
| 2 前端配置 | 用了几个 RF 引脚；有没有 RX_TX 偏置电感；固件设置与硬件是否一致 | 原理图；固件设置 |
| 3 原理图 | 24/48 MHz 晶体；是否需要外部负载电容（ARIB T-108、中国 470–510 MHz、+20 dBm）；32.768 kHz 晶体是否必需；每个电源引脚的去耦；DCOUPL 的 1 µF；Bootloader、JTAG 引脚有没有被占用 | 原理图 + BOM；器件数据手册的引脚表 |
| 4.1 叠层 | 顶层到地层的介质厚度，与参考设计是否一致 | 板厂叠层表与参考设计叠层。`inspectBoard` 只能给出铜层清单 |
| 4.2–4.4 巴伦、LC 滤波器 | 巴伦元件位置和对称性；RF_P、RF_N 到单端口的线长；滤波器并联元件是否并排相邻；信号线是否直穿焊盘；射频通路下方各层有没有走线；参考地层有没有切缝 | `inspectBoard` 读元件位置和朝向；`inspectNet` 读各射频网的线段、过孔、长度；`inspectRegion` 逐层取射频通路范围内的图元和铺铜；`capture_board_view` 截图与参考设计并排看 |
| 4.3.1 20 dBm | 屏蔽罩形式；射频线是否换层及换层过孔位置；排针；电感电容的 Q 值与容差 | 装配图、BOM；`inspectNet` |
| 4.5 去耦 | 电容与芯片是否同层；电源是否先到电容再到引脚；每只电容是否有单独的地过孔；电容到对应引脚的距离 | `inspectBoard`；`inspectNet` 读电源网和地网在电容附近的线段与过孔 |
| 4.6 晶体电容 | 晶体到两只电容的回路长度；两只电容地端的距离；地线有没有绕晶体一圈 | `inspectNet` 读晶体两个网和附近的地线段；`inspectBoard` |
| 4.7 回流 | 电容地焊盘到芯片 EGP 之间，地层有没有断口 | `inspectRegion` 限定地层取铺铜和穿越的走线 |
| 4.8 DC/DC | 电感、输出电容到 DCDC_SW 引脚的距离；输出电容地焊盘到芯片地的连接 | `inspectBoard`；`inspectNet` 读 DCDC_SW、VDDR 和地网；`inspectRegion` |
| 4.9–4.10 天线匹配、传输线 | 匹配元件到天线馈点的距离；滤波器到天线那段走线的线宽、层、两侧地间距 | `inspectBoard`；`inspectNet`；`inspectNetRules` 读该网的线宽规则；阻抗另需叠层表和场求解 |
| 4.11、9 仿真 | 偏离参考设计之处有没有 S 参数对比 | 仿真报告 |
| 5 天线 | 匹配网络拓扑（单频 π 形，双频 LC + CL）；匹配是在裸板还是整机上做的 | 原理图；VNA 测试记录 |
| 6、7 晶体调谐、TCXO | 32.768 kHz 负载电容与晶体 CL；HF 晶体 CL 与电容阵列设置；TCXO 类型和串联电容 | 原理图；晶体、TCXO 数据手册；固件 CCFG |
| 11 电源 | VDDS 范围；VDDS_DCDC、DCDC_SW 的接法是否与所选模式一致；大容量电容靠近哪个引脚 | 原理图；`inspectNet`；`inspectBoard` |
| 12 调试 | 有没有引出 VDDS、GND、RESET、TCK、TMS；有没有 50 Ω 传导测试点；晶体引脚上有没有测试点 | 原理图；`inspectNet` |

## 算 32.768 kHz 晶体的负载电容

用户问“32k 晶体配多大电容”时按检查表第 6 节的公式 2 计算：

```text
CL = (C1 × C2) / (C1 + C2) + Cparasitic
C1 = C2 = C 时：CL = C / 2 + Cparasitic，即 C = 2 × (CL − Cparasitic)
```

- `CL`：晶体数据手册给的负载电容。
- `Cparasitic`：走线和焊盘的寄生电容。**原文未给数值**，由工程师估计或实测，回答时写明用的是哪个假设。

高频晶体多数情况用芯片内部的电容阵列，不按这个公式配外部电容。阵列默认值和偏移对照见检查表的 C8 和表 6-1。最终取值要靠测载波频偏来确认。

## 出处

TI SWRA640H《CC13xx/CC26xx Hardware Configuration and PCB Design Considerations》，December 2018，Revised May 2024，官方 PDF 的 SHA-256 为 `a2fcd2c4cb2074ea4e6eaac63f14c53d50b107d4fa2b2d0e60cfb452837ee6f6`。[原文 PDF](https://www.ti.com/lit/an/swra640h/swra640h.pdf)

用 `cc13xx-cc26xx-rf` 限定 [知识库](../../../../knowledge/README.md) 的检索范围。用 `kb_search`、`kb_show` 核引文、页码和哈希。
