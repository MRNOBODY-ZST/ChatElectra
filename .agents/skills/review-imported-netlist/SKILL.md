---
name: review-imported-netlist
description: 只读比较导入前后的原理图电气网表，按位号、脚号和完整端点集合列出缺脚、错网、网名变化与空电气页。适用于 KiCad 旧版 D 网表、嘉立创 EDA Pro 的 JLCEDA 2.0.0 导出及项目记录的电气回读。
---

# 核对导入后原理图的电气网表

选择同一设计版次的源端网表和导入后实际导出的原理图网表，记录工程、原理图和页 UUID 及导出范围。若来源是 EDA 实机，先按目标页 UUID 确认原理图父级和活动标签，等待就绪，读取 `eda.sch_Netlist.getNetlist('JLCEDA')`，再核对活动 UUID。把返回的文档 JSON 原文保存为宿主输入。PCB 网表、带编号的焊盘、图面上的元件与导线数可作为旁证；原理图的电气验收需要该页或该工程的实际电气导出。

从 ChatElectra 安装根运行以下命令；在其他工程调用时将脚本解析到安装根，两个输入都使用用户工程文件的实际路径。

```powershell
$check = '.agents/skills/review-imported-netlist/scripts/compare_netlists.py'
python -B $check './source.net' './after-jlceda.json'
```

若任务要核对同一个 Board 的原理图和 PCB，先从 `dmt_Board.getAllBoardsInfo()` 读出两个实体 UUID，核实页属于该原理图。分别激活绑定的原理图页与 PCB，将 `sch_Netlist.getNetlist('JLCEDA')` 和 `pcb_Net.getNetlist('JLCEDA')` 返回的原文存为两个输入。按位号核对两端 Unique ID，再用 PCB 原生焊盘列表核对脚号、网名和重复次数。丝印标志等无焊盘虚拟封装可在 PCB 导出中占一项。TinyFPGA-BX 的配对实测提供 44 个共同 UID、231 个物理焊盘、224 个逻辑脚和整份原理图/PCB DRC，可离线运行 `evaluation/probe_tinyfpga_native_pair.py --review` 重算。[工程、命令与配对回执](../../../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/README.md)

- `source`、`host` 两侧都可读 KiCad S 表达式 `(export (version D) ...)` 或 JLCEDA 2.0.0 的 `components → props.Designator / pinInfoMap` 文档。KiCad 端点取 `nets/net/node`，位号必须唯一。缺失的 KiCad 节点只记录为缺项；源端没有列出的脚无法据此认定为未接。带转义字符的 KiCad 电气标识、其他 KiCad 版本、图形化原理图源文件和多份未选定的导出文档需要另行解析。
- 可直接使用仓库已有的 `schematic-readback.json`、包含 `endpointRows` 的 KiCad 审计报告，或原生页回执内的 `electrical` 对象。用 `--source-at` 或 `--host-at` 传 JSON Pointer 选择目标对象。保留本次 JSON 中的文件名、SHA-256、Pointer 以及原始工程版次，回溯导出来源。
- `sameNameAndMembers` 要求网名和全部成员相同。`renamedWithIdenticalMembers` 只按完整端点集合配对，原名与新名均保留；电源名、网类或外部接口允许改名需另有设计依据。拆网、并网及遗漏端点见两侧的 `unmatched*Groups` 和 `endpoints`。同名但成员变化也在逐脚结果中有标记。显式空网名记为未归网；缺失的一行记为缺脚。引脚、位号或 JSON 键重复，及无法完整解析的输入会报 `incomplete`。
- 返回码 0 对应同名同组且全部已列端点一致；1 表示存在差异、仅改名或宿主没有电气记录；2 表示资料不足或输入解析失败。输出 `empty-host-netlist` 表示源端有电气网，而宿主导出组件字典为空；仍列出全部缺失组件、网和引脚。是否为真正的空模板、或有图形却缺电气语义，需回查对应页的图元与导入来源。

