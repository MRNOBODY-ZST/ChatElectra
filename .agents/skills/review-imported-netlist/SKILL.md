---
name: review-imported-netlist
description: 只读逐脚比较导入前后的原理图网表，定位错网、缺脚、改名和空电气页。支持 EAGLE XML 原理图、KiCad D 与 XML E、JLCEDA 2.0.0 及归档回执。
---

# 核对导入后原理图的电气网表

只读比较同一版次、同一范围的源端网表和导入后实际导出的原理图网表。记录工程、原理图和页 UUID、文件名、SHA-256 及 JSON Pointer。PCB 网表、图形数量或焊盘编号不能证明原理图页电气完整。

遇到重画、跨板排线、零欧选装或 BOM 差异，按[功能与装配意图](references/schematic-intent.md)核工作状态和实际位号。单页 `.esch2` 另做[线段交叉和端接筛查](references/schematic-wires.md)。网表相同仍需检查图面歧义、库关联和实装版本。

## 比较两份网表

从 ChatElectra 根目录调用 [compare_netlists.py](scripts/compare_netlists.py)。宿主端先确认活动页及父级，等待就绪，取 `eda.sch_Netlist.getNetlist('JLCEDA')` 原文，复核 UUID 再存档。

```sh
python -B .agents/skills/review-imported-netlist/scripts/compare_netlists.py source.net after-jlceda.json
```

| 格式 | 说明 |
|---|---|
| EAGLE 6–9 平面 XML 原理图 | 从各实例的门与逻辑脚经 `connect` 映射到封装焊盘，以物理脚号比较。要求嵌入库、逐脚一对一且显式入网。多焊盘映射、隐式连接、总线、层次、装配变体等另核 |
| KiCad S 表达式网表 | `(export (version D) ...)`。端点取 `nets/net/node`，位号必须唯一 |
| KiCad XML E 网表 | KiCad 10 的 `sch export netlist --format kicadxml`。按位号核对各单元逻辑脚清单与网表节点。缺清单、逻辑脚重复或 NC 与其他节点共网时报不完整 |
| JLCEDA 2.0.0 文档 | `components → props.Designator / pinInfoMap` |
| 仓库已有的 JSON 回执 | `schematic-readback.json`、含 `endpointRows` 的 KiCad 审计报告、原生页回执里的 `electrical` 对象。用 `--source-at` 或 `--host-at` 传 JSON Pointer 选目标对象 |

EAGLE 的 `supplySymbols` 单列电源符号，`pinlessGraphicsPads` 单列无逻辑脚的图形及其焊盘。这两类不参与电气端点比较，另查电源名、定位点及实际铜。其他 KiCad 版本、带转义的 S 表达式标识及多份未选定文档需另行解析。

退出 0 为所有已列端点和网名相符，1 为有差异（含仅改名或宿主为空），2 为资料或解析不完整。回报退出码和分类数量，按位号、脚号及完整端点组定位差异。

| 字段 | 含义 | 注意 |
|---|---|---|
| `sameNameAndMembers` | 网名和全部成员都相同 | — |
| `explicitNoConnectMatch` | 两份 XML E 的 `pintype` 中 `+no_connect` 标记是否一致。差异按退出 1 报告，位置见各侧 `explicitNoConnect` | 跨格式为 `null`。单脚网、脚名和库类型不等同于显式标记，仍要复查源图 |
| `renamedWithIdenticalMembers` | 端点集合完全相同，只是网名变了。原名和新名都保留 | 电源名、网类或外部接口**是否允许改名需要另有设计依据** |
| `unmatched*Groups`、`endpoints` | 拆网、并网、遗漏的端点 | 同名但成员变化的，在逐脚结果里也有标记 |
| `empty-host-netlist` | 源端有电气网，宿主导出的组件字典是空的 | 仍会列出全部缺失的组件、网和引脚 |
| `incomplete` | 引脚、位号或 JSON 键重复，或输入无法完整解析 | — |

空网名的脚逐个报未归网，缺行的脚报缺项。源端未列不能推断未接。空宿主需核页图元和导入来源，区分空模板与电气语义丢失。修复拆网前后应分别与同一源端比较 `unmatchedHostGroups`。

## 配对、浮脚与铜路

- 从 `dmt_Board.getAllBoardsInfo()` 核板、原理图和页归属。分别激活对应文档，另存 `pcb_Net.getNetlist('JLCEDA')`，按位号核 Unique ID，用物理焊盘核脚号、网及重复次数，单列无焊盘虚拟封装。[TinyFPGA 配对实测](../../../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/README.md)
- 电源飞线另查[内层实铜](../diagnose-ratline/SKILL.md#c-导入后出现电源飞线)。网表一致不能证明铜连通。
- NC 逐脚核源图标记、线段、库电气类型。将 `sch_SourcePrimitiveComponent.get` 的 `pins[].pinId` 对齐画布全部单元的 ID、脚号及脚名，读 `getState_NoConnected()`。展开 `CHECKFLOATPIN.primitives` 对照 `pinInfoMap.net`。脚名、空网、标记和 DRC 成员分别报告，缺读数记未知。

[六个回放案例](references/cases.md)含完整匹配、空电气页、改名、拆网修复及 NC 标记对照。
