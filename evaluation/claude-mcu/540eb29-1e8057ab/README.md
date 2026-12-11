# Claude Code 两层 MCU 改板复验 · 540eb29

这次从已提交的 `540eb29c5654f80f77a64b54da5fc5daf3456b29` 独立 checkout 启动，开始和离线复核时均确认没有工作树改动。与同批案例 C 使用同一 checkout。宿主 LCEDA Pro 4.1.128 实际加载 ChatElectra 0.6.0，回报包 SHA-256 为 `2acd11c69c395eae1ad71041cfc5b6692eca040936ca32da198c5858a9038e7d`。Claude Code 2.1.90 报告的模型为 `claude-opus-4-6`。三轮都通过结构化数值输出选中测试过的偏移。[实机报告](report.json) · [运行清单](manifest.json) · [同版本案例 C](../../claude-enclosure-v060/README.md)

| R1–R8 横向偏移 | 实测候选副本 | 详细 DRC 间距冲突 | 模型耗时 |
| ---: | --- | ---: | ---: |
| 0 mil | `8d33c88f0edd1b7f` | 1 | 59.423 s |
| +80 mil | `202a02930152db7c` | 2 | 8.868 s |
| −45 mil | `c546a4ca2c43097a` | 0 | 17.396 s |

源板 `04966837ec949da8` 保持原设计摘要。选中第三个布局后，宿主在另一份 PCB `8d2aa12eced484e5` 上布线、保存、重开并验证。8 个串阻完成移位，16 个目标网有实际连通的铜，合计 44 段、6097.76 mil、0 个过孔，飞线 16 → 0。全板详细 DRC 33 → 0，新增 0 项。原板有一项 Import Changes / Netlist Error；由于布线结果为 PCB-only 副本，该项消失不能证明原理图已同步。独立制造复核覆盖全部 25 个位号，读到 32 条金属化钻孔记录和 4 条非金属化钻孔记录。控制器从启动至导出耗时 138.582 秒；从创建工程到 CLI 全程结束为 172.526 秒。[前后事件](output/progress.jsonl) · [布局前](output/before.png) · [保存重开后](output/after.png) · [运行日志条目](journal.json)

从仓库根运行以下命令，用 Python 3.11 或更高版本重验 12 个原始文件、宿主与模型动作、恢复的工程约束及制造输出。期望报告 SHA-256 为 `0ef8919006dceff60541df7dad7f8ea8a76de70e65d62469df4e84172dd68bde`。本次与此前 Claude A 试验使用两份独立生成的同规格工程。两次都选择了相同列位，原生路由器生成的线长和线段数有所不同。[原始文件摘要](sha256.json) · [前一次运行](../20261211-81580d73/README.md)

```sh
python evaluation/claude-mcu/replay.py --run 540eb29-1e8057ab
```
