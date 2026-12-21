# 实填铜与 Gerber 复核

用 [copper_audit.py](../scripts/copper_audit.py) 查两个问题。已被同网实填铜覆盖的导线是否仍有用途？功率阵列和地缝合孔的两个孔环是否都接到了周围铜？检查在本地只读运行。对照[布局与铜区决策](layout-decisions.md)在授权副本中试改，重铺、重开、另导出同版文件后复算。

## 输入

从 ChatElectra 根目录运行。用 Python 3.10+ 虚拟环境。两层嘉立创专业版 PCB 1.8 的导线检查只依赖 Shapely。检查过孔时还需要 Gerbonara 和本仓库的[钻孔解析器](../../../../evaluation/drill_excellon.py)。

```sh
python3 -m pip install shapely==2.1.2 gerbonara==1.6.3
audit=.agents/skills/pcb-routing-style/scripts/copper_audit.py

# 只查已保存的同网实填铜和导线
python3 "$audit" evaluation/AgenticPCBDesignBenchmark/Results/L3-STM32F411-Run01/L3-STM32F411-Run01.epro

# 同一次重铺后导出工程与一键生产包，文件名按实际替换
python3 "$audit" board.epro --gerber Gerber.zip > Copper.json
```

多板包用 `--pcb PCB/文件名.epcb`。优先用带封装库的工程，独立 `.epcb` 只适合无需外部封装的测试板。先核对板名、两份文件的哈希、图元数和过孔数。禁用的内层、坐标单位、异形焊盘、板框和图元支持范围见[几何说明](route-audit.md#输入和边界)。无活动间距表仍可比对覆盖关系，实际净距另从 EDA 检查。

## 同网铜与导线

逐层解析 `SOLID` 铜区保存的 `POURED` 轮廓和挖空。沿轮廓加回半个铺铜描边宽度，按网络和层取并集。对有铺铜的网逐条检查 `LINE` 全宽扫掠范围及两端圆头。依次查 `lineCounts` 数量与 `linesOnPourNets` 的图元 ID、锁定状态、端点及线宽。坐标按正面视图，单位 mil。

| 状态 | 复核方法 |
|---|---|
| `covered` | 全宽落在同网实填铜内，优先复查重复宽线。先辨认反馈取样、强制连接和工艺需求。试删后重铺，逐个确认同网分区是否仍连通。 |
| `exposed-cap` | 圆头中心位于同网实填铜内，朝线外的半圆有一部分越出实填铜，且没有被同网焊盘、过孔或其他线覆盖。对照 `caps` 中的位置和估算外露面积（mil²），检查邻网避空和狭窄处。 |
| `partial` | 只覆盖了一部分。检查跨分区引出、端点中心已在铜外的凸出、变宽及侧边挤占。 |
| `inside-terminal` | 与同网实填铜相交，整段也在同网焊盘或过孔内，核对焊盘连接。 |
| `outside` | 本层没有相交的同网实填铜。 |

端点接到等宽或更宽导线的中心线时按拐角或分支处理。为滤除数值误差，外露面积计算留出 0.025 mil 余量，仅列大于该余量平方的部分。热连接等非实填图元另计入 `skippedNonSolid`，不参与覆盖判断。轮廓与热辐条可能在重铺后变化。尤其要放大观察两侧铜边，不能只筛表中有圆头的记录。

## 两面接铜

带 `--gerber` 时，[配准脚本](../scripts/gerber_copper.py)读取专业版 4.1 一键生产包的正极性 GTL 和 GBL。支持未旋转、未镜像、100% 比例、毫米绝对坐标 4:5、Copper / Pad / Via / Track 分组。分别对照原生实填铜、焊盘、孔盘和导线做双向覆盖检查，容差 0.025 mil。按中心与钻径核对每个过孔在主 PTH 表和过孔专表各出现一次，禁止把专表当成额外钻孔。只核对普通贯穿过孔，其他孔槽另查[制造输出](../../review-manufacturing-outputs/SKILL.md)。

- 逐面从铜图取孔盘外 2 mil 范围内与孔心相连的局部铜。在孔盘外 1 mil 探测圆上量接铜弧长占比，排除旁边不连通的铜。`viaCheck.vias` 中 `topPercent` 和 `bottomPercent` 分别给出两个百分比。任一面不足 1% 列入 `reviewIds`，`reviewLayers` 给出层号。
- 单面只有孔环时，核对边界、避空、实际连接和孔位用途。在阵列中向内移孔或扩展铜边，再查异网净距。缝合孔要确认回流、散热、屏蔽和测试目的。明确无用后才在授权副本试删。
- 厚度、孔壁电镀、热容量、远端孤岛、网间短接和回流路径需另查。上述百分比只表示钻孔前的局部铺展，不能据此折算载流量。1% 仅用于筛查，制造限制按实际板厂规范确认。
- 未传生产包时 `viaCheck` 为 `null`。生产包与工程不匹配、含未建模的热辐条或使用其他输出格式时，脚本会报错。可省略 `--gerber` 单查实填铜，并在 CAM 中叠加铜层和钻孔表逐孔核实。脚本返回 0 表示已生成报告，报告中的待复核项仍需逐项处理。
