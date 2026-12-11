# 原生布线期间更换官方 MCP 进程

2026-12-11 在 LCEDA Pro 4.1.128、ChatElectra 0.6.0 的两个独立测试会话内，首个 stdio 客户端提交作业并读到 `running`，关闭其 stdin 并等待官方 MCP 子进程退出，然后才启动另一个官方 MCP 子进程。第二进程向同一编辑器会话重发原始请求，两次均读到原来的作业仍在 `running`，随后取得 `completed`，保存并重开同一 PCB 副本。

| 实验 | 起点 | 更换客户端后的结果 | 工程读回 |
|---|---|---|---|
| [1](native-route-reconnect-1.json) | 原始 MCU 布局 | 创建副本时 `COPY_DIFFERS`，未取得作业号 | 未完成 |
| [2](native-route-reconnect-2.json) | 重新生成 MCU 输入 | 准备期间 45 秒调用超时，未取得作业号 | 未完成 |
| [3](native-route-reconnect-3.json) | 已验收的 −45 mil 串阻列位 | 同一 `requestId/jobId/copyId`，保存成功 | 16 网均连通，43 段，6074.26 mil，0 过孔，0 DRC |
| [4](native-route-reconnect-4.json) | 同样的输入，另开隔离会话，按提交 `b35111c` 复跑 | 同一 `requestId/jobId/copyId`，保存成功 | 16 网均连通，44 段，6097.76 mil，0 过孔，0 DRC |

第 3、4 次输入均为已验收 A 工程的临时整目录副本。实测选用该工程中的未布布局板，两次起点都还有 16 条登记飞线、32 项 DRC。探针复核 25 个器件的姿态、每个焊盘的网络和目标飞线清单。每个会话重新创建唯一的路由副本，重开后全板飞线为 0。对每个目标网，用保存的铜几何和焊盘形状建立分层连通图，验证两个预期端子和所有该网铜段均在同一分量。非目标铜、支撑电源、孔、器件等受保护记录哈希相同。再次重开源板后，设计哈希与运行前相同。[A 冻结运行记录](qualification-v060.json)

对两个成功实验可离线重算。复核器核对事件顺序、作业回执、板集合、DRC 和记录摘要，并用归档的实际铜线和端子重建连通图。保护摘要是实机采样的两份哈希，原生完整工程未包含在这两份 JSON 内。

```powershell
npm ci --prefix extension
node evaluation/review-route-reconnect.mjs docs/evidence/native-route-reconnect-3.json
node evaluation/review-route-reconnect.mjs docs/evidence/native-route-reconnect-4.json
```

若需亲自在宿主上复验，生成并成功跑完案例 A 后，把含有 `input/case-input.json` 与 `output/report.json` 的运行目录传给探针。它会复制输入到独立临时目录，按原验收回执选取布局板 UUID。输出文件须为新路径。

```powershell
node evaluation/probe-route-reconnect.mjs .\reconnect-local.json 'C:\path\to\accepted-mcu-run'
node evaluation/review-route-reconnect.mjs .\reconnect-local.json
```

这项结果覆盖客户端传输中断期间同一编辑器与扩展实例对原生作业的接管。编辑器进程、扩展运行时或主机重启后能否恢复作业仍待测试。测试使用隔离会话内激活的发布包入口。JSON 中的工程质量来自独立落盘回读，路由作业本身的 `verified` 仍为 `false`。作为路由源的布局板是 PCB 副本，零 PCB DRC 的结论限定于本次原生检查范围。
