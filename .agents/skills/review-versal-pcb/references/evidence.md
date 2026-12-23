# Versal 自适应 SoC 的 PCB 设计 · 取证与出处

| 检查表部分 | 需要的证据 | 来源 |
|---|---|---|
| 配电：电源轨、未用 bank、VID（表 1、表 2） | 每个 VCCO、VCC 管脚接哪条轨，电压多少；稳压器型号 | 原理图、BOM、数据手册 |
| 配电：去耦数量与位置 | 各电源轨上电容的位号、容值、封装、坐标 | BOM；`inspectBoard` 的器件位置；数量基准来自 PDM |
| 配电：平面电阻、平面颈缩 | 电源层在 BGA 区域的铺铜形状、过孔反焊盘；铜厚 | `inspectRegion` 逐层取铺铜；铜厚来自叠层表 |
| 配电：感测线 | 感测网的线段、所在层、0 Ω 电阻位置、落在哪颗球 | `inspectNet`、`inspectBoard` |
| 存储器通用准则 G2–G10、G14–G16、G24 | 每个网的线段所在层、过孔坐标；参考层的挖空和分割；信号过孔 50 mil 内的地过孔；300 mil 内的 0.1 µF | `inspectNet` 沿 `cursor` 取完；`inspectRegion` 取参考层和过孔 |
| 存储器物理规则表（表 8、13、18、24、27、31） | 每个网的 PCB 长度、过孔数、用到的层；相邻走线间距；阻抗 | `inspectNet`；`inspectRegion`；`inspectNetRules` 读线宽和间距规则；阻抗要叠层加场求解 |
| 存储器偏差表（表 10、14、20、21、25、28、29、32、33） | 每个网的板上延时加封装延迟 | EDA 等长报告或 `inspectNet` 分段长度；Vivado CSV |
| 存储器端接（表 7、11、15、22、26、30） | 端接电阻阻值、接到哪条轨、在链上的位置 | 原理图；`inspectNet` 确认位置 |
| PMC 专用管脚、MIO 接口 | 上拉、下拉、串联电阻；各信号对时钟的线长差；RTC 走线长度 | 原理图；`inspectNet` |
| MIPI、UFS、USB（表 34–39） | 走线是否全在内层、间距与线宽之比、对内长度差、过孔数、地过孔 | `inspectNet`、`inspectRegion`；阻抗和插入损耗要叠层与仿真 |
| 封装移植 | SoC 周围器件到较大封装外框的间隙；保留感测管脚是否悬空 | `inspectBoard`、`inspectRegion`、`inspectNet`；兼容关系查 AM013 |
| 版面截图 | 存储器区域、端接排、SoC 下方过孔 | `capture_board_view` |

## 出处

AMD UG863 (v1.12)，2026 年 6 月 16 日，《Versal 自适应 SoC PCB 设计用户指南》简体中文版，共 127 页，官方 PDF 的 SHA-256 为 `ebb7b528662fc3f23e9a99c7765cd11117fadc04915599d5b3d503e0217d8b41`。中文版是译本，与英文版冲突时以英文版为准。[原文](https://docs.amd.com/r/zh-CN/ug863-versal-pcb-design)

用 `versal-pcb` 限定 [知识库](../../../../knowledge/README.md) 的检索范围。用 `kb_search`、`kb_show` 核引文、页码和哈希。
