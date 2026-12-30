# 检查原理图导线的交叉与搭接

重画或导入后，从同版 LCEDA Pro 工程取原生 `.esch2` 页文件。在装有 Shapely 2 的 Python 环境运行[线段筛查](../scripts/schematic_wires.py)。

```sh
python3 .agents/skills/review-imported-netlist/scripts/schematic_wires.py page.esch2 --limit 50
```

按文件摘要和每个 `SCH_PAGE` UUID 对照输出。只统计该页 `WIRE` 的 `LINE` 中心线，跳过符号库线和图框。每对线段分为内部穿过（cross）、端点落在另一段内部（tee）、重叠（overlap）或不同导线端点相遇（ends）。`same-wire` 表示同组，`same-label` 和 `different-label` 只比较 NET 属性。没有唯一标注时为 unknown。数量按线段对统计，示例按每页限制条数。使用原始坐标，不吸附小间隙。零长段、仅含零长段的组、缺 LINE 的组和非导线图形单列，空页不能判通过。

在原理图按线段 ID 和坐标检查易误读的交点。异网内部穿越可能是正常跨线，同网穿越也可能缺少实际接点。用同版引脚和网表验证，回到[逐脚检查](../SKILL.md)。修改后重开复算并核 ERC、标注遮挡和关键链路。输出 `geometry-only` 仅表示已完成几何统计，不能替代电气判定。
