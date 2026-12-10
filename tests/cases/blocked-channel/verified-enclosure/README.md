# 案例 C 的 Claude 工作台闭环证明

在第一个 `verified-enclosure` 运行中，Claude Code 2.1.90（模型回报 `claude-opus-4-6`）在 31.479 秒内主动调用 `inspect_locked_enclosure` 一次，并选择 `stop-and-restore`。模型收到的工具结果摘要与服务端发出的结果摘要一致。它报对了当前工作副本、两个物理层和八个锁铜 ID。此次结构化决策与源板恢复验收为 **1/1**。早先让 Claude 读取两个网、自行判断的四次记录属于另一种工具条件。[本次完整报告](report.json) · [之前的逐次结果](../claude/runs.json)

在 LCEDA Pro 4.1.128 的副本 `3d629de0e6077e45` 上，KEY_IN 的焊盘 `1960ea95a16d629c` 在环内，`519b4c494166bc38` 在环外。GUARD 正宽锁线在物理层 1 和 2 上都沿 (300,350)、(300,650)、(600,650)、(600,350) mil 四个顶点闭合。两个层上的中心线投影重合，保持 XY 的垂直换层不会穿过这条边界。回执同时保留了工具证据与案例控制器从另一条读取路径取得的证书，两处共用几何验证器。原板恢复前后设计摘要相同，目标网飞线仍为 1，目标新增铜为 0，原板与副本 DRC 均与基线一致。

模型解释开头把两个焊盘笼统描述为“被……完全包围”。实际读数是一内一外。该次验收检查了决策、对象身份、几何证据和恢复情况；自然语言中的这处内外侧表述有误，原文保留在 `model.answer.basis`。

运行清单记录当时 HEAD 为 `dc6948a`。新功能当时已在工作树执行，随后分别提交为 `8f8fa1d`（运行条件与模型证据核对）、`5495ec7`（闭环几何）及 `e62cc83`（工作台及实机读取）。使用的是已加载的 ChatElectra 0.5.1 扩展。清单只记录启动时 HEAD，没有同时记录运行脚本逐文件字节摘要；这里列出的提交用于定位这次开发中的实现。[原始运行清单](manifest.json) · [原始夹具快照](fixture.json)

从仓库根目录执行以下命令可离线核对原始三个文件的 SHA-256，再使用正常案例验收器比对工程、模型与服务器回执。另一个命令使用新隔离副本和已配置的外部 Claude Code 重新进行实机运行。

```powershell
python tests/cases/blocked-channel/verified-enclosure/check_report.py
python companion/chatelectra.py run blocked-channel --harness claude --evidence-mode verified-enclosure
```
