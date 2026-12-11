# Claude Code 两层 MCU 改板回执

在嘉立创 EDA Pro 4.1.128 的独立工程上，Claude Code 2.1.90 读取布局 Skill 和每轮宿主观测，选择 R1–R8 整组的 X 偏移。三轮的终态都返回结构化数值，CLI 报告模型为 `claude-opus-4-6`。工程由官方 MCP 和 ChatElectra 0.6.0 执行移动、求解、落盘和回读。[原始报告](report.json) · [宿主事件](output/progress.jsonl)

| 偏移（mil） | 候选副本 | 布局间距冲突 | 模型耗时 |
| ---: | --- | ---: | ---: |
| 0 | `ac93cd381669285f` | 1 | 8.921 s |
| +80 | `3739ce9fff4a67ea` | 2 | 13.788 s |
| −45 | `58aa0c91eb36946e` | 0 | 29.159 s |

选定第三个布局后，宿主保存并重开布线副本 `09bb6257a185c6a9`。16 条目标网均通过焊盘与铜接触检查，目标铜共 48 段、6257.98 mil、0 个过孔。源板 `5eff9f6b263863ea` 的设计哈希与回读一致。宿主详细 DRC 从 33 项降至 0 项，其中 32 项为连接检查，另有 1 项源板 Import Changes / Netlist Error。这项网表差异在 PCB-only 副本上的消失不能证明源板完成原理图同步。布局检查开始到导出完成约 103.2 秒，包含本次宿主会话启动。[布局前](output/before.png) · [重开后](output/after.png) · [实际装配坐标](output/assembly-board.json)

从仓库根目录运行离线复核，需要 Python 3.11 或更高版本。

```sh
python evaluation/claude-mcu/replay.py
```

此命令逐字节核对 12 份原始产物，再检查三轮模型决策与 DRC、进度记录、两份宿主报告、图片、Gerber 和钻孔、25 个位号的 BOM 与贴片数据。期望报告 SHA-256 为 `0cf7cf05918c8b7c1088978e4183469f5c9279c614ec594f6f99917589fa9ba6`。原始产物使用路径专属 Git 属性保留输出字节。该目录归档一次独立试验，绝对工程路径和本机账号信息留在本机运行池。[文件摘要](sha256.json) · [运行清单](manifest.json)

重新运行实机评测时需已配置 Claude Code CLI 和嘉立创 EDA Pro。每次运行都会新建本地专用工程，在终端输出实际 run ID。离线回验可以直接使用该 ID。

```sh
python companion/chatelectra.py run mcu-2l --harness claude
python companion/chatelectra.py verify <run-id>
```
