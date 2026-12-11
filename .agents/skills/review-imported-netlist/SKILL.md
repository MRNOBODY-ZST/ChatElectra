---
name: review-imported-netlist
description: 只读比较导入前后的原理图电气网表，按位号、脚号和完整端点集合列出缺脚、错网、网名变化与空电气页。适用于 KiCad 旧版 D 网表、嘉立创 EDA Pro 的 JLCEDA 2.0.0 导出及项目记录的电气回读。
---

# 核对导入后原理图的电气网表

## 这个 Skill 做什么

把一份设计从别的 EDA 导入嘉立创之后，原理图“看起来一样”不代表电气连接一样。这个 Skill 拿**导入前的网表**和**导入后实际导出的网表**逐脚比较，列出：缺了哪些脚、哪些脚接错了网、哪些网只是改了名、哪张页根本没有电气内容。

全程只读。比较由脚本 `compare_netlists.py` 完成。

## 什么能当证据

原理图的电气验收需要**该页或该工程实际的电气导出**。

下面这些只能当旁证，不能代替：PCB 网表、带编号的焊盘、图面上的元件数和导线数。

## 第 1 步：准备两份输入

选**同一设计版次**的两份网表，记录工程、原理图和页的 UUID，以及导出范围。

| 侧 | 是什么 |
|---|---|
| `source`（源端） | 导入前的网表 |
| `host`（宿主端） | 导入嘉立创后实际导出的原理图网表 |

### 支持的格式

两侧都可以是下面任意一种：

| 格式 | 说明 |
|---|---|
| KiCad S 表达式网表 | `(export (version D) ...)`。端点取 `nets/net/node`，位号必须唯一 |
| JLCEDA 2.0.0 文档 | `components → props.Designator / pinInfoMap` |
| 仓库已有的 JSON 回执 | `schematic-readback.json`、含 `endpointRows` 的 KiCad 审计报告、原生页回执里的 `electrical` 对象。用 `--source-at` 或 `--host-at` 传 JSON Pointer 选目标对象 |

用 JSON 回执时，保留其中的文件名、SHA-256、Pointer 和原始工程版次，方便回溯。

**不支持，需要另行解析**：带转义字符的 KiCad 电气标识、其他 KiCad 版本、图形化的原理图源文件、多份未选定的导出文档。

### 从 EDA 实机取宿主端网表

1. 按目标页 UUID 确认原理图父级和活动标签。
2. 等就绪。
3. 读 `eda.sch_Netlist.getNetlist('JLCEDA')`。
4. 再核对一次活动 UUID。
5. 把返回的文档 JSON **原文**保存成文件。

## 第 2 步：运行比较

从 ChatElectra 安装根运行。在别的工程里调用时，脚本路径解析到安装根，两个输入用用户工程文件的实际路径。

```powershell
$check = '.agents/skills/review-imported-netlist/scripts/compare_netlists.py'
python -B $check './source.net' './after-jlceda.json'
```

## 第 3 步：读结果

### 返回码

| 返回码 | 含义 |
|---|---|
| 0 | 网名相同、成员相同，所有已列端点一致 |
| 1 | 有差异，或仅改名，或宿主没有电气记录 |
| 2 | 资料不足，或输入解析失败 |

### 输出里的分类

| 字段 | 含义 | 注意 |
|---|---|---|
| `sameNameAndMembers` | 网名和全部成员都相同 | — |
| `renamedWithIdenticalMembers` | 端点集合完全相同，只是网名变了。原名和新名都保留 | 电源名、网类或外部接口**是否允许改名需要另有设计依据** |
| `unmatched*Groups`、`endpoints` | 拆网、并网、遗漏的端点 | 同名但成员变化的，在逐脚结果里也有标记 |
| `empty-host-netlist` | 源端有电气网，宿主导出的组件字典是空的 | 仍会列出全部缺失的组件、网和引脚 |
| `incomplete` | 引脚、位号或 JSON 键重复，或输入无法完整解析 | — |

### 几条判读规则

- **显式的空网名**记为“未归网”；**缺失的一行**记为“缺脚”。两者不同。
- KiCad 侧缺失的节点只记为缺项。**源端没列出的脚，不能据此认定为未接。**
- 空网名本身不把那些脚连在一起。多个脚都是空网名时逐个报告。
- `empty-host-netlist` 可能是真正的空模板，也可能是有图形但没有电气语义。要回查那张页的图元和导入来源才能区分。

## 第 4 步：按情况继续查

### 同时核对同一个 Board 的原理图和 PCB

1. 从 `dmt_Board.getAllBoardsInfo()` 读出两个实体的 UUID，核实页属于该原理图。
2. 分别激活绑定的原理图页和 PCB，把 `sch_Netlist.getNetlist('JLCEDA')` 和 `pcb_Net.getNetlist('JLCEDA')` 返回的原文存成两个输入。
3. 按位号核对两端的 Unique ID。
4. 用 PCB 原生焊盘列表核对脚号、网名和重复次数。

丝印标志之类没有焊盘的虚拟封装，在 PCB 导出里可能占一项。

TinyFPGA-BX 的配对实测有 44 个共同 UID、231 个物理焊盘、224 个逻辑脚和整份原理图、PCB DRC，离线运行 `evaluation/probe_tinyfpga_native_pair.py --review` 可重算。[工程、命令与配对回执](../../../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/README.md)

