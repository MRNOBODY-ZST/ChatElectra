# 多段板框的独立回归

规划器提交 `8035070`。六块板的固定源版本、SHA-256 和许可见[留出输入清单](../holdout-v1.json)。对原始文件按冻结协议只遮盖目标线段，用嘉立创 4.1.128 的原生导入器分别生成临时工程。本目录保存六份导入后的 `.epcb2` 板框记录；其中仅含板边坐标、类型和宽度。[原生板框清点](imported-outlines.json)

| 遮盖板 | 导入记录 | 几何分类 |
|---|---:|---|
| Qwiic Twist | 4 | 四条直边组成矩形 |
| MOSFET Translator | 4 | 四条直边组成矩形 |
| BMP280 | 8 | 四条直边和四个 90° 圆角 |
| Si5351 | 8 | 四条直边和四个 90° 圆角 |
| TinyFPGA BX | 1 | 单条多顶点路径组成矩形 |
| ESP32-PoE | 1 | 带凹口的多顶点路径 |

规划器支持单个闭合、无自交轮廓，总边数上限为 256。直边可以跨记录、无序或反向，端点必须精确匹配。多段坐标支持至小数点后六位 mil；已有轴对齐原生矩形保持原行为。弧段须为横纵偏移绝对值相等的 90° 小弧，且其包围盒与相邻边只在公共端点接触。规划时为每条斜边和圆角预留整个轴对齐包围盒，再加板边间距、轮廓半线宽与走线半宽。因此某些在真实轮廓内可布的窄道会被保守封住。多环、内孔、悬空断口、分叉、自交、无法辨识的曲线和超限几何返回 `unsupported`。离散网格搜索本身仍有预算上限。

**Qwiic Twist 原生 R1** 使用同一遮盖文件。初次按磁盘标签 `BOARD_OUTLINE` 匹配，在编辑器内仍返回 `unsupported-board-outline`。再查活动画布发现，板框层 11 上相同的四个对象在 `getDocumentSource()` 中使用 `polyType: NORMAL`。加入该表示并核对闭合轮廓后，试验用时 27.074 秒，记录 1 根待连飞线、已有 DRC 76 项。下一项拒绝为 `ambiguous-width-or-spacing`，没有生成铜线或副本。后一次试验使用了当前评测器的 EAGLE 过孔规则转译，细节保存在其回执；两次结果均独立于冻结的 54 个槽位。[首次活动画布回执](qwiic-twist-R1-deterministic-1.json) · [识别原生标签后的回执](host-normal/qwiic-twist-R1-deterministic-1.json)

复验时使用新的输出目录：

```powershell
python evaluation/run_native.py --board qwiic-twist --mode R1-deterministic --trials 1 --out ./qwiic-outline-replay
npm --prefix extension test -- src/board-outline.test.mjs src/plan-selected-net.test.mjs scripts/multi-net.test.mjs
```
