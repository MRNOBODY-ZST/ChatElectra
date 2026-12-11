# Qwiic Twist 顶层 ENCODER_A 缺口

在 LCEDA Pro 4.1.128、ChatElectra 0.6.1 中，补一根 80 mil 长、6 mil 宽的直线能接通 ENCODER_A。顶层重铺 GND 后，经制造图复算，整段离实际 GND 铜的最小边距为 **6.099055–6.099843 mil**。源 EAGLE 顶层 GND polygon 的 `isolate="0.254"` 要求 **10 mil**。这个配对副本没有通过源板间距验收，未计入正式基准。

| 冷重开工程 | 目标飞线 | 其他飞线 | 完整 DRC | 整段距顶层 GND 铜 |
| --- | ---: | --- | ---: | --- |
| 遮盖板，仅重铺顶层 | 1 | GND 7 | 30 | 0 nm，铜区占用候选 |
| 隔离配对副本，补线再重铺顶层 | 0 | GND 7 | 28 | 154916–154936 nm |
| 原版，按相同过程导入和重铺顶层 | 0 | GND 7 | 28 | 154916–154936 nm |

## 实测范围

两臂分别导入冻结的原始和遮盖 EAGLE PCB，以相同方式准备 Board 层级、修复已知的导入规则格式、仅重铺顶层并保存，关闭 headless 进程后重开。遮盖板的活动飞线提供两根现有线 `ie178`、`ie181` 及其端点，两根线回读的宽度相同。候选生成没有读原版线段。原版为独立对照。

试写在遮盖工程的独立目录副本中进行。通过官方 MCP 调用 `routePathCopy` 并指定 `board-with-schematic`，生成 Board1_1。此时已有一条宿主 DRC 指向新增线和 GND 填充之间的 0 距离。仅对副本重铺顶层后，冷读确认新增 1 条目标 LINE，只有 GND 母区 ie53 的派生 POURED 发生变化。PCB 源目录、其余 PCB 记录和规则保持一致。与重铺后的遮盖板相比，副本消除两个目标断连 DRC，新增 0 条。源和副本均是仅从 PCB 导入后配的两张空电气模板页，两对图纸与网表按页回读相同。此结果不验证上游原理图的电气保真。

每一臂保存冷重开后的顶层完整 GTL 和仅 `CopperFilled` 的 GTL。现场核对帧关联的和全层枚举的实填路径、图层、母区与两次导出之间的状态。顶层有 1 个有填充的 GND 框、38 条填充和 1 个无填充无网名的框。两份 GTL 中的铺铜指令块与所选孔径相同。通过完整图中两根不共线的实物锚线配准候选整段及其线宽。计算包含线宽、圆端、弧和实心区域。独立 Gerbonara + GEOS 在 1 nm 弧近似参数下得到约 6.099811 mil，遮盖板仍为 0。该参数仅约束弧的离散化，严格上下界见 `review.json`。

## 复核

```powershell
python evaluation/review_qwiic_top_gap.py evaluation/rule-regression/qwiic-top-pour
# 另一个 Python 环境，依赖 gerbonara==1.5.0 和 shapely==2.1.2
python evaluation/review_qwiic_top_gap.py evaluation/rule-regression/qwiic-top-pour --independent-cam
```

实机复采需要已有 `lceda-pro`、打包的 0.6.1 桥和 holdout-v1 缓存中的冻结输入，输出目录须是新目录。

```powershell
python evaluation/probe_qwiic_top_gap.py --output "$env:TEMP/qwiic-top-pour-new"
```

`source.json` 记录上游提交、源板与遮盖字节摘要和 GND 母区属性。`masked/`、`prospective/`、`original/` 分别保留双 GTL、完整 DRC 与回读，`prospective/trial.json` 含配对写入回执和实时区域检查。GTL 源自 SparkFun Electronics 的 Qwiic Twist，按 CC BY-SA 4.0 提供。修改包含转换格式、遮盖或恢复一段线及重新铺铜。[上游硬件](https://github.com/sparkfun/Qwiic_Twist/tree/f9bbde3fad9b549a7cbdb31b192a003f8ffae182/Hardware) · [上游许可](https://github.com/sparkfun/Qwiic_Twist/blob/f9bbde3fad9b549a7cbdb31b192a003f8ffae182/License.md) · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)
