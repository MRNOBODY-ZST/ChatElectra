---
name: review-route-copy
description: 验收嘉立创 EDA 布线副本。适用于工程师询问已保存的结果是否连通、哪些 DRC 是新增的、锁定对象是否保留，以及要求复核一次布线回执。
---

# 验收布线副本

从用户任务和该次回执取得源板与副本 UUID、目标网与端子、允许修改的层和区域。读原板前取 `bridgeInfo`、`inspectBoard`，绑定 session 和板身份。核对授权写集、基线和当前版本；源板在改线后又被编辑过时，应使用当时留存的原板证据，并说明差异。

## 对同一次检查取全量明细

从仓库根目录运行以下命令。第一条在源板为活动页时运行；第二条在已保存、重新打开的副本上运行。快照写到指定新文件。若手头已有同一基线的快照，可直接比较。该脚本连接官方 LCEDA stdio MCP。

```powershell
$audit = '.agents/skills/review-route-copy/scripts/drc-snapshot.mjs'
node $audit capture --session '<session>' --board '<source-uuid>' --out './before.json'
node $audit capture --session '<session>' --board '<copy-uuid>'   --out './after.json'
node $audit compare --before './before.json' --after './after.json'
```

比较保留同类违规的重复次数，按规则、类型、图层、对象、位置和间距识别新增与消失项。即使两板总数相同，也可能增加了另一处短路。`no-new-drc` 仅描述相对于该基线的 DRC 增量；一并报告 `remaining`。`inconclusive` 时核对失败项、快照时间、版本和工程身份。对象 ID 改写会妨碍对应，将成对的新增/消失结果返回现场确认。

## 从落盘铜路核对工程意图

对每个目标网调用 `inspectNet`，分别翻完几何和飞线页，检查 `ratlineCalculation`。按物理层和铜形核对路径从正确焊盘连接到目标焊盘，合并或拆分的共线段按几何覆盖比较。在多层工程中考虑过孔跨层范围和铜区回填，缺少这些数据时指出哪段连通尚待复核。宿主可能暂留旧飞线，保存状态由回执 `saved` 核实，重开前先处理工程师未保存的编辑。

核对源板、副本的非目标铜、锁线、焊盘和器件。激活副本时以其 UUID 绑定后续读取。报告源/副本身份、目标端子、最终层/宽/长、飞线数、受保护对象的具体变化、DRC 残留或新增项，以及未覆盖的工程约束。已留存的报告可直接离线审查；缺少独立回读时，明确引用的是哪项已有证据。有关保护对象或宿主版本的依据可按需 [检索工程知识库](../lookup-pcb-knowledge/SKILL.md)。[单网实机验收样例](../../../tests/cases/locked-guard/README.md)
### 原理图端点与 PCB 副本

需要确认网表一致时，从同一源工程分别读出原理图和源 PCB 的 JLCEDA 网表，再按器件 Unique ID、位号、料号、封装、脚号与网络比对。在 4.1.128 中要遍历 `components[uniqueId].pinInfoMap[pinNumber]`。打开多个 PCB 后，官方接口有时返回多份结果，先核对每份结果对应的签名；最终仍要绑定活动 PCB UUID，直接从每个封装的物理焊盘读网。保存重开后的独立副本可能缺少同板原理图，若只有副本 DRC 中的 `Import Changes` 消失，应报告源板原始违规与独立逐脚核对结果。具备配套原理图时，另收集 `sch_Drc.check(true,false,true)` 的全部错误和警告。[44 器件、88 端点的实机案例](../../../tests/cases/eco-4l/bank/README.md)
