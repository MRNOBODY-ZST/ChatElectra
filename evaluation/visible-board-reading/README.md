# 从可见 PCB 的同一帧读取网名

2026-12-11 在 TinyFPGA-BX 的已保存 LED 修复副本上，工作台通过官方 stdio MCP 调用可见 EDA 窗口中已安装的 ChatElectra 0.6.1。插件的 `captureBoard` 读取当前视口，工作台的 `capture_board_view` 向 Harness 返回原生 MCP 图像。两次读取均为同一张 1377 × 920、112774 字节的 PNG，SHA-256 为 `123f4455ae6337458cf900ac5ecca99a3841246baa4dac7e7d1442eaa9fb8b4c`。该视口展示 CLK 附近。题面、答案及参考帧于提交 `fe387a3` 冻结。[参考图](reference.png) · [题面与答案](case.json)

| Harness | 核对细红线数字 / 淡紫线网名 / 右侧 1 号焊盘 | 工具调用 | 严格验收 |
|---|---|---|---|
| Codex CLI 0.175.0 | 224 / CLK / +3V3，3/3 | 一次，28.034 秒含模型执行 | 未通过。进程退出 0，另有两个 `item.type=error` 事件，首轮记录只保留其类型，原因未知。[原始回执](codex.json) |
| Claude Code 2.1.90，claude-opus-4-6 | 224 / GND / +3V3，2/3 | 一次，12.323 秒含模型执行 | 未通过。中间线实际标注 CLK。[原始回执](claude.json) |

此题验证的是客户端能否从插件取得并读懂这一帧。工程电气判断仍用对应图元、所属网络或连接回读。两次模型调用各只有一份样本。

## 复现

在仓库根目录，先用工作台列出可见会话，读回板号，核对参考画面。保持视口，在各自已登录的 Harness 上运行以下命令，使用新的输出路径。脚本给模型的临时工程仅配置绑定该板的取图工具，比较图像哈希、答案、工具调用和异常事件。视口、窗口尺寸或渲染变化会影响精确哈希。

```powershell
python evaluation/check_visible_board_reading.py codex  <session> <boardId> codex-new.json
python evaluation/check_visible_board_reading.py claude <session> <boardId> claude-new.json
```

画面取自 TinyFPGA-BX 上游修订 `27c97a36958cb65ee7529a5410650d07b9a1a3d2` 的 LED 补线衍生副本，硬件与衍生截图沿用 CERN-OHL-1.2。[上游设计](https://github.com/tinyfpga/TinyFPGA-BX/tree/27c97a36958cb65ee7529a5410650d07b9a1a3d2/board) · [许可原文](../rule-regression/tinyfpga-electrical/kicad10-rescue/LICENSE.upstream) · [可见补线记录](../../docs/evidence/visible-led/README.md)
