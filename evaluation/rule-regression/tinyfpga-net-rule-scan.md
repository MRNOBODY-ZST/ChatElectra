# TinyFPGA-BX 的全板异网间距扫描

固定遮盖包 `28605b3290a933ecadd04c00f2d13f8bcc38d93c6f7271342bc9b741feb810b3` 的 LCEDA 导入结果包含 70 网、45 个器件、77 个过孔和一根待修复飞线。第二轮冻结评测中，LED 的 3 个 R1 和 3 个 R2 试次均在 `net-rule-scan-limit` 停止。普通规划器当时只接受最多 64 个网。导入令部分 KiCad 自动网名改变大小写，网名保真门槛另有差异。[导入原始记录](../holdout-native-import.json) · [冻结 R1 首次](../holdout-v2/tinyfpga-bx-r1/tinyfpga-bx-R1-deterministic-1.json) · [冻结 R2 首次](../holdout-v2/tinyfpga-bx-r2/tinyfpga-bx-R2-harness-1.json)

规划器沿用插件提供的 `inspectBoard`，从已取得的首个名称继续，以 offset 和最多 100 个名称取页。每页核对 PCB、工程、单位、偏移、总数、截断标记及排序，拒绝重名、漏页或归属变化。读取每个异网的规则时，宿主每个 MCP 请求最多顺序执行 8 次 `inspectNetRules`，逐网核对分配、表与四种铜对象间距。在规则齐全后才把最严的值用于扩大几何查询。该阶段预算为全板 256 网、总计 45 秒。预算耗尽报告 `budget-exhausted`，输入不完整报告实际缺项。[扫描实现](../../extension/scripts/foreign-rule-scan.mjs)

离线回放采用另一块已捕获的 Key-Gle 工程的真实网名、配置及规则分配，执行宿主模式的逐网规则程序。21 个网中的 20 个异网全部核对。另用同一真实间距矩阵构造 70、201、256 网测试，给末网分配更严的规则，每一组均找出 20 mil 并完整核对网数。70 网测试里，69 次异网规则读取经 9 个 MCP 批次执行，另外取一次剩余的 69 个网名。测试还覆盖归属不符、重复/截断、总预算超时与末网规则歧义。这些离线结果用于核验扫描行为，冻结六板成绩继续采用原有现场记录。[回放输入与测试](../../extension/src/foreign-rule-scan.test.mjs)

在同一冻结遮盖包的全新隐藏工程上，LCEDA Pro 4.1.128 与扩展 0.6.0 实测 LED 顶层预览用时 20.127 秒。两页共取 70 网，逐个检查全部 69 个异网，最严普通间距 3.937007874 mil，窗口内没有更严格的网级分配。读取到同宽的两个端点后，规划器在 `unmodeled-region-geometry` 停下，唯一剩余对象为 75 层的 `ie20ie35`。本次只读、零候选、零写入。[完整回执](tinyfpga-rules-live/tinyfpga-bx-R1-deterministic-1.json) · [回执摘要](tinyfpga-rules-live/diagnostics.json)

