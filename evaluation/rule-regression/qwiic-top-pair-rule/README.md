# 按网对恢复 Qwiic Twist 顶层 GND 与 ENCODER_A 的间距

LCEDA Pro 4.1.128 在覆铜计算时使用了指定网对的铺铜间距。按该规则修复的配对副本上，ENCODER_A 的 6 mil 直线距顶层 GND 实铜 **10.099213–10.100000 mil**。独立 Gerbonara + GEOS 复算为 10.099990 mil。未投影规则的同条件副本只有 6.099055–6.099843 mil。[未校准三臂对照](../qwiic-top-pour/README.md)

| 顶层真实重铺后，关闭进程再重开 | ENCODER_A 飞线 | GND 飞线 | 完整 DRC | 80 mil 候选或实线距顶层 GND |
| --- | ---: | ---: | ---: | --- |
| 遮盖板 | 1 | 7 | 30 | 0 nm，GND 占用未补的缺口 |
| 从遮盖板生成的配对副本 | 0 | 7 | 28 | 256520–256540 nm |
| 独立导入的原版控制 | 0 | 7 | 28 | 256520–256540 nm |

## 实际生效的规则

源 EAGLE GND 顶层 polygon 的 `isolate` 为 0.254 mm。导入板的通用安全间距表将 Track 对 Copper/Plane Zone 设为 0.1524 mm，实际有一个顶层 GND 覆铜母区 ie53。原版和遮盖两臂各在全工程目录副本中增加了一条 Safe Spacing 规则和一条网对选择器，关闭并重开工程核对。当前覆盖范围是这块板上顶层 GND 对 ENCODER_A 导线的源间距条件。全板所有网络和所有图元的 EAGLE polygon 隔离保真仍未验收。

1. 从当前 `safeClearance` 复制到 `Qwiic_GND_ENCODER_A_top`，使用原单位 mm，关闭默认标志，选择分层。
2. 两个物理铜层先复制同一份原矩阵。顶层仅改 `Copper/Plane Zone` 行、`Track` 列，从 0.1524 改为 0.254。底层及所有其余单元逐项与原矩阵相等。
3. `getNetByNetRules` 冷读到唯一的 Safe Spacing 网对，端点为 GND 与 ENCODER_A，各为单个 net。一般间距选择 `safeClearance`，铺铜间距 `copperRuleName` 选择新规则，内电层字段为空。既有规则配置、各网络赋值与区域规则均回读相等。
4. 仅重铺顶层，重新导出全层及 CopperFilled 两种制造图。三臂经配准的目标宽度均为 152400 nm。约束按网对、层和图元类别生效；添加同名顶层 GND 母区后须重新审视适用范围。

官方手册说明了网络对规则、分层间距和区域优先级。普通覆铜边框的公开修改字段包含覆铜类型、保留孤岛、边界几何与线宽。本实验通过命名间距和网对分配保存源值。[设计规则](https://prodocs.lceda.cn/cn/pcb/design-design-rule/) · [区域规则](https://prodocs.lceda.cn/cn/pcb/place-constraint-region/) · [覆铜边框数据](https://prodocs.lceda.cn/cn/format/primitives/pcb/pour/)

## 副本写集和对其他铜的影响

- 源遮盖板先提供活动飞线和两根等宽线端。新规则在该源上保存并冷读后，配对写入通过 `routePathCopy` 在独立的 Board1_1 上完成。对照前后的物理记录，只新增 1 条 ENCODER_A LINE，顶层重铺只更新原 GND 母区的派生 POURED。源与副本各有两张相同内容的空电气模板页；原上游原理图未导入。
- 对每一臂，分别和未投影规则的同类板核对全部制造图。按实际孔径定义解析工具选择后，GND 填充块以外的 Pad、Via、Track 绘制指令和所选几何完全相同。宿主可能重新编号孔径或增加未使用的孔径定义。
- 覆铜形状有整体变化。独立 GEOS 叠图估算，修复臂的顶层 GND 减少 **0.821755 mm²**，其中 **0.105099 mm²** 位于距任意 ENCODER_A 顶层导线边缘 25 mil 以外。遮盖臂减少 **0.883628 mm²**。实际导体变化的范围须从制造铜量取。
- 三臂各有 **162 条**其他有名且非 GND 的顶层直线。独立配准全部线段并与拓宽规则前的同类板对比，这些线到顶层 GND 铜的最小边距没有出现超过 **100 nm** 的变化。此检查只涵盖列出的直线与顶层 GND 之间的几何距离。GND 连通、回流质量、底层制造铜和整板制造资格需要各自的证据。
- 与配对源相比，副本消除两条目标断连 DRC，新增 0 条；最终仍有 28 条原有 DRC 和 7 条 GND 飞线。这是一项有额外规则投影的研发对照，冻结测试集的正式分数沿用原结果。

## 复算与复采

`review.json` 也逐根给出完整 ENCODER_A 顶层直线至 GND 填充的严格上下界。遮盖板的 7 根已有线和原版、修复副本各 8 根线均唯一配准到实际 GTL。修复板 8 根线中，最小的下界为 256517 nm，即约 10.09909 mil；80 mil 补线本身的下界为 256520 nm。此处计入所有已画直线的端帽，未把焊盘作为待量对象。

```powershell
python evaluation/review_qwiic_pair_rule.py evaluation/rule-regression/qwiic-top-pair-rule evaluation/rule-regression/qwiic-top-pour
# 以下两个独立 CAM 检查需要 gerbonara==1.5.0 和 shapely==2.1.2
python evaluation/review_qwiic_pair_rule.py evaluation/rule-regression/qwiic-top-pair-rule evaluation/rule-regression/qwiic-top-pour --independent-cam
python evaluation/check_qwiic_fill_change.py evaluation/rule-regression/qwiic-top-pair-rule evaluation/rule-regression/qwiic-top-pour
# 实机，重新导入并生成两组对照。需要本地冻结基准缓存和 LCEDA Pro。
python evaluation/probe_qwiic_pair_rule.py --output "$env:TEMP/qwiic-rule-new"
```

`review.json` 保存严格距离范围及写集，`independent-cam.json` 和 `fill-difference.json` 保存数值复算。各子目录保留独立回读和 GTL；`original/`、`masked/` 还保存修改前以及关闭重开后的完整规则配置、网对与网络分配。GTL 来自 SparkFun Electronics 的 Qwiic Twist，对原工程作了格式转换、规则投影、遮盖或补线，以及顶层重铺，按 CC BY-SA 4.0 提供。[上游硬件](https://github.com/sparkfun/Qwiic_Twist/tree/f9bbde3fad9b549a7cbdb31b192a003f8ffae182/Hardware) · [许可](https://creativecommons.org/licenses/by-sa/4.0/)
