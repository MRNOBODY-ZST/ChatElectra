# 真实配对工程的 LED 断口修复

在固定的 TinyFPGA-BX PCB 中遮盖 LED 网一段既有铜，配上经符号恢复和接地结点分段的同版原理图。用嘉立创 EDA Pro 4.1.128 与工作台 `preview_routes → apply_route_copy` 修复，范围选 `board-with-schematic`。遮盖源唯一的 LED 飞线连接 `ie1063` 与 `ie1067`。预览只接收从这条飞线生成的 mil 矩形、层 1、网络、PCB 和会话。原版配对工程在写入结束后另开，用作对照。[可编辑原版工程](../README.md) · [预览、写入和独立工作台进程读到的持久回执](workbench.json)

| 保存后分别冷重开的对象 | 原理图共同器件 UID / 逻辑脚 / PCB 物理焊盘 | 原生 PCB 检查记录 | 全板飞线 / LED 飞线 | PCB DRC |
| --- | --- | ---: | --- | ---: |
| 未遮盖的原版 | 44 / 224 / 231 | 1721 | 2 / 0 | 19 |
| 遮盖源，写入前 | 44 / 224 / 231 | 1720 | 3 / 1 | 21 |
| 遮盖源，写入后 | 44 / 224 / 231 | 1720 | 3 / 1 | 21 |
| 已保存的 Board 副本 | 44 / 224 / 231 | 1721 | 2 / 0 | 19 |

副本新加一段顶层直铜 `390ad73dd59452fb`。从 (5912.5341, −4304.1844) 到 (5912.5341, −4194.8918) mil，实测宽 3.937 mil、长 109.2926 mil。与原版被遮盖段相比，最大单轴坐标差 0.000029922 mil，宽度差 0.000007875 mil。遮盖源其余 1720 条记录中每个图元 ID、内容摘要均保留，四个对象的规则摘要相符。[新增铜与端点差值](review.json)

副本 PCB DRC 仅消除两条分别指向原断线端 `ie1063`、`ie1067` 的 `No Connection / Common`，新增 0 项。其余 19 项与未遮盖原版逐条吻合，包括一条 `Netlist Error / Import Changes`。两根 +3V3 飞线均保留。源与副本 PCB、原理图和页的 UUID 分别独立。四张实测页的 1816 个绘图记录摘要相同，原理图各有 51 条 MISSFOOTPRINT、6 条 SHOWDANDLING 和一组 CHECKFLOATPIN；将本次活动页 UUID 映射后，所有 DRC 对象和规则逐项相同。对照原版，两侧 JLCEDA 网表中逐件 UID、位号、逐脚网名相同，重复物理焊盘的归网及数量与固定上游一致。七组宿主自动网名和十个原理图留空孤脚的跨端差异见[配对原版复核](../README.md)。

四份压缩文件均含当前 PCB/Board/页层次、物理焊盘列表、原理图及 PCB 的两份 JLCEDA 网表原文、两侧原生 DRC、全板飞线、铜线和记录摘要。此次可复现结果只覆盖该 LED 断口。[原版读回](original.json.gz) · [写前源板](before.json.gz) · [写后源板](source.json.gz) · [写后副本](copy.json.gz)

## 在 EDA 前台重复演示

从仓库根目录运行以下命令。它在一个新目录写入可长期保存、直接打开的原生工程，输出 JSON 中的 `projectPath` 是入口。每次需要完整重放时换一个新目录。

```powershell
python -B evaluation/probe_tinyfpga_electrical_route.py --export-masked-project ./tinyfpga-led-demo
```

在嘉立创 EDA 专业版打开 `tinyfpga-led-demo/TinyFPGA-BX/TinyFPGA-BX.eprj3`，选择唯一的 Board `TinyFPGA-BX_1` 下的 PCB。导出命令只在本地解包、校验和写文件。固定版原生配对 ZIP 及输出 PCB 均核验 SHA-256，PCB 仅移除顶层 LED 记录 `ie1066`，源板的 803 条 LINE 剩 802 条，其中 LED 为 13 条。原理图、工程树、嵌入封装及其他 PCB 记录保留。输出文件的 802 条走线均与已冷开真机遮盖基线按网、层、宽度与端点匹配；该基线中 LED 有 1 条飞线，另有 2 条 +3V3 飞线。随后在新路径的可见 LCEDA Pro 4.1.128 窗口从起始页打开这份导出，已安装的 0.6.1 插件实际读回 45 个器件、70 个网、802 条走线、77 个过孔。全板有 2 条 +3V3 飞线和 1 条 LED 飞线，完整 PCB DRC 为 21 项。[本次独立可见窗口回执](exported-visible.json)[基线原文](before.json.gz)

## 复算及现场回归

```powershell
python -B evaluation/review_tinyfpga_electrical_route.py
python -B -m unittest discover -s evaluation -p test_tinyfpga_electrical_route.py
python -B evaluation/probe_tinyfpga_electrical_route.py --out ./tinyfpga-real-led-new
```

前两条在离线环境运行。最后一条需要本机 LCEDA Pro 和工作台插件，在独立临时工程完成导入、单网预览、副本写入和四次冷读，输出路径须为新目录。导出原文及衍生设计文档沿用 TinyFPGA-BX 的 CERN-OHL-1.2。本次修改于 2026-12-10 在原工程派生副本补回一个 LED 线段。[上游作者及设计修订](https://github.com/tinyfpga/TinyFPGA-BX/tree/27c97a36958cb65ee7529a5410650d07b9a1a3d2/board) · [原许可证](../../LICENSE.upstream) · [文档发布位置](https://github.com/MRNOBODY-ZST/ChatElectra/tree/main/evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/led-route)
