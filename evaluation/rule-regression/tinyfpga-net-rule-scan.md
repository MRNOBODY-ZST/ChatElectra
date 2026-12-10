# TinyFPGA-BX 的全板异网间距扫描

固定遮盖包 `28605b3290a933ecadd04c00f2d13f8bcc38d93c6f7271342bc9b741feb810b3` 的 LCEDA 导入结果包含 70 网、45 个器件、77 个过孔和一根待修复飞线。第二轮冻结评测中，LED 的 3 个 R1 和 3 个 R2 试次均在 `net-rule-scan-limit` 停止。普通规划器当时只接受最多 64 个网。导入令部分 KiCad 自动网名改变大小写，网名保真门槛另有差异。[导入原始记录](../holdout-native-import.json) · [冻结 R1 首次](../holdout-v2/tinyfpga-bx-r1/tinyfpga-bx-R1-deterministic-1.json) · [冻结 R2 首次](../holdout-v2/tinyfpga-bx-r2/tinyfpga-bx-R2-harness-1.json)

规划器沿用插件提供的 `inspectBoard`，从已取得的首个名称继续，以 offset 和最多 100 个名称取页。每页核对 PCB、工程、单位、偏移、总数、截断标记及排序，拒绝重名、漏页或归属变化。读取每个异网的规则时，宿主每个 MCP 请求最多顺序执行 8 次 `inspectNetRules`，逐网核对分配、表与四种铜对象间距。在规则齐全后才把最严的值用于扩大几何查询。该阶段预算为全板 256 网、总计 45 秒。预算耗尽报告 `budget-exhausted`，输入不完整报告实际缺项。[扫描实现](../../extension/scripts/foreign-rule-scan.mjs)

离线回放采用另一块已捕获的 Key-Gle 工程的真实网名、配置及规则分配，执行宿主模式的逐网规则程序。21 个网中的 20 个异网全部核对。另用同一真实间距矩阵构造 70、201、256 网测试，给末网分配更严的规则，每一组均找出 20 mil 并完整核对网数。70 网测试里，69 次异网规则读取经 9 个 MCP 批次执行，另外取一次剩余的 69 个网名。测试还覆盖归属不符、重复/截断、总预算超时与末网规则歧义。这些离线结果用于核验扫描行为，冻结六板成绩继续采用原有现场记录。[回放输入与测试](../../extension/src/foreign-rule-scan.test.mjs)
