# 焊盘与回流复查

用 [pin_paths.py](../scripts/pin_paths.py) 比较同一组引脚在两个布局里的位置和走线。适用于嘉立创 EDA 专业版 PCB 1.8 的两层板。按[安装步骤](route-audit.md#快速复核)准备 Python 3.10+ 和 Shapely 2.1.2。从工程根目录运行。

```sh
python3 .agents/skills/pcb-routing-style/scripts/pin_paths.py \
  evaluation/AgenticPCBDesignBenchmark/Results/L2A-CP2102-Run03/L2A-CP2102-Run03-PCB.epro \
  --pair U1.9 R9.2 --pair U1.25 R4.1 \
  --bypass U1.6 C4.1 C4.2 U1.3 --bypass U1.7 C2.1 C2.2 U1.3 \
  --project USB1.A6 U1.4 --project USB1.A7 U1.5
```

## 按问题选端点

| 问题 | 参数顺序 | 看什么 |
|---|---|---|
| 复位是否绕远 | `--pair 芯片复位脚 上拉信号端` | 焊盘中心距、边距、可追踪的导线长度、换层次数。换朝向后用同一对引脚比较 |
| 收发线是否绕到指示灯背后 | `--pair 桥接芯片引脚 串阻芯片侧` | 主支路和缓冲器的支路分别量。整网长度由 [route_audit.py](../scripts/route_audit.py) 汇总 |
| 供电和回流是否紧凑 | `--bypass 芯片电源脚 电容电源端 电容地端 芯片地脚` | 检查电源端是否更近、供电支线、两端接地导线、地孔间直线投影。多对电源脚逐组传参 |
| 顶层数据线下方是否跨槽 | `--project 起点焊盘 终点焊盘` | 投影所选路径的顶层导线。沿网内最大顶层线宽取包络，遇变宽和分支时对照原图元 |

每项可重复。地网默认 `GND`，用 `--ground` 指定其他地网。多板包用 `--pcb PCB/文件名.epcb`。用配套封装完整的 `.epro`，重铺并保存后再导出。对照报告中的 PCB 成员名和文件 SHA-256。

## 怎么读结果

- `centersMm` 和 `edgeGapXYMm` 分别量焊盘几何中心距和 XY 投影边距。两者都不含装配边界。换小封装时另查本体、焊接、丝印和实际净距。引脚标记会扩大外接矩形，按本体和焊盘轮廓复核局部空隙。
- `lineMm` 累加选中路径上的直线中心线，按层切分交叉点和 T 形分支。优先选中心投影落入焊盘的接入点，再按含端点偏移的路径长度选择。`terminalOffsetsMm` 单列接入点到焊盘或过孔中心的偏移，不含垂直孔长。`contactReview` 中的 `corner` 表示中心投影落在焊盘外、线段切过边角，`copper-edge` 表示靠线宽接触。回编辑器放大复查这些端点。
- `no-explicit-centerline` 或 `no-explicit-via` 表示导线图无法追到终点。单靠铜皮、两条线侧边搭接或盘内孔可能出现这种情况。去耦检查从顶层地焊盘沿可追踪的线找地孔。遇到共孔、缺孔、多个回流脚或热焊盘时，逐个核对实际接法。
- `inside` 表示投影落在保存的底层实填铜轮廓内，`marginMil` 给出到最近轮廓的距离。解析 `POURED` 的实填边界及挖空，按 10 mil 坐标单位还原，弧线离散弓高不超过 0.01 mil。投影越界或余量不超过 0.02 mil 标为 `review`。判定忽略边界描边、热焊盘辐条和其他同网铜的补充覆盖。
- 地孔间直线是检查回流的参考。看到 `review` 时先查槽、避让区、热连接或孤岛。结合连接检查、实际层叠和器件手册复查回路面积、阻抗及电流能力。布线完成后仍执行[副本验收](../../review-route-copy/SKILL.md)。
