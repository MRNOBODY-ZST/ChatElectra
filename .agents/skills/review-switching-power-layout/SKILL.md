---
name: review-switching-power-layout
description: 按 TI SNVA021C 和 Infineon 2EDN/1EDN、XDPS2201E 原厂资料只读审查开关电源布局，定位热回路、开关节点、反馈、接地和栅极驱动。
---

# 审查开关电源功率级的布局

先按[原厂示例复现](../pcb-routing-style/references/example-layout.md)只读比对确切型号的示例电路、BOM、正反面和各铜层。把图号、对应实物和差异列在通用拓扑检查之前。查不到原图的项目标未核实。

旁路分工、换层或地岛存疑时，按[入口与局部供回程](../design-power-supply/references/return-paths.md)分开复核。

若需新设计、重选、缩小器件或查 WEBENCH，请先用[电源设计](../design-power-supply/SKILL.md)。复核铜区与重复导线时查[实填铜检查](../pcb-routing-style/references/layout-decisions.md)。

## 按拓扑和料号选检查表

| 检查表 | 原文 | 适用对象 | 知识库范围 |
|---|---|---|---|
| [references/snva021c.md](references/snva021c.md)（S 条目） | TI SNVA021C，AN-1149 | 任何电感式开关电源的通用准则：Buck、Boost、Flyback、反相 Buck/Boost、SEPIC | `switching-power-layout` |
| [references/infineon-gate-driver.md](references/infineon-gate-driver.md)（G 条目） | Infineon AN_1801_PL52_1801_132230 | Infineon EiceDRIVER 2EDN/1EDN 系列栅极驱动器，文中料号是 2EDN7524F 和 1EDI20N12AF | `mosfet-gate-driver` |
| [references/xdps2201e.md](references/xdps2201e.md)（X 条目） | Infineon PCB Layout Rules - XDPS2201E | **只针对 XDPS2201E 控制器**，器件专用 | `xdps2201e` |

从原理图确认功率级、反馈、补偿和驱动，区分集成开关与外置 MOSFET。核输入范围、输出电压与电流、开关频率、磁芯、MOSFET Ciss、器件值和封装。按任务范围审查，缺参数只标记受影响条目。G、X 的数值和脚位不跨系列套用。

## 先沿实际引脚找回路

按各开关状态追踪电流，取切换时发生突变的部分。下面的热回路辨认是电路分析，SNVA021C 第 2 页给出两种功率状态，图 2–4 是 LM2585S-12 Boost 布局。

- Buck 高边导通时输入陶瓷电容经高边、SW、电感、输出端回地。关断时经低边或续流二极管接入 SW，续流沿电感、输出端回地。高 di/dt 环为**输入陶瓷电容、高边、低边或二极管和回到输入电容的地铜**。集成同步 Buck 在板上跟踪电容到 VIN 和 PGND 的铜与过孔。电感及输出电容在两态共用路径，单独查高 dv/dt 的 SW 铜面积与反馈间距。
- Boost 查输出侧开关、二极管及输出电容，Flyback 分原副边。XDPS2201E 对照第 6 页 L1–L3、栅极驱动和 VCC 整流回路。
- 驱动器从旁路电容经输出、栅阻、栅极和源极回电容地端，核 G7、G9、G16 对应路径。

## 依据与适用边界

绑定 session、PCB UUID，`inspectBoard` 核位姿，`inspectNetRules` 查实际约束，`inspectNet` 与 `inspectRegion` 按层翻完，坐标 mil。按[逐项取证表和文献索引](references/evidence.md)记录回路位号、网、坐标、层、长度、线宽、过孔及外接矩形。`capture_board_view` 仅作辅助。叠层另取板厂资料。

- **S**　反馈避噪 S5 优先于缩短 S6。S16 的 15 mil/A、S21 的 200 mA/过孔仅为经验值，铺铜另量实际有效截面。不能据此断言温升合格。
- **G**　G11 的 20 倍旁路对应 5% VDD 纹波，须核实际纹波目标和 Ciss。输入 RC、VCC 串阻与磁珠可选，G18 关注长且屏蔽不佳的 PWM。栅阻取值和摆位无正文规则。G16–G21 对应原文第 9 页，知识卡原句不全，引用时另核 PDF。
- **X**　VS 按最低开关频率核 X35。X38 的 ZCD 与 FB、CS 滤波策略不同。高边驱动域重叠需并列 X15 与 X57 示例例外。X25、X43、X48 按实际地支路和星点核查，网同名不能证明满足。

按条目列资料版本、页码、要求或建议、实测及结论（满足、不满足、证据不足、不适用）。定性建议无明确反例时只报实测，注明原文未给阈值。用 [kb_search 与 kb_show](../lookup-pcb-knowledge/SKILL.md)核适用范围。几何不能推出回路电感、振铃、稳定性、安规、热或 EMI 性能，列出需另行分析或实测的事项。
