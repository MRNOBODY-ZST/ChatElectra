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

## 自建实板格式夹具的断口回验

在两个焊盘各拉出一段 8 mil 的顶层线，旁边保留一段已锁定的异网铜。规划器 `fb13c76` 从宿主唯一飞线的两个导线端点读取 8 mil 线宽，核对当前层的 5–100 mil 原生规则后，在副本内增加一段 400 mil 长的直线。保存并重新打开副本后，飞线由 1 变为 0，完整 DRC 明细由 3 项变为 1 项，新增违规为 0。原有三段铜的 ID、网络、几何、宽度和锁定状态逐项相等；回开源板仍有 1 根飞线，原生设计摘要相同。剩余 1 项既有 DRC 明细计入结果。此为自建夹具的一次 LCEDA 4.1.128 实机结果。六块留出板另按冻结标准统计。[独立回执](trace-gap-native.json) · [生成与回验脚本](../trace-gap-regression.mjs)

```powershell
node evaluation/trace-gap-regression.mjs ./trace-gap-replay.json
```

**留出板后续复验。** Qwiic Twist 的 EAGLE 默认网络类宽度为 0，源板 `msWidth` 为 6 mil。原生导入时该层的 `minValue` 与 `defaultValue` 同为 0。评测器在临时工程以源板下限恢复最小线宽，并从剩余的目标网络铜读取唯一线宽，保存、重开后进入规划。R1 使用宿主飞线与已有两端铜，已通过板框、宽度、间距和端点检查。在 34.641 秒时因 `unmodeled-region-geometry` 退出，源板有 1 根飞线、43 项已有 DRC。独立查得两端线宽均为 6 mil，直连走廊与顶层 GND 覆铜边框 `ie53` 相交。仅凭覆铜边框不能推导导线到实际填充边的距离。本次未生成副本或新铜，也未取得留出任务的通过回执。[复验与规则转换明细](copper-gap/qwiic-twist-R1-deterministic-1.json) · [同一遮盖输入的区域回读](copper-gap/corridor-observation.json)

## 覆铜隔离规则的来源和精度

同一遮盖文件在 EAGLE 顶、底层各定义了一个四顶点的 GND 多边形。两者显式设置 `isolate="0.254"`、`width="0.254"`（单位 mm）及 `rank="2"`。按 1 mil = 0.0254 mm 精确换算，每个多边形局部隔离值为 10 mil。四个顶点描述铺铜边界。它们不能直接给出热焊盘辐条、填充岛或绝缘孔的轮廓。[冻结源版本及文件摘要](../holdout-v1.json)