网表中的电源脚成员一致，PCB 仍报告飞线时，保留逐脚网表结论，转查同一 PCB 的铜连通。源板层内填充、过孔焊环、宿主母区和实际填充的对照步骤见[导入后出现电源飞线](../diagnose-ratline/SKILL.md#导入后出现电源飞线)。

两个归档正反例可直接重放。

```powershell
python -B $check tests/cases/eco-4l/bank/schematic-readback.json tests/cases/eco-4l/bank/qualified-source-jlceda.json
python -B $check evaluation/rule-regression/tinyfpga-electrical/upstream-v1.json evaluation/rule-regression/tinyfpga-electrical/project-import-4.1.128.json --host-at /attempts/7/projects/0/pages/0/electrical
```

第一条以既有接口板的独立原理图回读为参考。宿主原文来自冻结 B 案 `6d9af9969c254289a19e83f03d34a9dc` 的已保存工程，从隔离副本重开源图页 `882b0fe929938ab7` 得到；44 件、88 脚和 43 网逐项相符。第二条的 TinyFPGA 页 `30968987fbc1647d` 有 944 个绘图记录，电气导出却是 0 件 0 脚；与源端 44 件、224 脚和 70 网逐项对照。对照真正的配对模板，用同一源输入与 `evaluation/rule-regression/tinyfpga-paired-workbench/trial-3.json --host-at /originalPages/0/electrical` 比较。该页有 34 个绘图记录，回执注明 `originalSchematicImported=false`。另可运行 `python knowledge/kb.py show holdout.tinyfpga-paired-copy`，注意两次实验的页 UUID。[冻结 B 案](https://github.com/MRNOBODY-ZST/ChatElectra/blob/d76aa02085d47c5d58c9a0af55c13844b6038e10/docs/evidence/qualification-v061.json) · [实测 JLCEDA 2.0.0 导出原文](https://github.com/MRNOBODY-ZST/ChatElectra/blob/bac54f13fec41b73c293492be83be8540b28a786/tests/cases/eco-4l/bank/qualified-source-jlceda.json) · [TinyFPGA 原生导入及电气复验](https://github.com/MRNOBODY-ZST/ChatElectra/blob/092c3fa07834ce412ae02ae303f79808f5bae838/evaluation/rule-regression/tinyfpga-electrical/project-import-4.1.128.json)

同一 TinyFPGA 原图通过 KiCad 符号重映射升级后，可用下面的宿主回执复查一个「脚数相同、连接不同」的实际案例。在这张页上两侧各 224 个端点，52 个网名与端点均相同，7 个改名的网保留完整端点。源 GND 分到 GND 与 `$1N66` 两组，另有 10 个源单脚在宿主导出中网名为空。分别报告每个孤脚的状态，空网名本身不连接这些脚。

```powershell
$case = 'evaluation/rule-regression/tinyfpga-electrical'
python -B $check "$case/upstream-v1.json" "$case/kicad10-rescue/upgraded-sheet.json" --host-at /projects/0/pages/0/electrical
```

已定位拆网且有修改前后的独立页回执时，将两份宿主网表分别与同一源端表比较。TinyFPGA 的两个 GND 交点分段后，用 `$case/kicad10-rescue/split-junctions/report.json` 和 `--host-at /cold/electrical` 复算。35 个原 GND 脚全部同组，53 组同名同成员，7 组仅改名，10 个上游单脚逐脚留空。看 `unmatchedHostGroups` 是否还有实际端点组，另行核对源图有无显式 No Connect 标记。需要原图交点单位、线段身份与保存证据时，调用 `kb_show({id:"holdout.tinyfpga-ground-junctions"})`。[原生保存、冷重开与未分段对照](../../../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/split-junctions/README.md)

需要判定某脚的 No-Connect 时，先逐脚查源图的显式标记、线段和符号库电气类型。绑定目标宿主页，用 `sch_SourcePrimitiveComponent.get` 返回的 `pins[].pinId` 与画布组件引脚 ID、脚号和脚名对齐，包含多单元器件的全部单元。读取 `getState_NoConnected()` 的实际布尔值，缺值单列未知。按详细原理图 DRC 中 `CHECKFLOATPIN` 的 `primitives` 展开每个页和脚，再对照 `pinInfoMap.net`。TinyFPGA 的 U4.4 脚名为 NC，原库类型为双向，直接导入后的标记为 false。在隔离试验中，J3.4 显式加标后冷重开只少一项浮脚成员，写前写后的网表原文完全相同。对用户工程的只读审查应分别报告脚名、空网、标记和 DRC 成员。[十个孤脚和单脚标记的原生对照](../../../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/split-junctions/no-connect/README.md)
