# TinyFPGA-BX 缓存符号恢复与 LCEDA 电气网表

将同一修订的原图经 KiCad 10.0.8 恢复符号后，LCEDA Pro 4.1.128 能读到原图的 **44 个器件与全部 224 个引脚**。逐组核对上游 70 个电气连通域，KiCad 保存后的网表匹配 **70/70**，LCEDA 冷重开后的页网表匹配 **59/70**。其中一处是供电地真实拆网，另外十处都是原图单脚在 LCEDA 网表中没有网名。[上游逐脚基线](../upstream-v1.json) · [第一次 LCEDA 导入与重开](upgraded-sheet.json) · [独立重开的原始页网表](native-netlist.json.gz)

| 阶段 | 器件及引脚 | 与上游端点集合相同的组 | 网名字符串与上游逐脚相同 |
| --- | --- | --- | --- |
| 旧 `.sch` 直接导入 LCEDA | 0 件、0 脚 | 0/70 | 0/224 |
| KiCad 重映射、恢复、保存后，CLI 从新文件导出 | 44 件、224 脚 | 70/70 | 196/224 |
| 升级后单个 `.kicad_sch` 经 LCEDA 转换并重开 | 44 件、224 脚 | 59/70 | 192/224 |

KiCad 导出中 28 个脚的自动网名发生变化，各自所在连通域仍与源图相等。LCEDA 页 `30968987fbc1647d` 的 61 个非空网中有 59 个端点集合与原图相等。两边的 LED 都包含 D2.2、J5.3 和 U1.B3。本次单页导入生成的原生工程有一个 Board 和一张电气原理图，没有 PCB。将升级页、升级工程文件、恢复库、符号库表及原始 PCB 一起作为 ZIP 传入同一 SDK，返回空结果，输出目录无文件。[KiCad 原始 XML 网表](kicad-netlist.xml.gz) · [升级工程 ZIP](project-input.zip) · [整工程调用回执](upgraded-zip.json)

### GND 与十个单脚

