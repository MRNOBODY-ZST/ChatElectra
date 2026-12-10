---
name: route-selected-nets
description: 在嘉立创 EDA 专业版中，为一条已确认的普通双焊盘信号网，在给定层和矩形区域内规划避障走线，按用户意图在副本上落铜和验证。适用于 LED、按键等普通信号的候选或布线请求。只读断连诊断、差分等长和时钟审查另走相应流程。
---

# 在选区内为一条普通网布线

## 确定目标

从用户指定窗口或工程确认 session。通过官方 LCEDA MCP 调用 `external.chatElectra.bridgeInfo()`、`inspectBoard`。后续操作同时绑定 session 和返回的 PCB UUID。命令从含有 `extension/scripts/plan-selected-net.mjs` 的 ChatElectra 仓库根目录运行，源码路径与 EDA 工程路径可以不同。

确认精确网名、两个目标焊盘、允许写入的层和矩形。对于“选中的网”，先取 `inspectSelection` 并核对真实网名。用工程上下文、端点功能和 `inspectNetRules` 核对这是普通信号。若请求含多网、多端、差分、时钟、受控阻抗或长度匹配，指出具体专项约束及所缺证据。电气角色不清时先按只读方式检查。若只问“为什么没连上”，沿 `inspectNet`、`inspectNetRules`、`diagnoseConnection` 返回端点、冲突和未建模对象，在诊断处结束。

## 取得只读候选

下面以 PowerShell 参数数组示意。填入实际值，范围顺序为左、下、右、上，使用 PCB 原生坐标和 mil。矩形限定本次可写空间；层 ID 从当前 PCB 的已启用信号层读取。

```powershell
$routeArgs = @('--session', '<session>', '--board', '<pcb-uuid>', '--net', '<网名>', '--layer', '<层ID>', '--bounds', '<left>,<bottom>,<right>,<top>')
node extension/scripts/plan-selected-net.mjs @routeArgs
```

从 JSON 读取状态。遇到 `planned`，向用户或后续步骤交付网名、层、线宽、起终点、转折点、长度、基线标识，以及实际使用的规则与障碍。若用户要求先看方案，本次工作到此结束。

- `blocked` 表示在给定几何模型、窗口和搜索条件下未找到路径。报告卡住的位置或已返回的障碍证据。
- `budget-exhausted` 表示本轮搜索预算用尽。记录粒度与搜索上限；需细化或增加预算时使用 `--grid-mil`、`--max-states` 重新预览。
- `unsupported` 表示当前板况、规则或输入超出这版的建模范围。保留原因，转向指定对象的只读检查。

以上退出均保留已有铜。放宽窗口、换层、移动器件或拆除锁线会改变任务范围，根据工程师指定的新范围重新规划。

## 应用并独立回验

用户已经要求在副本完成该网时，直接沿用同一次预览的输入、`baselineId` 和候选。先在源板记录该网焊盘、飞线、受保护几何和完整 DRC 明细。为这次写入生成一个稳定的 `requestId`，保存它与 session、源板 UUID、基线的关联。

```powershell
node extension/scripts/plan-selected-net.mjs @routeArgs --apply --baseline '<baselineId>' --request-id '<requestId>'
```

如改变了网格、预算或其他规划输入，先取得新预览。基线漂移时回读源板。超时、部分执行或回执不明确时，先核对会话、副本 ID 和已有铜。同一插件激活期间重试，需要让源板重新成为活动页，再复用原基线、规划参数和 requestId。更换 session 或重新加载扩展后，先核对工程树中已有的副本。

成功回执应有 `copyId`、`geometryVerified`、`protectedRecordsVerified` 和 `saved`。在已保存副本上重新打开对应 PCB，核对两个目标焊盘、实际铜连通、飞线与完整 DRC。源板和副本按违规类型、网络、位置及涉及对象比较新增违规，同时回读源板和锁定对象。已有违规与新增违规分别列出；若只拿到数量或检查未跑全，注明缺失证据。报告源板和副本 UUID、网名、几何与 DRC 差异，并说明仍待核验的约束。
