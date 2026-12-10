# Codex 读取真实 PCB 并预览一条 LED 网

2026-12-10，Codex CLI 0.175.0 使用本机配置的 `gpt-6.2-astra` 完成一次中文预览任务。夹具为 `locked-guard` 的独立隐藏 PCB，宿主为 LCEDA Pro 4.1.128，插件为 v0.2.0 打包入口。模型收到单网名称、板与会话身份、层、允许窗口及 Skill 正文。输入中没有候选点、长度、线宽和基线哈希。

## 结果

| 可复核项 | 本次记录 |
|---|---|
| Codex JSONL 中完成的工具调用 | 1 次 `routing_eval.preview_locked_guard`，耗时 23.06 秒为整个模型会话的墙钟时间 |
| 活动板 | `6a4b8defa20af6a2` |
| 目标与可写区域 | `LED_SIG`，顶层，`(100,300)–(900,700) mil` |
| 模型回报的候选 | `(200,500) → (300,600) → (700,600) → (800,500)`，线宽 10 mil，长度 682.842712474619 mil |
| 模型回报的 baselineId | `3713991ea9f2211428958880e1b2b69b249fd06b0dbc644bac04343ca707bc6c` |
| 源板原生内容摘要 | 前后均为 `afb05dd683a83ae0fca50d5f50444bb5523a23b1090ab0551113f4bbc4a2f44f`，新增副本 0 |

验证器从子进程 JSONL 确认实际工具调用，取得规划脚本独立记录的 JSON，再比较模型回报的拐点、线宽、长度和基线。另用 LCEDA 原生 API 核实两个端点与焊盘中心重合，从坐标重算路径长度，并核对源板原生记录及工程文档数。夹具身份和基线每次运行都会重新生成。

## 复现

从仓库根目录运行，需 Python 3.11+、Node.js 22+、可用的 Codex CLI 模型账户和已打开的嘉立创 EDA Pro。

```powershell
npm --prefix extension ci
npm --prefix extension run build
python .agents/skills/route-selected-nets/evals/check_live_preview.py
```

评测器在临时目录生成自有 PCB，把编译入口加载到这一个隐藏会话，运行结束后关闭该会话。为本次模型调用提供的 stdio 工具只接受空参数，只能对该板、该网及给定窗口运行只读 `plan-selected-net.mjs`。规划脚本仍通过嘉立创官方 MCP 读板。模型子进程使用只读沙箱，关闭 shell 工具。这一测试适配器仅用于复现实验，插件安装配置无需增加服务。

**覆盖范围。** 此例验证了在显式提供 Skill 和工具的条件下，真实模型能调用已有规划器并正确回报宿主结果。直接从桌面附带的 Codex 子进程调用普通只读 shell 时，本次环境报 `app runtime provisioning service is unavailable; refusing helper fallback`；正式版 CLI 的同模式 shell 检查也遇到该错误。独立的布线基准负责验证副本写入、保存重开及 DRC。
