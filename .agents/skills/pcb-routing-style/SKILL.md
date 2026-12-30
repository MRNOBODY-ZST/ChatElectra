---
name: pcb-routing-style
description: PCB 布线、预留走线、局部改线和验收。比较横平竖直的路径、绕行和过孔代价，量斜段、查实填铜与回流。
---

# PCB 布线风格与几何复核

整板检查所有网络和铜层，包括地、电源和分支。局部只改授权范围，邻网参与避障。只读审查不改板。整板启动先确认[工艺与 DRC](../plan-pcb-fabrication/SKILL.md)，改已有板保留基线，分清预览、已写副本和重开实物。

## 先判断哪些条件会改变路径

- 对照原理图、引脚功能、[适用原厂示例](references/example-layout.md)。用 `inspectNetRules` 核对目标网与局部例外，`inspectRegion` 取完实际焊盘、铜和障碍。确认载流、压降、间距和回流后再比形状。
- [高速、差分、时钟和射频](../review-highspeed-layout/SKILL.md)优先保证参考面、耦合、阻抗与时延，允许必要斜段或圆弧。[Type-C](../review-highspeed-layout/references/usb-type-c.md)分别查数据对、CC、保护链和 VBUS。[开关电源](../review-switching-power-layout/SKILL.md)先收紧高频电流环路。
- 主功率先画连续铜区。新建或重做铺铜时同网焊盘、过孔默认直连，内电层单核。发散仅限有原厂、装配或用户依据的焊盘，记录位号、理由和验证。
- 成束绕行先查[脚序、旋转和背面空间](references/layout-decisions.md)。允许改位时按[功能组试排](../place-interface-group/SKILL.md)处理接口、晶体和短支路。报告原理图、封装或机械冲突，不为顺线自行换脚。

布线前和重开验收按[障碍、分流与盘边检查](references/route-checks.md)核相同物理端点。涉及换层、BGA 或窄铜时另查[孔列与回流出口](references/via-checks.md)，供电或旁路要从[两个起点追铜](../design-power-supply/references/return-paths.md)。

普通双端网预览报 `endpoint-obstructed`，若旋转焊盘等矩形包络可能挡住端点，可用 [route_probe.py](scripts/route_probe.py) 在同版 PCB 1.8 导出上[按实际铜形离线复查](references/route-audit.md#端点被包络挡住)。不产生写入基线。

## 普通走线尽量横平竖直

优先从焊盘中心水平或竖直引出，主干平行，短 45° 转角。预览时同时试斜出。比较实际支路和整网的线长、折返、拐点、换层、邻网通道与回流。保留能避开焊盘、减少折返或保护关键路径的斜出，说明障碍和取舍。不要为对齐增加绕行或过孔。

## 用同一端点比较，重铺后验证

下表为 PCB 1.8 离线复核。改线前和保存重开后使用同样的网、焊盘对、搜索参数和完整导出。双层算法不外推到多层。缺模型、截断或搜索预算用尽时记录未知。

| 要回答的问题 | 工具与判据 |
|---|---|
| 短的是哪条支路 | 用[焊盘路径](references/pin-paths.md)分开看芯片到首个器件、灯支路和整网。去耦检查供电脚、电容两端和对应地脚。双层按[地铜回路](references/copper-audit.md#去耦回地路径)量平面绕行、换层点与代价 |
| 哪些线或孔可以改 | 按[绕行与过孔分析](references/route-audit.md)运行 `route_audit.py`。逐个指定已核普通网 `--signal-net`，省略时只清点。先查同层受阻点，再试整段重走和允许的邻网调整。分支、回流孔和功率阵列须另核。独立候选的节省量不能相加，组合后重新查净距与连通 |
| 铜区实际接上了吗 | 同网焊盘和过孔默认[直连](references/layout-decisions.md#铜区和导线只承担各自需要的连接)，单核内电层和局部例外。双层用[实填铜检查](references/copper-audit.md)查重复导线、圆头外凸与缩颈。有同版 Gerber 时加 `--gerber`，逐孔核两面接铜与独立孔环。先查支路、采样、热与载流用途，再在副本试删和重铺 |

## 走线角度统计

在线按 `inspectBoard` 枚举，逐网读完 `inspectNet` 分页，按 ID 去重。离线可对 `.epro` 或 `.epcb` 运行[角度统计](scripts/trace_style.py)，从仓库根目录执行。

```sh
python3 .agents/skills/pcb-routing-style/scripts/trace_style.py board.epro \
  --special-net USB_DP --special-net USB_DM --long-mm 2
```

换成板上真实网名。多板用 `--pcb`，局部重复 `--net`，自动网名如 `'$1N39'` 要防 shell 展开。脚本按 LINE 逐段统计，未指定的网归 `general`，显式指定的归 `special`。用 `review`、`deviationMil` 复查端点偏差。另核连续共线段、零长度和未量圆弧，空报告不能判通过。

按[副本验收](../review-route-copy/SKILL.md)分别报告连通、DRC、保护对象、几何及未验证项。普通和专项网各列最长斜段的网、层与位置，超过阈值的数量、非标准角度和保留理由。默认 2 mm 只用于筛查。
