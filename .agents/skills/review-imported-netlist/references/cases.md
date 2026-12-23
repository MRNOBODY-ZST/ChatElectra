# 导入网表对照案例

从 ChatElectra 根目录运行。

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

GND 的两个交点分段之后，用 `$case/kicad10-rescue/split-junctions/report.json` 和 `--host-at /cold/electrical` 复算。35 个原 GND 脚全部同组，53 组同名同成员，7 组仅改名，10 个上游单脚逐脚留空。原图交点单位、线段身份和保存证据见 `kb_show({id:"holdout.tinyfpga-ground-junctions"})`。[原生保存、冷重开与未分段对照](../../../../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/split-junctions/README.md)

**案例 6：No-Connect 标记**

TinyFPGA 的 U4.4 脚名是 NC，原库类型是双向，直接导入后标记为 false。隔离试验里给 J3.4 显式加标后冷重开，只少了一项浮脚成员，写前写后的网表原文完全相同。[十个孤脚和单脚标记的原生对照](../../../../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/split-junctions/no-connect/README.md)
