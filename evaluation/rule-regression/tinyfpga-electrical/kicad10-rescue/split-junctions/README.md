# 让导入器保留 TinyFPGA-BX 的两个 GND 结点

在升级原图的临时副本中，将经过两个既有 GND 结点的三条直线拆成七段。LCEDA Pro 4.1.128 导入后明确保存原理图页，关闭会话并从同一路径冷重开。**原先落到 `$1N66` 的 C1.2、C2.2、C3.2、C4.2 均回到 GND，全部 35 个 GND 逻辑脚与上游逐项一致。** [未分段的原样对照](../README.md) · [导入、保存与冷重开回执](report.json) · [独立读取的原生网表](native-netlist.json.gz)

| 原图中的直线，mm | 分段位置，mm |
| --- | --- |
| (22.86, 130.81) → (106.68, 130.81) | (40.64, 130.81) 与 (88.9, 130.81) |
| (40.64, 133.35) → (40.64, 129.54) | (40.64, 130.81) |
| (88.9, 129.54) → (88.9, 133.35) | (88.9, 130.81) |

两个坐标都是旧图中写明的 `Connection`，升级页也有对应的 `junction`。生成器对固定输入 SHA-256 做校验，沿原方向保留第一段 UUID，并为另外四段生成确定性 UUID。逐个 S 表达式比较，所有非导线对象相同。对所有导线按直线、样式和端点事件用有理数计算，每一区间的覆盖次数相同。KiCad 10.0.8 CLI 从两张输入页导出的 224 条 `(位号,脚号,网名)` 完全相等，仍保留 70 个原图连通组。[生成器](../../../../tinyfpga_split_junctions.py) · [分段后的 KiCad XML 网表](kicad-netlist.xml.gz) · [几何和电气回归](../../../../test_tinyfpga_split_junctions.py)

在原活动页导出中，两处交点的横线和竖线原先分别属于不同的 WIRE。分段后的冷重开页上，坐标 (160,515) 处的 line158、line159、line160、line161 与 (350,515) 处的 line155、line156、line163、line165 均属于同一个 WIRE `ie1360`。对应的页网表确认 C1–C4 的地脚确已接通。[冷重开后的完整页源记录](native-page.txt.gz)

| 相对固定上游网表 | 未分段导入 | 分段后保存重开 |
| --- | ---: | ---: |
| 相同器件和逻辑端点 | 44 件、224 脚 | 44 件、224 脚 |
| 端点集合相符的组 | 59/70 | 60/70 |
| 同名且整组成员相符 | 52 | 53 |
| 名称变化但整组成员相符 | 7 | 7 |
| LCEDA 端无法匹配上游的非空组 | 2 | 0 |
| 从上游可定位、在 LCEDA 中网名为空的独立单脚 | 10 | 10 |

J3.4、U1.C3、U1.C4、U1.C5、U1.D3、U1.D7、U1.E7、U1.F3、U1.G5、U4.4 在两份原生页中均逐脚留空。旧图将其分别列作单脚组，这些位置没有显式 No Connect 标记。另有三组宿主自动网名在本次导入后重新编号，`$1N124 → $1N122` 影响 4 脚，`$1N86 → $1N85` 和 `$1N91 → $1N90` 各影响 2 脚。三组的成员逐脚相同。本项验收限于所导入原理图页；该临时工程内没有 PCB。

从仓库根目录可重放。前两条复核已提交的真实输入与结果，比较器返回 1，是因为还有十个单脚和网名差异。第三条在当前目录生成新的可编辑文件，要求目标文件尚不存在。第四条在新的临时原生工程中重复导入、显式保存与冷重开。

```powershell
python -m unittest discover -s evaluation -p test_tinyfpga_split_junctions.py
python .agents/skills/review-imported-netlist/scripts/compare_netlists.py evaluation/rule-regression/tinyfpga-electrical/upstream-v1.json evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/split-junctions/report.json --host-at /cold/electrical
python evaluation/tinyfpga_split_junctions.py ./TinyFPGA-BX.kicad_sch
python evaluation/probe_tinyfpga_split_junctions.py --out "$env:TEMP/tinyfpga-split-new-run"
```

**来源与修改记录（2026-12-10）**　ChatElectra 由上游固定修订的 KiCad 10 符号恢复页生成副本，在原有两处接地交点分段，并从该页导出软件验证材料。衍生设计文档沿用 TinyFPGA-BX 的 CERN-OHL-1.2。[作者和上游设计](https://github.com/tinyfpga/TinyFPGA-BX/tree/27c97a36958cb65ee7529a5410650d07b9a1a3d2/board) · [许可证](../LICENSE.upstream) · [文档发布位置](https://github.com/MRNOBODY-ZST/ChatElectra/tree/main/evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/split-junctions)
