---
name: review-ultrascale-pcb
description: 按 AMD UG583 只读核 UltraScale、UltraScale+ 与 Zynq UltraScale+ 的配电、RFSoC、PS 接口、MIPI、SelectIO 和移植。存储器另审。
---

# 审查 UltraScale / UltraScale+ / Zynq UltraScale+ 的 PCB 设计

核 FPGA、MPSoC 或 RFSoC 完整料号、封装、速度等级、EV/DR 功能和已启用接口。按下列主题只读相关章节。存储器见[专册](../review-ultrascale-memory/SKILL.md)，扇出查 [UG1099](../review-bga-fanout/SKILL.md)，[Versal](../review-versal-pcb/SKILL.md) 不适用 UG583。

## 按功能取证

- [第 1 章配电](references/ug583-pds.md) 按器件与封装查电容，分清每颗器件与每个 bank。另计调节器和收发器电容。少于推荐量查利用率及 PDN 仿真。核 VCCAUX/VCCAUX_IO 共平面、VCC_PSDDR_PLL 滤波、VCU 独立供电及 MPSoC 合轨用例。最大 VCCINT 电流核 XPE 与表的 100°C、10 年条件，电压与时序查器件手册。
- [第 3 章 RFSoC](references/ug583-rfsoc.md) 按 ADC/DAC 通道核模拟地、balun、差分与时钟换层的地孔。H 要叠层，表 3-7 隔离度要 S 参数。缝合间距和损耗有冲突时列页码。
- [第 4 章 PS 接口](references/ug583-ps-interfaces.md) 用本板分层时延加 Vivado 封装延时。不可把 eMMC 偏差套到 SD/SDIO，NAND 模式 5 有意偏移。PS-GTR 核协议，USB 3.0 的 90 Ω ±15 Ω、PCIe 耦合电容和电源噪声单查。GTH/GTY 查 UG576/578。
- [第 5–12 章](references/ug583-other.md) 按条件查 MIPI 超过 4 英寸的 CTLE、第 10 章 SelectIO 拓扑与端接、高速过渡。多器件移植才核第 6–9 章，VCCINT_IO 要区分 FPGA、MPSoC、-2L/-1L。

在线核 session、PCB UUID，按[取证表](references/evidence.md)逐项报轨或网、实测、出处及满足／不满足／证据不足／不适用。建议、典型尺寸、仿真缺口另报。注明范围及中文 UG583 v1.19，表 1-16/18/20 计数冲突和签核数值查最新英文版。
