# ChatElectra 工程验收辅助程序

在仓库根目录运行。需要 Python 3.11+、Node.js 22+、构建好的扩展和可连接的 LCEDA Pro。本地 SQLite 记录每次运行的 ID、状态、开始/结束时间、报告 SHA-256 和故障原因。每次运行会打开独立的隐藏编辑器，只读当前用户工程之外的自制夹具，并在该夹具内测试写入。它会保存实际报告、输入参数、工具输出和该案例的画布，便于关闭编辑器后复查。

```powershell
npm --prefix extension ci
npm --prefix extension run build
python companion/chatelectra.py doctor
python companion/chatelectra.py run locked-guard
python companion/chatelectra.py run shared-corridor --native
python companion/chatelectra.py run blocked-channel
python companion/chatelectra.py list
python companion/chatelectra.py verify <运行ID>
```

- `doctor` 探测 Node、SQLite 知识索引与官方 MCP 传输。要核对正在打开的某块 PCB，使用工程 README 中带 session 和板 ID 的 smoke 命令。
- `locked-guard` 验证单网绕开锁线与封堵窗口。 `shared-corridor` 在同一个副本上检查共享通道的两网，`--native` 额外建立一份原生路由对照副本。 `blocked-channel` 在双层 PCB 上验证锁定铜环的不可达证明与基线恢复。
- `verify` 离线复核归档的验收字段、夹具摘要、报告以及已记录的截图哈希。重新测量实际 PCB 可以再次运行 `run`，每次都有独立工程和运行 ID。
- Windows 默认把记录保存在当前用户的 `%LOCALAPPDATA%\ChatElectra\runs`。可在子命令前加 `--runs <目录>` 切换存储位置。强制结束进程后，可能保留 `running` 记录；按日志和宿主状态核对那一次运行。未完成的记录会保留用于排查。

[双层不可达案例](../tests/cases/blocked-channel/README.md) · [共享通道实机记录](../tests/cases/shared-corridor/run.json) · [单网实机记录](../docs/evidence/route-selected-nets.json)