原网表的 35 个 GND 脚经 LCEDA 导入后，31 个仍在 GND。C1.2、C2.2、C3.2、C4.2 另成一组 `$1N66`。这四个脚在旧图中的坐标依次为 (900,4950)、(2800,4950)、(4200,4900)、(2300,4950) mil。原图对水平线与两根接地引线的相交处各有一条显式 `Connection`，升级图也保留了这两个 `junction`。在宿主活动页的源数据中，可以在同一位置回读到端接的线段及各自所属的 WIRE。[原文件第 460 行](https://github.com/tinyfpga/TinyFPGA-BX/blob/27c97a36958cb65ee7529a5410650d07b9a1a3d2/board/TinyFPGA-BX.sch#L460) · [第 531 行](https://github.com/tinyfpga/TinyFPGA-BX/blob/27c97a36958cb65ee7529a5410650d07b9a1a3d2/board/TinyFPGA-BX.sch#L531) · [实际活动页源记录](native-schematic-page.txt.gz)

| 上游交点，mil | KiCad 10 的 junction，mm | LCEDA 活动页源坐标 | 到达该坐标的原生 LINE 与 WIRE |
| --- | --- | --- | --- |
| 1600, 5150 | 40.64, 130.81 | 160, 515 | line184、line185 属于 ie1385，line232、line233 属于 ie1444 |
| 3500, 5150 | 88.9, 130.81 | 350, 515 | line183、line184 属于 ie1385，line155、line156 属于 ie1360 |

升级图的一根水平线经过两个交点。在宿主中，水平线属于 ie1385，两条竖线分别属于 ie1444 和 ie1360。表中坐标采用 `getDocumentSource` 的活动页约定。浮点端点按每轴小于 0.0000001 页坐标单位配准。实际电气差异取自页网表，导入器内部为何如此分组仍待定位。

J3.4、U1.C3、U1.C4、U1.C5、U1.D3、U1.D7、U1.E7、U1.F3、U1.G5、U4.4 在上游分别形成十个单脚组。原图在这些位置没有显式 No Connect 标记。KiCad 10 为各脚生成独立的 `unconnected-(...)` 名称，LCEDA 为这十个不同端点分别返回空字符串。复算器逐脚列出三个阶段的原值。[单脚及连通域复算](../../../review_rescued_tinyfpga.py)

后续在临时副本的两个既有交点分段，原来三条直线变为七段。KiCad 导出的 224 条端点及网名逐行不变；LCEDA 显式保存及冷重开后，35 个原 GND 脚全部回归同一组。十个孤脚仍分别为空，完整匹配数为 60/70。[分段处理、几何校核与工程回执](split-junctions/README.md)

### 复算与再次导入

```powershell
python evaluation/review_rescued_tinyfpga.py
python -m unittest discover -s evaluation -p test_rescued_tinyfpga.py
python evaluation/review_rescued_tinyfpga.py --reimport "$env:TEMP/tinyfpga-rescued-new-run"
```

前两条使用已归档的原图基线、升级图、KiCad XML，以及从原生工程另一次冷重开读取的图页和网表。第三条在已启用本地离线导入的 4.1.128 客户端上建立新的临时工程和隐藏会话，分别导入测试过的单个原图和 ZIP。结果目录必须是新目录。单页 JSON 中 `/projects/0/pages/0/electrical` 可交给 [review-imported-netlist](../../../../.agents/skills/review-imported-netlist/SKILL.md) 与上游逐脚表独立比较。

用第三条命令从头导入的第二个独立工程，其本地工程 ID 与初次不同。图页绘图摘要、全部 224 行位号/脚号/网名、连接组比较及 ZIP 空返回均与初次一致。[独立导入回执](independent-import.json.gz)

### 从原件重做格式升级

1. 复制固定修订的 `board/` 到空目录，保留 `.pro`、`.sch`、同名缓存库、rescue 库及项目的本地符号库。本次在 WSL Ubuntu 24.04 临时目录解包 KiCad 官方 PPA 的 `10.0.8~ubuntu24.04.1`，在私有 Xvfb 中操作 Eeschema，使用独立空的全局库表。[原件目录](https://github.com/tinyfpga/TinyFPGA-BX/tree/27c97a36958cb65ee7529a5410650d07b9a1a3d2/board) · [软件包版本、摘要和 CLI 对照](kicad-cli.json)
2. 用 Eeschema 打开 `TinyFPGA-BX.sch`。在旧全局库缺失提示后选择 **Remap Symbols**。在 **Project Rescue Helper** 中接受从原工程缓存找出的符号，点击 **Rescue Symbols**。本次完成映射时显示 0 个错误、0 个警告。关闭映射窗口，保存，得到包含符号定义的 `.kicad_sch`。直接对旧图运行 `kicad-cli sch upgrade` 在第一行期待左括号，退出 2；直接对旧图导出 XML 虽退出 0，内容为 0 件、0 网、0 脚。
3. 用 `kicad-cli sch export netlist --format kicadxml -o netlist.xml TinyFPGA-BX.kicad_sch` 在新保存的原图上导出。重做升级时工具可能分配新 UUID，请按具体器件、脚号和整组端点核对。可直接取已冻结的可编辑升级页复验下游导入。[升级页](TinyFPGA-BX.kicad_sch)

**来源与修改记录（2026-12-10）**　TinyFPGA-BX 原设计归原作者所有。ChatElectra 将 `27c97a36958cb65ee7529a5410650d07b9a1a3d2` 的文档在工程副本中经 KiCad 重映射、恢复符号、保存为新格式，另行导出 LCEDA 页和网表作为评测材料。ZIP 内 PCB 与上游 SHA-256 相同。源硬件文档及这些衍生设计文档按 CERN-OHL-1.2 提供。[上游许可](LICENSE.upstream) · [文档发布位置](https://github.com/MRNOBODY-ZST/ChatElectra/tree/main/evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue)
