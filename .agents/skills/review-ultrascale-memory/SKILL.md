---
name: review-ultrascale-memory
description: 按 AMD UG583 第 2 章和附录 A 只读审查 UltraScale、UltraScale+、Zynq UltraScale+ MPSoC 的 DDR、LPDDR、RLDRAM 与 QDR 布局。
---

# 审查 UltraScale / UltraScale+ / Zynq UltraScale+ 的存储器接口布局

仅限上述器件。用完整料号、封装、速度等级、内存数量和实际引脚映射选表。区分 PS/PL、数据率和拓扑。先读[基准叠层和通则](references/ug583-memory-general.md)，再选分册。PS 不支持多 DIMM 或蛤壳。

查 DDR 实板走线时按[逐字节和逐负载路径](../review-highspeed-layout/references/ddr-checks.md)定位几何代价，限值和报告口径仍用本平台资料。

| 接口 | 按这些条件选表 |
|---|---|
| 颗粒直贴 | [DDR4](references/ug583-ddr4.md) 分飞越式、蛤壳，表 2-9–18。[DDR3/3L](references/ug583-ddr3.md) 查表 2-19–25 |
| [DDR3/4 DIMM](references/ug583-dimm.md) | 按插槽数及 UDIMM、RDIMM、SODIMM、LRDIMM 查表 2-26–35 |
| [LPDDR](references/ug583-lpddr.md) | LPDDR4 仅 PS，区分 ECC、SDP/DDP。LPDDR3 分 x32/x64 |
| [RLDRAM 3、QDR II+/IV 与附录 A](references/ug583-other-memory.md) | 仅 PL，分别核时钟与地址拓扑。只对附录列明的器件、参数和速率放宽 |

## 逐段核时延

- 用 Vivado 的 FPGA/MPSoC 封装飞行时间（最小与最大取中点）核总长和偏差，按指南排除存储器侧封装。LPDDR3 仅明确计入封装布线，单列口径。无封装数据时相关项缺证据。
- “X 到 Y”保留符号，单值看组内极差。数据对 DQS 取差分对中点，地址对 CK 逐器件核。CK 对 DQS 的颗粒直贴首尾、DIMM 到连接器和 LPDDR4 窗口分别查对应表。用本板传播速度和 ps 列，mil 列按 169.5 ps/in 换算，仅供参考。
- 阻抗查实板叠层和场求解，勿照搬表 2-1 线宽。L0 双值、印刷冲突保留两种口径，签核前核最新英文版。最大速率下的违例列出差值与系统级通道仿真缺口。

绑定 session 和 PCB UUID，按[证据表](references/evidence.md)记录每网、层、端点、来源及限值，分满足／不满足／证据不足／不适用，建议另列。注明依据 UG583 中文 v1.19，勿套用 [TI AM64x](../review-am64x-ddr-layout/SKILL.md) 或 [Versal](../review-versal-pcb/SKILL.md)。