该图元归属无网的 J5 封装图形，类型为 Polyline。KiCad 源文件第 717 行的 `B.CrtYd` 轮廓从封装局部 (5.9,4.35) 到 (−5.9,4.35) mm，笔宽 0.05 mm。加上 J5 的位置 (149.851,102.8791) mm 并向四边扩展半个笔宽，得到 [143.926,155.776] × [107.2041,107.2541] mm。在宿主坐标反转 Y 并换成 mm 后，实际包围盒各边与之相差不到 0.2 nm。J5 的 6 个 SMD 焊盘在源中另以 `B.Cu B.Paste B.Mask` 记录。EDA 官方将 75 定义为自定义层 5；不同工程的同一编号可有不同用途。[冻结 KiCad 源 J5 封装](https://github.com/tinyfpga/TinyFPGA-BX/blob/27c97a36958cb65ee7529a5410650d07b9a1a3d2/board/TinyFPGA-BX.kicad_pcb#L675-L732) · [嘉立创 EDA 图层枚举](https://prodocs.lceda.cn/cn/api/reference/pro-api.epcb_layerid.html)

第二次从同一遮盖包导入，读取目标 PCB 全部原生图层及该封装子图元。75 层名为 `B.CrtYd`，类型 `CUSTOM`，状态 2（使用但隐藏）；76 为 `F.CrtYd`。物理信号层为 1、2、15、16。J5 子图元的 SDK 网名为 null，笔宽 1.9685 mil，原生路径是一段水平直线，与原封装对应。层类型和所属器件给出了装配使用的封装占位外框证据。其他自定义层及规则区域各有自己的用途。[图层、路径与区域现场回读](tinyfpga-imported-layer/tinyfpga-bx-R1-deterministic-1.json) · [官方图层类型](https://prodocs.lceda.cn/cn/api/reference/pro-api.epcb_layertype.html)

第三次在独立工程对同一遮盖包运行 R1。规划器检查了两页共 70 网，记录了 J5 在 `B.CrtYd` 上的无网子图元。它随后在膨胀障碍包围盒的端点检查处返回 `blocked / endpoint-obstructed`。19.647 秒内未生成候选或写入副本。源板有一条飞线、21 项 DRC，原导入的网名大小写差异仍然存在。[R1 回执](tinyfpga-courtyard-repair/tinyfpga-bx-R1-deterministic-1.json) · [试次索引](tinyfpga-courtyard-repair/runs.json)

旧区域回执里，候选的起点 (5912.53409448819, −4304.18437007874) 与同层同网直线 `ie1064` 的端点 (5906.692913385827, −4310.025551181103) 是两段最近点。中心距 8.260677535 mil，减去两段线宽各一半后，边距为 4.323669661 mil，比该板标称间距多 0.386661787 mil。规划器用两条有限线段及其圆头验证整段净距，检查 SDK 包围盒与线宽/端点的一致性，对相切或穿越继续保留障碍。[原生端点和线宽](tinyfpga-imported-layer/tinyfpga-bx-R1-deterministic-1.json) · [精确几何](../../extension/scripts/exact-segments.mjs)

第四次独立导入并运行同一顶层 LED 的 R1。28.786 秒内，从源 PCB `52caa9452ee66dee` 产生单独 PCB 副本 `da6018293f97541f` 并保存。规划回执记录 70 网、69 个异网、J5 的封装占位线和通过实距检查的 `ie1064`。独立重开后飞线从 1 变为 0，只增加一条宽 3.937 mil、长约 109.293 mil 的顶层 LED 直线，端点匹配冻结时遮盖的铜段。原记录无变化或删除，DRC 从 21 项变为 18 项，新增 0 项。此试次采用 `pcb-only`，DRC 总数变化不直接归因于补线。[实际铜段及全部验收字段](tinyfpga-exact-gap/tinyfpga-bx-R1-deterministic-1.json)

该试次的 `maskRestored`、`reopenedConnected`、`protectedRecords`、`noNewDrc` 为真。`nativeFidelity` 仍为假，导入前后的部分网名大小写不同，完整叠层、规则优先级、局部约束和全部几何尚未核实，因此严格结果仍为 `failed`。六板冻结的原试次维持原有成绩。[定向研究试次索引](tinyfpga-exact-gap/runs.json) · [源板导入检查](../holdout-native-import.json)

工作台使用 `board-with-schematic` 重复同一修复并独立重开，目标 LED 飞线 1 → 0，全板飞线 3 → 2。两条保留的 +3V3 飞线也存在于未遮盖对照。副本全板 DRC 为 19 项，`Import Changes` 仍保留；两项消失的违规分别属于这根 LED 铜线的两端。复制的 P1、P2 各有图框记录、0 个电气器件和 0 个引脚。上游原理图没有参与此次导入。[配对实测及复算命令](tinyfpga-paired-workbench/README.md)
