---
name: review-manufacturing-outputs
description: 只读比对两层板的 BOM、贴片、Gerber、钻孔与槽孔，核 EAGLE 或 KiCad 导入差异、镜像阻焊开窗和双面丝印。下单接口权限另查 drive-lceda-cli。
---

# 核对两层板的制造交付文件

只读比对同版 PCB 和制造输出。基础检查覆盖 LCEDA Pro 4.1.128 两层板、公制绝对坐标和圆孔，直槽另用逐孔工具。先核[项目制造记录](../plan-pcb-fabrication/SKILL.md)，[过孔预检](../plan-pcb-fabrication/scripts/screen.py)命中项用钻带、两面铜和阻焊开窗复查。文件一致性、接单风险和免费资格分别报告。

原理图和 PCB 物料不符、DNP 或原点存疑时先做[选装及三表对照](../review-imported-netlist/references/schematic-intent.md#物料与贴装不一致)。孔切贴片另核[钻后铜与吸锡风险](../review-route-copy/references/copy-checks.md#交付依据)。

## BOM 与位姿

用 `bridgeInfo`、`inspectBoard` 绑定最终保存重开的 session 与 PCB UUID，确认修订、装配变体和单位。独立确认的 BOM 每位一行，列为 `Designator,Manufacturer part,Footprint`。同版导出放在 `exports/` 下，命名 `gerber.zip`、`pick-and-place.csv`、`eda-bom.csv`。

```sh
node extension/scripts/assembly-snapshot.mjs --session <session> --board <pcb-uuid> --out ./assembly-board.json
python companion/manufacturing.py ./exports --bom ./approved-bom.csv --board ./assembly-board.json
```

确认快照前后同修订，逐位核行数、位号、料号、封装、Ref X/Y 原生参考点、面和角度（舍入容差 0.001 mm），核非金属化圆孔中心和孔径。DNP、镜像原点与厂商专用旋转规则需独立输入。

## 钻带、焊环和铜路

主 PTH、主 NPTH 与源设计取同版。按导出设置选板原点或辅助原点，按钻带精度定各轴与刀径容差，英寸四位小数的半个末位为 0.00127 mm。

```sh
python evaluation/check_kicad_drills.py board.kicad_pcb board-PTH.drl board-NPTH.drl --origin board --tolerance-mm 0.00127
```

- KiCad 版本 4 或 20171130 支持通孔、圆焊盘孔和直槽，接受十进制英寸或公制钻带。圆孔比刀心与直径，直槽比两个刀心端点、刀宽和镀层。
- EAGLE 输入换 `board.brd`，选 `--origin board`，确认同向 XY、零偏移。按封装局部坐标、旋转和镜像还原焊盘及 `hole`，拼板需单板钻带或已知变换。
- 过孔专表与主 PTH 可能重叠，逐孔核位置、刀径再计物理孔。SDK 与 DRL 不同时按 ID 追溯原生 VIA 和刀号，并列两侧结论。
- 圆盘最窄标称环宽 = 外半径 − 刀半径 − 圆心偏移。负极性清铜或邻孔相交时核实际覆盖。制造图连通区分端子、未用单脚、飞针别名和孤铜。[钻带、整板连通、焊环与阻焊复算](references/fixtures.md)的脚本依赖各自夹具。
- 查盘内折点先量[整段直线与单孔](references/drill-trace.md)。短线含圆头若完全位于钻孔内，另核剩余焊环和干线的实际连接，不据此自动删线。
- 需要确认某孔对当前通路的作用时用[逐孔断开检查](references/barrel-paths.md)，需要量整网跨层覆盖用[参考铜投影](references/copper-projection.md)。两者只支持指定双层正片配置。含清除图元时须按绘图顺序合成并扣孔，补核层别和归属。不可把未解析区域当成地。

## 圆角矩形焊盘

需要复核圆角时，可在同版导出包中按图纸和已核对的 Gerber 焊盘中心逐层取半径。下例数值仅演示输入，单位为 mm。例中铜、锡膏和阻焊分别给定目标，底面可指定 GBL、GBP、GBS。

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

加 `--drill-min-mm` 同时核到贯穿圆孔和直槽的净距。只有已独立确认缺少该类孔时，才用 `--absent-drill` 指明类别。仅一面有丝印时，核对另一面确实未使用，传 `--empty-silk top` 或 `--empty-silk bottom` 检查完整空层程序。

报告板号、修订、哈希、原点、容差、顶底铜和板框检查结果、器件与孔数量。按位号或孔 ID 列位置、数值、未建模、重复、歧义及缺项。最小孔径、叠层、实物旋转、油墨对位及可焊性另核。
