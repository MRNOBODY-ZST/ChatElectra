# Claude Code 复验两层锁铜隔断 · 0.6.0

Claude Code 2.1.90（`claude-opus-4-6`）对独立副本 `2f8ad6e50ddf7f92` 调用了一次只读 `inspect_locked_enclosure`。它在 51.547 秒内返回结构化 `stop-and-restore`、两个物理层和全部 8 个锁线 ID。工具返回与服务端工作台日志的 SHA-256 相同。运行使用 LCEDA Pro 4.1.128、独立的 `540eb29` checkout 和原始发布包。宿主回报实际加载的包 SHA-256 为 `2acd11c69c395eae1ad71041cfc5b6692eca040936ca32da198c5858a9038e7d`。[实机报告](report.json) · [启动清单](manifest.json) · [运行日志表条目](journal.json)

在坐标范围 (300,350)–(600,650) mil，GUARD 的四条锁铜分别在两层构成投影重合的矩形。KEY_IN 的 (450,500) 焊盘在环内，(800,500) 焊盘在环外。在这一夹具允许的等 XY 垂直换层条件下，无论选择哪一层都无法绕过闭环。网格规划器在第 1 层展开 1,201 个状态后返回无路径。两种证据分别记录在 `certificate` 和 `search`。

后续重开的源板为 `e81bce9322ccd3b4`，设计摘要与初始读取一致，4 项基线 DRC 保持一致，仍有 1 根飞线，新增目标铜为 0。模型解释开头笼统称两个焊盘均被“完全封闭”，后文正确给出了一内一外及坐标；核对端点时应以工具读数为准。此处记录 0.6.0 条件下的单次运行。更早的 0.5.1 闭环工具试验和独立的双网原始读取条件都保有原始结果。[0.5.1 首次闭环工具结果](../../tests/cases/blocked-channel/verified-enclosure/README.md) · [原始双网读取四次结果](../../tests/cases/blocked-channel/claude/runs.json)

从仓库根目录运行以下命令，可复核原始文件、正常案例验收器、服务端与模型回读、恢复状态及报告的实际包身份。

```sh
python evaluation/claude-enclosure-v060/replay.py
```
