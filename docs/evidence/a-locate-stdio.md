# A 类板通过官方 MCP 定位图元的延迟

在嘉立创 EDA Pro 4.1.128 的隔离无界面会话上，随机定位了 120 个不同的有效图元 ID。ChatElectra 0.6.0 的 `locateObject` 逐次返回预期板号、输入 ID 和 `located: true`。从本机客户端发起定位到收到并解析宿主应答，p50 为 **53.9738 ms**，p95 为 **55.7566 ms**，最大 **114.8002 ms**。120 次调用均低于 G5 的 1 秒定位应答目标。[全部 120 次输入、应答、耗时与选区回读](a-locate-stdio-1.json)

| 统计项 | 样本数 | 最小 | p50 | p95 | p99 | 最大 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 单次官方 stdio 定位往返，ms | 120 | 52.9680 | 53.9738 | 55.7566 | 61.3583 | 114.8002 |

**板与抽样。** 在独立运行 `1e8057ab0d394c78b8582f67cf1951cd` 的已布线 A 板上制作临时工程副本，绑定该板 UUID `8d2aa12eced484e5`。宿主读回 25 器件、23 网、144 段走线、4 个过孔、2 个铜层。用同一官方连接确认桥接版本、板号和工作区，然后用 `inspectRegion` 在覆盖板框的窗口读满 7 页，得到 685 个不同的原生 ID。对 UTF-8 编码的固定种子、一个零字节和 ID 求 SHA-256，按摘要升序取前 120 个。抽到 30 条多段线、27 条直线、22 块填充、19 个属性、13 个器件焊盘和 9 个器件。未预先试调定位或按成功与否替换样本。脚本结束后按字节核对原运行的 PCB 文件 SHA-256，与复制前相同。[A2 原始运行回执](../../evaluation/claude-mcu/540eb29-1e8057ab/README.md)

**计时边界。** 每个样本是一条独立的 `lceda-pro.call` → `invoke` → `external.chatElectra.locateObject({boardId,id})` 消息。120 次串行复用同一个已完成握手的官方 stdio 进程和编辑器标签页。宿主读取目标边界框，按板号与标签页身份调用 `zoomToRegion`，成功后再次检查文档。样本含传输、宿主执行与响应解析耗时，预先打开工程、安装包加载、区域分页、后续选区检查、模型调用都不在该定时区间。使用单调时钟 `performance.now()`，每次保留 4 位小数。分位数取升序排列的第 `ceil(p × n)` 项，从 1 开始计数；本次 p95 对应第 114 项。[宿主定位实现](../../extension/src/host.ts) · [官方 stdio 客户端](../../extension/scripts/official-mcp.mjs)

**选区与可见画面。** 定位操作按产品契约保留原选区。在临时工程先选中 U1，原生 ID 为 `3e29f1cb20fab506`。每次定位应答之后都另发一条 `inspectSelection`，120 次均只读回 U1。另选板上距离最远的 J5 和 J4，二者中心相距 1664.33 mil，分别定位并等待 300 ms 后以无 region 参数的 `captureBoard` 读取当前帧。两次 PNG 均为 737 × 608、110030 字节，文件 SHA-256 相同。这组无界面画面无法确认目标图元在用户可见窗口居中，实际 GUI 可见定位延迟仍待测量。[逐次选区与两份截图摘要](a-locate-stdio-1.json)

另外两组既有测量的起止事件不同。已打开 A 板上，5 次启动工作台、握手并读取首份有效板信息用时 736.7–753.8 ms；本地内存 SQLite 对 641 个已入库对象抽取 120 次，ID 查询 p95 为 0.0119 ms。上述两组数据均独立保留。[工作台首次读板](active-board-workbench-1.json) · [SQLite 热索引](mcu-index-latency.json)

## 重放与实机复测

离线重放从归档的 685 个 ID 重新计算抽样顺序，逐次检查返回 ID、板号、选区、成功或失败，以及耗时分布。

```sh
node evaluation/profile-locate-object.mjs --verify docs/evidence/a-locate-stdio-1.json
```

实机复测需要可用的官方 CLI、项目插件包和一个已验收的 Case A 运行目录，其中含 `input/case-input.json`、原生工程及 `output/report.json`。脚本复制目录后打开专用 headless 会话，定位结束关闭该会话。输出使用新文件名；不同机器、板和宿主负载会产生不同延迟。

```sh
node evaluation/profile-locate-object.mjs "<accepted-case-A-run>" "<new-report.json>"
```

原始报告记录操作系统、CPU、Node 版本、脚本和原生 PCB 的 SHA-256，以及当时的 Git HEAD。宿主加载的 0.6.0 安装包摘要为 `2acd11c69c395eae1ad71041cfc5b6692eca040936ca32da198c5858a9038e7d`。[测量和离线校验脚本](../../evaluation/profile-locate-object.mjs)