Autodesk 的 POLYGON 命令参考将 `Isolate` 定义为覆铜到异网络、Dimension 层和相应 restrict 层物件的距离。局部值大于适用的设计规则或网类间距时取较大值，因此对这块板的 GND 填充与 `ENCODER_A` 铜边，应核验**至少 10 mil**。同网铜附近仍可能出现细缝。冻结的 EAGLE 9.4.0 文件给出普通线对线、线对焊盘和线对过孔 6 mil；另设 `slThermalIsolate=10mil`、`slThermalsForVias=0`。相同的数字分别作用于异网隔离和热焊盘，测距与热连接需逐项验收。[Autodesk Isolate](https://help.autodesk.com/cloudhelp/ENU/Fusion-ECAD/files/ECD-CLI-P.htm#isolate) · [源工程设计规则](https://github.com/sparkfun/Qwiic_Twist/blob/f9bbde3fad9b549a7cbdb31b192a003f8ffae182/Hardware/Qwiic%20Twist.brd#L4931-L4986)

源多边形省略 `pour`、`thermals` 与 `orphans`，Autodesk 命令的对应默认值为实心、为焊盘和 SMD 生成热连接、移除孤岛。GND 有 13 个引脚引用和 12 个过孔，且两只 GND 多边形分属不同铜层。信号层的覆铜优先级 1–6 中，数值较小的多边形优先，从较大数值的区域中扣除。此处依据现行 Autodesk 命令参考解释冻结工程的设置；原 EAGLE 引擎的实际填充仍需独立证据。[源多边形](https://github.com/sparkfun/Qwiic_Twist/blob/f9bbde3fad9b549a7cbdb31b192a003f8ffae182/Hardware/Qwiic%20Twist.brd#L5338-L5350) · [Thermals](https://help.autodesk.com/cloudhelp/ENU/Fusion-ECAD/files/ECD-CLI-P.htm#thermals) · [Orphans](https://help.autodesk.com/cloudhelp/ENU/Fusion-ECAD/files/ECD-CLI-P.htm#orphans) · [Rank](https://help.autodesk.com/cloudhelp/ENU/Fusion-ECAD/files/ECD-CLI-P.htm#rank)

同一临时 PCB 上的原生规则快照记录了 `ENCODER_A` 的 `Safe Spacing = default`。规则 `safeClearance` 的表 `1` 将 `Copper/Plane Zone` 行、`Track` 列储存在矩阵位置 `[7][0]`，值为 0.1524 mm，即 6 mil。它比源多边形的局部隔离小 4 mil。这个读数只覆盖普通间距表；现有快照无法证明覆铜专用配置、规则优先级及重填算法最终采用的间距。独立核验须读取实际填充边后测距，同时核对原始 10 mil 要求。运行 `python evaluation/verify_pour_spacing.py` 在本地冻结缓存上重算两个数值，覆盖规则与空单元格的测试可运行 `python -m unittest discover -s evaluation -p test_pour_observation.py`。[原生间距矩阵与目标网选择器](copper-gap/spacing-snapshot.json) · [独立计算脚本](../verify_pour_spacing.py)

嘉立创 API 将覆铜边框和计算后的填充分开。通过边框的 `getCopperRegion()` 取得填充记录，经 `getState_PourFills()` 读取子区域的填充标志、线宽和复杂路径。复杂路径用 nonzero 绕组规则组合子路径，判断孔洞需要保留路径方向。API 包 `@jlceda/pro-api-types@0.4.33` 的此接口未提供逐热焊盘连通结论或“与当前板修订一致”的令牌。是否有可用的填充、重建后是否持久化均须在对应宿主单独验证。[关联填充](https://prodocs.lceda.cn/cn/api/reference/pro-api.ipcb_primitivepour.getcopperregion.html) · [填充子区域](https://prodocs.lceda.cn/cn/api/reference/pro-api.ipcb_primitivepoured.getstate_pourfills.html) · [复杂多边形](https://prodocs.lceda.cn/cn/api/reference/pro-api.ipcb_complexpolygon.html)

再次从同一 SHA 的遮盖源板导入，LCEDA 4.1.128 的 `pcb_PrimitivePoured.getAll()` 返回空数组。GND 的顶层边框 `ie53` 和底层边框 `ie52` 都是 solid、优先级 2、关闭保留孤岛；两个边框的 `getCopperRegion()` 均无返回对象。另一个未分配网络的顶层边框也没有关联填充。只读检查确认当前源画布没有可供测距的填充几何。实际 10 mil 隔离、开窗轮廓和热焊盘连通性仍待验证。在这个直接导入的工程尝试原生副本时，尚未取得可用副本，未执行重建或新增任何走线。脚本默认仅读取临时导入的源板；加 `--try-native-copy` 可复验回执记载的副本阶段，保留实际停点。[源画布与副本尝试回执](copper-gap/poured-native.json) · [宿主探针](../probe_poured.py)

```powershell
python evaluation/probe_poured.py ./new-qwiic-pour-observation.json
```

整工程副本试验使用 `python evaluation/probe_poured.py ./new-qwiic-rebuilt.json --whole-project-copy`。转换会话结束后逐文件复制导入目录，核对路径与内容的整体 SHA-256，随后只打开副本的 `.eprj3`。重建之前、之后以及副本关闭后都会回查源目录。回执的 `copyBefore`、`copyAfter`、`copyReopened` 分别是导入、重建、保存后新开会话的观测。比对关联的覆铜填充记录与全板填充清单，从原生飞线取得现有两段铜的端点与宽度。取得该板坐标、单位及轴向配准，且轮廓均为可复核的闭合折线时，按完整子路径的绕组计算与圆端线段的铜边距离；复合弧、开放路径、带轮廓线宽或关联不完整时保留 `unknown`。GND 飞线和引脚清单用作连通性观测，单个焊盘的热辐条仍需从实际几何验证。[覆铜轮廓计算](../pour_contours.py)

**LCEDA 4.1.128 整工程副本实测。** `rebuildAllCopperRegions()` 实际产生顶、底两层 GND 填充。保存并关闭工程，在新的隐藏会话从磁盘重开后，顶层仍有 38 条子区域记录（11 条实心、27 条描边，SDK 原始宽度值为 1），底层仍有 10 条（3 条实心、7 条描边，SDK 原始宽度值为 1）。这份 Qwiic 回执没有同版光绘的孔径配准，描边原始值的物理单位仍待核验。源工程目录的 5 个文件及目录项在五次校验中的摘要均为 `9ffb22096aeb80c8ea206fc0be4672004af786a479eef5b3dd9f241dd60d21b3`。该次实验未添加导线，目标网仍有一条飞线。GND 在三次观测中均找到 13 个组件引脚，其飞线数为 24 → 0 → 0。[实机分阶段回执](copper-gap/rebuilt-project.json)

顶层回填包含 41 条子路径、271 个 `ARC` 和 211 个 `L`。底层包含 15 条子路径、118 个 `ARC` 和 71 个 `L`。保存前后子区域类别、宽度、子路径数量与命令计数保持一致；逐条比较原始路径摘要，顶层 31/38、底层 7/10 相同。其余差异尚无法区分表示顺序、坐标舍入和实际几何变化。实心和描边记录共同参与成铜，子区域条数无法确定电气孤岛数量。现有折线测距器对两段已有 ENCODER_A 铜返回 `unknown`。单个焊盘的热辐条、间距是否达源端 10 mil，以及整个 PCB 的导入保真度仍未取得通过证据。