### 网表一致，PCB 却仍有电源飞线

保留逐脚网表的结论，转去查同一块 PCB 的**铜连通**：源板层内填充、过孔焊环、宿主母区和实际填充的对照，见 [diagnose-ratline 的 C 节](../diagnose-ratline/SKILL.md#c-导入后出现电源飞线)。

### 已定位拆网，并且有修改前后的页回执

把两份宿主网表**分别**与同一份源端表比较。看 `unmatchedHostGroups` 里是否还有实际的端点组，并另行核对源图有没有显式的 No Connect 标记。

### 判定某个脚是不是 No-Connect

1. 逐脚查**源图**的显式标记、线段和符号库电气类型。
2. 绑定目标宿主页，用 `sch_SourcePrimitiveComponent.get` 返回的 `pins[].pinId` 与画布组件的引脚 ID、脚号和脚名对齐。多单元器件要包含全部单元。
3. 读 `getState_NoConnected()` 的实际布尔值。读不到的单列为未知。
4. 按详细原理图 DRC 里 `CHECKFLOATPIN` 的 `primitives` 展开每个页和脚，再对照 `pinInfoMap.net`。

对用户工程做只读审查时，**脚名、空网、标记、DRC 成员四样分别报告**。脚名叫 NC 不等于有 No-Connect 标记。

## 可以直接重放的归档案例

先设置：

```powershell
$check = '.agents/skills/review-imported-netlist/scripts/compare_netlists.py'
$case = 'evaluation/rule-regression/tinyfpga-electrical'
```

**案例 1：完全一致（正例）**

```powershell
python -B $check tests/cases/eco-4l/bank/schematic-readback.json tests/cases/eco-4l/bank/qualified-source-jlceda.json
```

以既有接口板的独立原理图回读为参考。宿主原文来自冻结 B 案 `6d9af9969c254289a19e83f03d34a9dc` 的已保存工程，从隔离副本重开源图页 `882b0fe929938ab7` 得到。44 件、88 脚、43 网逐项相符。[冻结 B 案](https://github.com/MRNOBODY-ZST/ChatElectra/blob/d76aa02085d47c5d58c9a0af55c13844b6038e10/docs/evidence/qualification-v061.json) · [实测 JLCEDA 2.0.0 导出原文](https://github.com/MRNOBODY-ZST/ChatElectra/blob/bac54f13fec41b73c293492be83be8540b28a786/tests/cases/eco-4l/bank/qualified-source-jlceda.json)

**案例 2：有图形、没有电气（反例）**

```powershell
python -B $check "$case/upstream-v1.json" "$case/project-import-4.1.128.json" --host-at /attempts/7/projects/0/pages/0/electrical
```

TinyFPGA 页 `30968987fbc1647d` 有 944 个绘图记录，电气导出却是 0 件 0 脚。源端是 44 件、224 脚、70 网。[TinyFPGA 原生导入及电气复验](https://github.com/MRNOBODY-ZST/ChatElectra/blob/092c3fa07834ce412ae02ae303f79808f5bae838/evaluation/rule-regression/tinyfpga-electrical/project-import-4.1.128.json)

**案例 3：真正的配对模板页**

用同一个源输入，宿主端换成 `evaluation/rule-regression/tinyfpga-paired-workbench/trial-3.json --host-at /originalPages/0/electrical`。该页有 34 个绘图记录，回执注明 `originalSchematicImported=false`。另可运行 `python knowledge/kb.py show holdout.tinyfpga-paired-copy`。注意案例 2 和案例 3 是两次实验，页 UUID 不同。

**案例 4：脚数相同、连接不同**

```powershell
python -B $check "$case/upstream-v1.json" "$case/kicad10-rescue/upgraded-sheet.json" --host-at /projects/0/pages/0/electrical
```

同一张 TinyFPGA 原图经 KiCad 符号重映射升级后导入。两侧各 224 个端点；52 个网的网名和端点都相同；7 个网改了名但端点完整；源 GND 被分成 GND 和 `$1N66` 两组；另有 10 个源单脚在宿主导出里网名为空。

**案例 5：拆网修复后的对照**

GND 的两个交点分段之后，用 `$case/kicad10-rescue/split-junctions/report.json` 和 `--host-at /cold/electrical` 复算。35 个原 GND 脚全部同组，53 组同名同成员，7 组仅改名，10 个上游单脚逐脚留空。原图交点单位、线段身份和保存证据见 `kb_show({id:"holdout.tinyfpga-ground-junctions"})`。[原生保存、冷重开与未分段对照](../../../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/split-junctions/README.md)

**案例 6：No-Connect 标记**

TinyFPGA 的 U4.4 脚名是 NC，原库类型是双向，直接导入后标记为 false。隔离试验里给 J3.4 显式加标后冷重开，只少了一项浮脚成员，写前写后的网表原文完全相同。[十个孤脚和单脚标记的原生对照](../../../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/split-junctions/no-connect/README.md)

## 回报

1. 两份输入的来源：文件名、SHA-256、Pointer、工程和页 UUID、版次。
2. 返回码和各分类的数量。
3. 逐项列出缺脚、错网、拆网、并网。
4. 仅改名的网单独列，注明是否有允许改名的设计依据。
5. 空网名的脚逐个列。
6. 结论的边界：这是原理图电气网表的比较，不是 PCB 铜连通的验证。
