# 直线与圆形非镀孔的 DRC 标度核对

本工具仅诊断同一次回读中一对 `Track` 与 `Slot Region` 的正间隙违规。对缺页、重叠、弧线、长槽、不明外形或不确定的规则，回到原始几何及宿主 DRC。它不能签发制造结论。

运行 `python -B .agents/skills/drive-lceda-cli/scripts/check_drc_scale.py observation.json`。输入为一个 JSON 对象，坐标原点、方向和板版本必须一致。跨文件先绑定 PCB、图元 ID 并核对保存版本。输入字段如下。

| 字段 | 取值 |
|---|---|
| `boardId`、`unit`、`copperLayerIds` | `inspectBoard` 的 PCB UUID、`"mil"` 和铜层 ID 数组 |
| `track` | 完整 `inspectRegion` 的目标 Line。端点为中心线，宽度为 `widthMil`，假定圆头 |
| `hole` | `{"kind":"round-npth","id":"孔的图元 ID","centerMm":[0,0],"diameterMm":0.8}`。示例数字须换成孔表或已核圆形轮廓换算的毫米值，不能拿包围盒宽度代替孔径 |
| `ruleMil` | 独立检查的目标线到孔边规则，单位 mil。核对层、网络、区域和例外。不可由待核的 `clearance` 倒推 |
| `drc` | 同一块板的 `boardId` 和包含该条告警的 `violations`，保留原始 `minDistance`、`clearance`、对象、类型和层 |

计算圆心到有限线段最近距离，减去半线宽和孔半径。用独立规则除以原始限值获得候选倍率，再用实际几何交叉检查。0.002 mil 仅为诊断比对误差。退出 0 代表原值与 mil 一致，告警仍在。退出 1 为倍率可疑或两种证据矛盾。退出 2 为输入不适用或资料不足。工具核对告警内两项 ID 和板号，来源、时点及圆形轮廓真实性由调用方另证。

LCEDA Pro 4.1.128 的一个练习中，两次改线、左右各一例，距离字段和限值的候选倍率同为 10。位置字段仍与 mil 坐标吻合。证据只适用于这些样本，不能批量改单位。修正几何后保存重开、重跑完整 DRC 并复核制造输出。
