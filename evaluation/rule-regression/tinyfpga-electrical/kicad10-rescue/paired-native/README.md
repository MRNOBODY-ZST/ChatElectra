# TinyFPGA-BX 可编辑的嘉立创原理图与 PCB 配对工程

解压工程，在嘉立创 EDA 专业版打开 `TinyFPGA-BX/TinyFPGA-BX.eprj3`。进入 Board `TinyFPGA-BX_1` 即可看到同一设计的原理图和 PCB。工程来自固定修订的真实设计，板上有 45 个封装，原理图导出有 44 个器件。44 个共同位号的原理图网表键、原理图 Unique ID、PCB Unique ID 全部逐项相等。额外的 PCB 封装 `REF***` 是上游已有的 OSHW 丝印标志，含 0 个焊盘。[下载可编辑工程](TinyFPGA-BX-LCEDA.zip) · [原生器件身份与完整逐网结果](report.json)

## 通过官方 API 挂接

1. 在独立的离线本地目录调用 `sys_FileManager.importProjectByProjectFile` 导入已恢复符号、在两个 GND 结点分段的 KiCad 页。回读所得工程只有带一页的原理图，位号和电气来自原图。[分段源与原图对照](../split-junctions/README.md)
2. 在这个工程内，对上游原始 `TinyFPGA-BX.kicad_pcb` 使用同一导入 API，类型选 `KiCad`、保存目标设为 `{operation:"Existing Project", existingProjectUuid:既有工程UUID}`。导入成功后 PCB 归属该工程，但尚未列入原理图所在的 Board。
3. 用 `dmt_Board.createBoard(原理图实体UUID, PCB UUID)` 关联现有文档。宿主生成一个新 Board 名，两份文档的 UUID 保留。分别激活、检查归属、读取 DRC 并显式保存。关会话后从同一路径冷重开。再打包、解压到另一目录、用新会话重开，工程路径对应的项目 UUID 改变，Board 关系与三份文档 UUID 保留。[复现脚本](../../../../probe_tinyfpga_native_pair.py) · [保存后冷重开](cold-readback.json.gz) · [解包到新路径后的读取](portable-readback.json.gz)

归档里的原理图实体为 `240b9c508235f5e1`、页为 `30968987fbc1647d`、PCB 为 `9a1a58e3baa3917f`。每次从 KiCad 重新导入时须使用当次 SDK 返回的 UUID。ZIP 中设计页、配置和 PCB 文件保持宿主保存的原始字节，工程索引的本机账户字段换成夹具身份。上游与修改记录、许可证随包分发。

## 电气对照

| 检查项 | 解包后从 EDA 读取的结果 |
| --- | --- |
| PCB 与固定上游物理焊盘表 | 231 个焊盘的位号、脚号、网名及重复次数全部相符，覆盖 224 个逻辑端点、70 组网络 |
| 原理图与 PCB 共同逻辑端点 | 224/224，逐脚身份相符 |
| 网名及全部成员相符 | 53 组，196 脚，包括 35 个 GND 脚 |
| 全部成员相符、自动网名不同 | 7 组，18 脚 |
| 原理图网名为空、PCB 有单脚自动名 | 10 个相互独立的脚 |
| 原理图中的封装属性 | 44 件的 `Footprint` 字段均为空 |

例如 PCB 上 `Net-(C6-Pad2)` 和原理图上的 `$1N122` 均含 C6.2、C7.2、R4.1、U1.J7 四脚。十个单脚可从 PCB 网名逐个定位到原理图中的 J3.4、U1.C3、C4、C5、D3、D7、E7、F3、G5 和 U4.4。上游焊盘重复也有实际用途，例如 J3 的 6 号焊盘占六个物理位置，六个都属于 GND。[全部网络及成员](report.json) · [孤脚属性和浮脚名单的独立对照](../split-junctions/no-connect/README.md)

每次读回都含两份独立 JLCEDA 2.0.0 导出。`sch.data.netlist` 来自 `sch_Netlist.getNetlist`，`pcb.netlist` 来自 `pcb_Net.getNetlist`。PCB 网表列出的 45 件、224 个逻辑脚与同一板上逐件查询的 UID 和逐焊盘网络吻合。

## 宿主 DRC

PCB 返回 19 条叶子记录。14 条是 Device to TH Pad 间距报告，1 条是 J5.2 的 56 网焊盘与 GND 过孔 e37 的间距报告。3 条 +3V3 连接报告分别指向 U1.C6、U1.C8 和 U1.H8。另有一条整板级 Netlist Error，其原始信息只提示原理图与 PCB 网表不一致。这条诊断没有给出具体器件，逐网差异和属性空值可在上表独立复核。

对照原板铜几何，U1.C6、U1.C8、U1.H8 均有完整顶层扇出，KiCad 已填充的 In2.Cu 电源面连通三只过孔。保存的原生板保留三处扇出，但缺少 +3V3 铺铜母区与填充，只存有 In1.Cu GND 铺铜。冷开时这三个焊盘之间出现两条飞线。[逐段、逐孔与内层填充的离线复算](power-plane/README.md)

原理图返回 51 条 MISSFOOTPRINT、6 条 SHOWDANDLING，以及一条内含上述十个引脚的 CHECKFLOATPIN。51 是元件图元报告条数，多单元 U1 在原理图有八个图元。ZIP 解包重开后，两侧完整 DRC 记录和 PCB 焊盘清单与原工程冷重开的输出完全相同。仍有设计规则和库关联差异，此工程可用于复核这些问题。[原生完整 DRC](portable-readback.json.gz)

在仓库根目录离线复算，或重新通过本机 LCEDA Pro 导入。最后一条命令接收新的输出目录，生成 ZIP、报告和两份读回原文。

```powershell
$pair = 'evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native'
python evaluation/probe_tinyfpga_native_pair.py --review "$pair/portable-readback.json.gz"
python -m unittest discover -s evaluation -p test_tinyfpga_native_pair.py
python evaluation/probe_tinyfpga_native_pair.py --out ./tinyfpga-pair-new
```

**来源与修改记录（2026-12-10）**　TinyFPGA-BX 的原作者保留原设计权益。ChatElectra 对源页进行符号恢复与 GND 交点分段，在 LCEDA Pro 4.1.128 导入该页及未改动的上游 PCB、绑定并保存两份原生文档。设计及衍生文档适用 CERN-OHL-1.2。[上游固定修订](https://github.com/tinyfpga/TinyFPGA-BX/tree/27c97a36958cb65ee7529a5410650d07b9a1a3d2/board) · [原许可证](../LICENSE.upstream) · [文档发布位置](https://github.com/MRNOBODY-ZST/ChatElectra/tree/main/evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native)
