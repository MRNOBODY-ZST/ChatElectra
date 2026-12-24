---
name: review-manufacturing-outputs
description: 只读复核嘉立创 EDA 两层板的 BOM、贴片、Gerber、钻孔与槽孔，核 EAGLE 或 KiCad 导入差异、镜像阻焊开窗和双面丝印。
---

# 核对两层板的制造交付文件

只读比对同版 PCB 和制造输出。基础检查覆盖 LCEDA Pro 4.1.128 两层板、公制绝对坐标和圆孔，直槽另用逐孔工具。先核[项目制造记录](../plan-pcb-fabrication/SKILL.md)，[过孔预检](../plan-pcb-fabrication/scripts/screen.py)命中项用钻带、两面铜和阻焊开窗复查。文件一致性、接单风险和免费资格分别报告。

## BOM 与位姿

用 `bridgeInfo`、`inspectBoard` 绑定最终保存重开的 session 与 PCB UUID，确认修订、装配变体和单位。独立确认的 BOM 每位一行，列为 `Designator,Manufacturer part,Footprint`。同版导出放在 `exports/` 下，命名 `gerber.zip`、`pick-and-place.csv`、`eda-bom.csv`。

```sh
node extension/scripts/assembly-snapshot.mjs --session <session> --board <pcb-uuid> --out ./assembly-board.json
python companion/manufacturing.py ./exports --bom ./approved-bom.csv --board ./assembly-board.json
```

确认快照前后同修订，逐位核行数、位号、料号、封装、Ref X/Y 原生参考点、面和角度（舍入容差 0.001 mm），核非金属化圆孔中心和孔径。含不装件或手插时，按[装配变体](references/assembly-variant.md)另核原生全量坐标、采购和实际贴片子集。镜像原点与厂商专用旋转规则需独立输入。

## 钻带、焊环和铜路

主 PTH、主 NPTH 与源设计取同版。按导出设置选板原点或辅助原点，按钻带精度定各轴与刀径容差，英寸四位小数的半个末位为 0.00127 mm。

```sh
python evaluation/check_kicad_drills.py board.kicad_pcb board-PTH.drl board-NPTH.drl --origin board --tolerance-mm 0.00127
```

- KiCad 版本 4 或 20171130 支持通孔、圆焊盘孔和直槽，接受十进制英寸或公制钻带。圆孔比刀心与直径，直槽比两个刀心端点、刀宽和镀层。
- EAGLE 输入换 `board.brd`，选 `--origin board`，确认同向 XY、零偏移。按封装局部坐标、旋转和镜像还原焊盘及 `hole`，拼板需单板钻带或已知变换。
- 过孔专表与主 PTH 可能重叠，逐孔核位置、刀径再计物理孔。SDK 与 DRL 不同时按 ID 追溯原生 VIA 和刀号，并列两侧结论。
- 圆盘最窄标称环宽 = 外半径 − 刀半径 − 圆心偏移。负极性清铜或邻孔相交时核实际覆盖。制造图连通区分端子、未用单脚、飞针别名和孤铜。[钻带、整板连通、焊环与阻焊复算](references/fixtures.md)的脚本依赖各自夹具。
- 短线伸进孔时，用[钻孔覆盖直线检查](references/drill-trace.md)对照同版圆头直线与主钻表，区分整段被单孔覆盖、边界和缺表。保留只伸入一端的有效铜，另核钻后连通。
- 判断单只过孔在现有铜面上的作用时，按[孔壁通路](references/barrel-paths.md)逐孔复算。对无焊盘的一侧查局部接铜和远端用途，对存在其他通路的孔另核回流、散热与载流。
- 评估完整信号的参考地时，按[实铜投影](references/copper-projection.md)分面量含盘缺口和边距。用同版网表核归属，平移算例与真实工艺公差分列。

## 圆角矩形焊盘

自建封装先按厂图确认半径与直径。已在 Pro 4.1.128 的正放矩形铜盘上复测，短边 0.20、0.25、0.30 mm 对应 `defaultPad.radius` 为 50、40、约 33.333 时，D03 铜盘半径均为 0.05 mm。换版本、层或盘型需另取样。光绘同层可含原生 `PolygonMacro` 的正片、闭合、无旋转常量轮廓，异形盘本身仍需复核铜形与钢网面积。按图纸和已核对的 Gerber 焊盘中心逐层取半径。下例数值仅演示输入，单位为 mm。例中铜、锡膏和阻焊分别给定目标，底面可指定 GBL、GBP、GBS。

