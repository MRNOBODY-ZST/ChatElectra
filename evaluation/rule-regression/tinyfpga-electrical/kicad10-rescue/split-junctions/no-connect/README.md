# TinyFPGA-BX 的十个未标记孤脚与一个 No-Connect 对照

固定上游设计中有 16 个仅含一个逻辑脚的组。其中 6 组带线和网名，另外 10 个脚在图页上各自独立，所在位置均没有线、标签或显式 No Connect。KiCad 10.0.8 给这十个脚分配不同的 `unconnected-(...)` 自动名。LCEDA Pro 4.1.128 的原生网表保留了每个脚的身份，网名逐脚为空。宿主引脚属性和 DRC 可以进一步区分其状态。[上游连通组和几何](../../../upstream-v1.json) · [分段版 KiCad XML 导出](../kicad-netlist.xml.gz) · [本次源端与宿主逐脚对照](report.json)

| 引脚 | 上游符号脚名 | KiCad 引脚电气类型 | 分段版直接导入后的 NoConnected | CHECKFLOATPIN 成员 |
| --- | --- | --- | --- | --- |
| J3.4 | ID | passive | false | 是 |
| U1.C3、D3、F3 | IOL_7B、IOL_13B_GBIN7、IOL_22B | bidirectional | 均为 false | 逐脚列出 |
| U1.D7、E7 | IOR_117、IOR_118 | bidirectional | 均为 false | 逐脚列出 |
| U1.C4、C5 | IOT_198_GBIN0、IOT_197_GBIN1 | bidirectional | 均为 false | 逐脚列出 |
| U1.G5 | IOB_103_CBSEL0 | bidirectional | false | 是 |
| U4.4 | NC | bidirectional | false | 是 |

J3 的 USB_OTG 符号在旧缓存中将 ID 脚定义为 `P`，U4 的 MIC5365-1.2YC5-TR 符号将名为 NC 的 4 脚定义为 `B`。从旧图的位号引用、缓存库定义、归档的恢复符号库和 KiCad 10 XML 都可追踪引脚。这些记录只说明该版设计文件如何表达连接。器件数据手册中的物理引脚使用要求、设计者是否有意悬空，需要分别查证。[上游 J3 和 U4 的引用](https://github.com/tinyfpga/TinyFPGA-BX/blob/27c97a36958cb65ee7529a5410650d07b9a1a3d2/board/TinyFPGA-BX.sch#L368-L397) · [U4 原始符号](https://github.com/tinyfpga/TinyFPGA-BX/blob/27c97a36958cb65ee7529a5410650d07b9a1a3d2/board/TinyFPGA-BX-cache.lib#L312-L324) · [J3 和 FPGA 原始符号](https://github.com/tinyfpga/TinyFPGA-BX/blob/27c97a36958cb65ee7529a5410650d07b9a1a3d2/board/TinyFPGA-BX-cache.lib#L411-L529)

## 临时工程里的单脚对照

将同一份已分段的 KiCad 页独立导入两个临时原生工程。第一个只读。第二个也先读原态，再按项目、原理图、页和 pinId 绑定到 J3.4，以官方 `sch_SourcePin.setNoConnect` 置为 true。每次读取都用 `sch_SourcePrimitiveComponent.get` 的引脚身份核对画布 `getAllPins()`，另取 JLCEDA 原文、原生页源记录和详细 DRC。等待画布一致、保存且确认落盘队列清空后，从同一路径用新的隐藏会话冷重开。

| 读数 | 原态 | J3.4 加标并保存 | 冷重开 |
| --- | ---: | ---: | ---: |
| J3.4 的 getState_NoConnected() | false | true | true |
| CHECKFLOATPIN 内列出的引脚 | 10 | 9 | 9 |
| CHECKFLOATPIN 规则记录数 | 1 | 1 | 1 |
| J3.4 的导出网名 | 空字符串 | 空字符串 | 空字符串 |
| JLCEDA 导出的逻辑脚 | 224 | 224 | 224 |

前后完整网表原文字节相同。唯一新增的图元内容是归属 J3.4 的 `ATTR`，其 `parentId=ie588-ie27`、`key=NO_CONNECT`、`value=yes`。其余图元内容相同，文档头会更新保存版本与客户端元数据。唯一退出浮脚诊断的是 J3.4。另有 51 条 MISSFOOTPRINT 和 6 条 SHOWDANDLING，与直接导入基线逐条吻合。正式分段版保留原来的十个未标记脚。[只读基线](baseline-before.json.gz) · [独立对照写前](control-before.json.gz) · [保存后](control-after.json.gz) · [冷重开](control-cold.json.gz)

从仓库根运行下面的命令。第一条直接复算归档原文，包括所有 224 个端点与分段版基准逐脚一致，以及页记录仅多一个属性。第二条要求本机有嘉立创专业版 CLI，与上述实验一样只向独立新导入的对照工程写一个标记。输出路径须为新目录。

```powershell
python -m unittest discover -s evaluation -p test_tinyfpga_nc_pins.py
python evaluation/probe_tinyfpga_nc_pins.py --out ./tinyfpga-nc-new-run
```

**来源与修改记录（2026-12-10）**　ChatElectra 基于 TinyFPGA-BX 的既有分段衍生页，在单独测试工程中追加 J3.4 的 No-Connect，生成以上软件对照材料。衍生设计文档沿用 CERN-OHL-1.2。[原工作和修改记录](../README.md) · [上游许可证](../../LICENSE.upstream) · [文档发布位置](https://github.com/MRNOBODY-ZST/ChatElectra/tree/main/evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/split-junctions/no-connect)
