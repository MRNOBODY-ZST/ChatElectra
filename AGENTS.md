# ChatElectra 开发约定

开发时按可独立验证的改动及时提交。一个功能、修复或文档更新完成后，检查本次差异，运行与改动相关的验证，再创建 Git commit。

每个提交聚焦一个目的，提交说明写清改了什么。只暂存与本次改动有关的文件。

## 通过 ChatElectra 操作嘉立创 EDA

Codex 和 Claude Code 是 AI 入口。在可信工程内使用项目的官方 LCEDA stdio MCP 配置。工具发现、调用示例和参数见 [工程桥接使用说明](README.md)。

先确认目标 session，调用 `external.chatElectra.bridgeInfo()` 和 `inspectBoard`。后续调用传回读到的 PCB UUID，按需取页。在当前工程内新增布线副本属于工程修改，执行前明确目标网与用户意图。产生一个 requestId 并在重试时复用。路由作业的 completed 只表示求解已结束，另查副本状态、连通性、DRC 和保护对象。