```json
[{"id":"X1.7","center_mm":[2,3],"radius_mm":{"GTL":0.08,"GTP":0.08,"GTS":0.12}}]
```

```sh
python .agents/skills/review-manufacturing-outputs/scripts/roundrect_radius.py gerber.zip targets.json --tolerance-mm 0.00001
```

依赖和导出格式同下节。支持单次 D03 闪绘、边平行于坐标轴、四角用等半径圆构成的圆角矩形。中心匹配容差为 0.00001 mm，半径容差按输入精度选取。退出码 0 表示所列半径匹配，1 表示有偏差，2 表示未能判断，含缺层、同位多次闪绘、形状不支持等。该项只测单次闪绘的图形，另核焊盘长宽、叠加后的净铜、开窗和工艺容差。

## 阻焊与丝印

1. 查 EAGLE `stop="no"`、镜像和 29/30 层手绘图形。按层功能、极性、原点、板框、钻带配准，拼板取同一单元。按绘制顺序组合圆闪、弧、区域。分别量钻孔圆盘内外的开窗，注明测区半径、参考版及显式外径处理阶段。同框裁剪，分报少开和多开面积。
2. 同版两面丝印配准到对应开窗。底层沿竖直中线整组翻转一次，已切背面时不再翻。LCEDA Pro 4.1.128 的 L3 底面文字额外设 `mirror` 会反读，跨版本先用 GBO 核一段非对称文字。
3. 从方焊盘起逐脚核接插件网表、电源极性、调试口、跳帽。分别核文字可读性和对应关系。测开窗交叠及最小间距，区分接口外伸轮廓和板内标注，改后重导复测。

对已核配准的 LCEDA Pro 4.1.128 原生导出，可用 Python 3.11+、gerbonara 1.6.3 和 Shapely 2.1.2 复算。命令从仓库根目录执行。

```sh
python .agents/skills/review-manufacturing-outputs/scripts/silk_clearance.py ./exports/gerber.zip
```

同包 GTO/GTS 和 GBO/GBS 各一份，须为绝对毫米 4.5 格式、无变换的正片。按原坐标比较同面并集，报告最近点、交叠面积和接触范围。默认检查接触，可按本单要求加 `--min-mm` 和净距数值。退出码 0 仅表示本项未检出问题，1 表示接触或间距不足，2 表示需复核，包括缺层、空层、解析告警和数值临界。曲线采用弦近似，0.0002 mm 是计算复核带。图层生成时间相同仍需另核版本、原点、文字方向和实际制程公差。

单面丝印先核原生画布、封装和出图范围，确认另一面确实无丝印才可加 `--empty-silk bottom` 或 `--empty-silk top`，指明空面。仍需同批四个完整文件、两面非空阻焊和另一面有效丝印。空面只报 `confirmed-empty`，无距离读数。缺文件、选错面、声明与实际绘图冲突仍待核。

另查丝印到贯通孔边时，给同一命令追加 `--drill-min-mm 0`（仅查接触）。两项净距均按本单分别输入非负毫米。先核配准及钻孔清单。脚本复用 `evaluation/drill_excellon.py`，读取原生绝对毫米 4.5 的 DRL 圆孔与 G85 直槽，量到刀心或有限刀路的最短距离再减半径。主 PTH 与过孔专表唯一同心同径才剔重，专表独有孔保留。按 `drills.sides` 查顶底最近点、来源及从 1 起的孔序。钻带和图层可能跨秒生成，核版本并列出时间，不能据此确认同版。

缺表或空表默认待核，只有独立证实无该类记录时才用可重复的 `--absent-drill` 指明 `PTH`、`NPTH` 或 `via-only`。无实孔、孔记录冲突或不支持的格式均待核。任一待核时退出 2，仍查已知冲突及缺项。该项不覆盖成品公差、盲埋孔与铣边。

报告板号、修订、哈希、原点、容差、顶底铜和板框检查结果、器件与孔数量。按位号或孔 ID 列位置、数值、未建模、重复、歧义及缺项。最小孔径、叠层、实物旋转、油墨对位及可焊性另核。
