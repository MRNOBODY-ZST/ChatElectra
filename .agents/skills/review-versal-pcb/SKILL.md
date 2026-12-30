---
name: review-versal-pcb
description: 按 AMD UG863 只读审查 Versal 自适应 SoC 的电源、存储器、MIO、MIPI、MMI、封装移植及材料损耗。
---

# 审查 Versal 自适应 SoC 的 PCB 设计

仅限 Versal。确认完整料号、封装、代际、SSI 和启用接口。不要借用 [UltraScale](../review-ultrascale-memory/SKILL.md) 或 [AM64x](../review-am64x-ddr-layout/SKILL.md) 的偏差和阻抗口径。BGA 逃线查 [UG1099](../review-bga-fanout/SKILL.md)，GTY/GTYP/GTM 查 AM002。

查 DDR 实板走线时按[逐字节和逐负载路径](../review-highspeed-layout/references/ddr-checks.md)定位几何代价，限值和报告口径仍用本平台资料。

## 选择适用分册

- [供电与未用 bank](references/ug863-pds.md) 用 PDM 核电容清单、合轨、电流和时序，缺导出不猜数量。核器件手册、XTP546 及 SSI 的 REF_CLK、GT_RCAL。
- [存储器通则及 DDR4、LPDDR4/4x、RLDRAM3、QDR-IV、HBM2e](references/ug863-memory.md) 先定组件或 DIMM、rank、颗数、蛤壳或管脚高效型。DDR4 板厚同时列正文 131 mil 和表 19 分档。板上 VTT 端接只核 DDR4 组件。
- [DDR5、LPDDR5/5x](references/ug863-ddr5.md) 中 LPDDR5/5x 盲孔或背钻为要求，DDR5 和 LPDDR4/4x 为建议，DDR4 未提。核钻孔与背钻表。
- [PMC、MIO、MIPI、MMI](references/ug863-interfaces.md) 查第二代 AI Edge/Prime 的 MMI USB 和 UFS 条件。片上端接看 AM010，启动看 AM011。建立与保持用数据手册参数。
- [移植与材料](references/ug863-migration-materials.md) 用目标器件和 AM013 核封装。附录 A 典型损耗不能证明奈奎斯特频率下的插损。

## 逐路径核偏差

存储器与 MIPI 按本板 Dk 和分层长度换 ps，加 Vivado 每引脚封装延时的最小、最大中点。其他接口未写明是否含封装时保留疑问。逐器件核时钟到 DQS 窗口。DDR4 组件地址比 CK 短 34–50 ps，勿抹去符号。LPDDR5 数据到 RDQS 为 0 至 +80 ps，到 WCK 才是 ±50 ps。H 取最近地层距离，注明间距基准，单独查器件下方例外及场求解。

在线核 session、PCB UUID，按[取证表](references/evidence.md)列器件、网段、单位、超差与表号，分满足／不满足／证据不足／不适用。建议与硬限分列，超限另核系统级通道仿真。标明 UG863 中文 v1.12，歧义查英文原文。
