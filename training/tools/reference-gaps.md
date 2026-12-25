# 双层走线的对面参考铜

输入为已核同版的全板回读、板快照、Gerber ZIP 和配准记录。需 Python 3.11+、Shapely 2.x。工具只量两层板的 LINE 中心线。必须先按[制造输出](../../.agents/skills/review-manufacturing-outputs/SKILL.md)核过孔、铜岛和网名。Gerber 原点按导出设置和至少两处分散的实盘核对，底面按共同顶视坐标，不能镜像或靠最小误差拟合。

1. 保存完整 mil 制区域、逐网、飞线和 DRC 页，格式见 [analyze_audit_trace_style.py](analyze_audit_trace_style.py)。板快照的 `initial` 为同版 `inspectBoard`，含 `counts` 与 `copperLayers`。
2. 逐层按绘图顺序合成深色与清除图元，扣除钻孔和槽孔。根据已证实的参考网焊盘、连通铜岛和孔壁，仅取实际相连的铜。保留内部洞和分离的多边形。原点、关联、连通或层别不明时停止量化。
3. 把两面的多边形按绝对毫米 WKT 写入本地配准文件，保留精度，例如用 `shapely.to_wkt(geometry, rounding_precision=-1)`。下例是合成结构，运行前换成真实值。

```json
{
  "board_id": "<同版 PCB UUID>",
  "sha256": {"audit": "<审查 JSON 摘要>", "board": "<板快照摘要>", "cam": "<ZIP 摘要>"},
  "origin_mil": [0, 0],
  "reference": "GND",
  "reference_wkt_mm": {
    "1": "POLYGON ((0 0, 0 5, 5 5, 5 0, 0 0))",
    "2": "POLYGON ((1 0, 1 5, 4 5, 4 0, 1 0))"
  }
}
```

```sh
python training/tools/measure_reference_gaps.py audit.json board.json gerber.zip registration.json --net CLK --net CS --output gaps.json
```

按 `(原生坐标 − origin_mil) × 0.0254` 转换，依次读每网、每面和最长缺口的实际折线。累计缺口 `missing_mm` 与最长缺口 `longest_mm` 分列。相接的同层转角连续计量，分支、交叉点及换层分列，单点相切不截断。压在参考铜边界上的长度 `on_boundary_mm` 按名义覆盖计，需另核裕量。线宽、焊盘、孔环、非直段以及分支间选路另查。空结果、重叠线、资料冲突或不支持的输入报错，退出码 2。成功只表示算出几何量。

脚本绑定文件摘要，不解析 ZIP 或推断输入多边形属于哪张网。另核[含盘实铜面积](../../.agents/skills/review-manufacturing-outputs/references/copper-projection.md)及实际回流路径。重铺后重新配准，不跨版本复用多边形。结果含坐标和网名，保存在忽略目录。不能据此签核时序、阻抗、回流电流或 EMC。
