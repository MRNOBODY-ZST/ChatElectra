# Claude Code 实测四层板双方向改位与换线

同一块 44 器件、88 焊盘的低速数字转接板接到两条不同的中文台架指令。每个方向启动一个独立的 Claude Code 2.1.90 进程。从模型侧收到的 `inspect_placement_group` 请求与成功返回按工具调用 ID 配对，再与本地工作台的开始、成功返回日志核对。该模型入口只暴露这一项工程读取。两次实测各读一次源板 `21fd448f4f195ca0` 的 J1、J2、R1、R2，获得各自的原生 ID、位姿、锁定状态和两个焊盘的网名与绝对坐标。两次终答均为 CLI 的 `structured_output`，CLI 报告的模型均为 `claude-opus-4-6`。[东北模型回执](output/model-north-east.json) · [东南模型回执](output/model-south-east.json)

模型提供 J2、R1、R2 的绝对位姿，以及 TX/RX 各自的 DUT、RACK 四条支线。源板 J1 保持锁定，J2、R1、R2 分别从 (1160,380)、(690,330)、(690,430) mil 移动，保持 90°、0°、0° 朝向。每个方向重新绑定同一源板，宿主预检、预览、创建布局副本，再按接口几何生成替换路径。每份最终板均移去 4 条旧线，写入 8 段顶层铜线，新增 0 个过孔。[宿主回读、原始工具观测与实际改铜](output/bank-report.json)

| 台架出口变化 | 重开后 J2 / R1 / R2 坐标，mil | 改位后 → 换线后 DRC 项数 | 模型决策 / 本方向执行耗时 | 最终 PCB UUID |
| --- | --- | --- | --- | --- |
| 向右 40、向上 110 mil | (1200,490) / (730,440) / (730,540) | 13 → 0 | 16.603 / 77.615 s | `b2a05968076bfc7d` |
| 向右 40、向下 110 mil | (1200,270) / (730,220) / (730,320) | 12 → 0 | 40.382 / 102.433 s | `faebf024fada0081` |

两个方向均一次通过动作预检。关闭生成会话后，从独立目录重开原生工程，枚举源板、两个中间布局板和两份最终板的 5 个 UUID。对源板和两份最终板分别实测，原理图与 PCB 的 44 个器件和 88 个引脚映射一致，42 个双端网各为单链，43 个网络均零飞线，全板 DRC 零项。每份结果保留 42 段非目标铜线、4 个地过孔和 1 块 L2 地铜。原理图严格 DRC 返回空数组。[重开后的三板回读](reopened/reopen-report.json) · [同版原理图引脚网表](output/schematic-readback.json)

离线按封装多边形、走线、过孔和实心铜区复算 J23、J24 的四个 GND 脚。三块板均从焊盘内的线端经 100 mil 顶层线，到达孔径 16 mil、外径 36 mil 的通孔过孔并接入同一块 L2 地铜。三板的受保护地铜摘要一致。实测范围为这个几何结构和板级 DRC，实物回流阻抗与信号完整性仍需测量。[四个地脚逐脚证据](ground-paths.json) · [重开后的三份原生 PCB](reopened/pcb/)

## 复核和重建

在仓库根目录运行离线核查。第一条同时验证决策、原生文件摘要、网表、DRC、重开后的几何，以及地脚铜路。第二条单独打印每个焊盘的铜路证据。两条均使用 Python 标准库，无需运行 EDA。

```sh
python tests/cases/eco-4l/bank/claude/replay.py
python evaluation/check_bank_ground.py tests/cases/eco-4l/bank/claude
```

完整本机实测在 LCEDA Pro 4.1.128 上载入 ChatElectra 0.6.0 安装包，包 SHA-256 为 `2acd11c69c395eae1ad71041cfc5b6692eca040936ca32da198c5858a9038e7d`。本地 `verify 1de9c3ef6d46488bb5ac2473fefade8c` 独立返回 `passed`，原始运行回执 SHA-256 为 `104fb6e7d576d0d1dd135cb8d8ee9eba50b04aafe58c4c0c1b3dda1e4d1d55bc`。公开宿主报告删去一处临时会话 ID。回执保留完整运行产物清单和摘要，归档选取两份模型回执、三个原生 PCB、宿主与重开报告、网表和清单；其余截图与原生工程保存在该 run 的本地目录。[运行清单](manifest.json) · [原始运行回执](run-receipt.json)

本次主工作树的清单记录 HEAD 为 `540eb29`，运行中有并行文档编辑，启动时未采集逐脚本摘要。全新实机运行需已配置可用的 LCEDA Pro、ChatElectra 插件和 Claude Code。第二条命令使用第一条输出的新运行 ID。

```sh
python companion/chatelectra.py run eco-4l-bank --harness claude
python companion/chatelectra.py verify <run-id>
```

## 这次 Claude 入口开发期间的六次完整启动

每行对应一个独立源工程。运行参数均为 `run eco-4l-bank --harness claude`。表中单方向产物、默认夹具操作、超时和终答解析失败分别记录；上表两方向数据均来自第 6 行。更早发布的 Codex 双方向实测有独立的源板与回执。[早期 Codex 案例](../README.md)

| 次数 | 运行 ID / 清单提交 | 实际执行与验收 |
| ---: | --- | --- |
| 1 | `5cd5aa52a19e4bebb7ee9e352d65eb67` / `06ccc76` | 公共 CLI 漏传 harness，宿主按固定夹具输入完成两方向、重开。未调用模型。公共验收因 manifest 与运行回执的模型标记不同而拒绝。 |
| 2 | `cd8dd228b16d45bba6af56c55f73db1a` / `edf3ee4` | 宿主误将 provider 退回 Codex，东北轮 Codex CLI 于 240 s 超时。未创建动作副本。 |
| 3 | `36ef5c04dcc241dbb602ae1687b4973e` / `2f5242b` | Claude 东北轮决策 18.592 s 并完成换线。东南轮出现额外工具调用，被验收拒绝。 |
| 4 | `516035f41be943edb6f2a96390b3951d` / `ade4d57` | 服务端仅暴露布局读取。Claude 东北轮决策 8.527 s 并完成换线。东南两次终答预检均失败，最后一次未能解析到所需 JSON。 |
| 5 | `f67eab4fc4b24ffd81b42dd919f76014` / `1cc8c93` | 允许有效 JSON 外带说明，Claude 东北两轮均未给出可唯一提取的动作，未创建动作副本。 |
| 6 | `1de9c3ef6d46488bb5ac2473fefade8c` / `540eb29` | 使用 Claude Code JSON Schema。东北、东南均实读、首次给出完整位姿，经换线、保存和独立冷重开确认，公共验收通过。 |
