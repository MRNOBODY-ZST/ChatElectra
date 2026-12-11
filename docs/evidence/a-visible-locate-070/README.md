# A 类板在可见 LCEDA 窗口中的定位延迟

在同一张已验收的 A2 PCB 上，0.7.0 插件经官方 MCP 定位了 120 个随机图元。**插件应答 p95 为 57.36 ms，客户端首次收到与目标视图逐像素匹配的画布截图 p95 为 1221.76 ms。** 按 G5 的 1 秒目标，120 次定位应答均达标，120 次截图交付均超过目标。截图交付包括取图、PNG 编码、官方 stdio 传输与响应解析。实际屏幕刷新和工程师看见图元的时刻仍未测量。[原始回执](receipt.json)

| 从客户端发出定位请求到 | 有效 / 抽样 | 最小 ms | p50 ms | p95 ms | p99 ms | 最大 ms | 1 秒内 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 收到板号、图元 ID 和原生视口范围 | 120 / 120 | 52.5283 | 54.5814 | 57.3577 | 102.6261 | 103.6926 | 120 |
| 收到第一张与目标参考帧匹配的 PNG | 120 / 120 | 1137.4334 | 1203.1541 | 1221.7642 | 1225.2636 | 1225.8442 | 0 |

两行共用单调时钟起点。第二行包含第一行的等待时间。目标板已经打开，连接已握手，原生图元已枚举并可查询。独立参考帧建立、远处起始帧核对、Pillow 解码和选区检查均在对应的收包时间点以外。本次每个目标的第一次截图就匹配，因此没有轮询重试开销。分位数使用 nearest rank，120 次的 p95 为升序第 114 项。未取得有效应答或匹配画面的样本在相应分布中按正无穷排在末尾。[计时与重算脚本](../../../evaluation/profile-visible-locate.mjs)

## 板、版本与样本

- 使用同一次 A2 验收运行的已保存布线副本。原始运行号为 `1e8057ab0d394c78b8582f67cf1951cd`，PCB UUID 为 `8d2aa12eced484e5`。SDK 读回 25 个器件、23 个网络、144 段铜线、4 个过孔和 2 个铜层。测前复制整个工程，临时板文件与归档原板文件的 SHA-256 均为 `0a84b1d85d0486832f5460788790b396e86b9572acd7eea5a47a274e7fd915de`。[A2 工程验收](../../../evaluation/claude-mcu/540eb29-1e8057ab/README.md)
- `inspectRegion` 在覆盖板框的区域读取 7 页、685 个不同的图元 ID。按固定种子和 ID 的 SHA-256 升序抽取前 120 个，不放回，完整序列与旧版 headless 回执逐项相同。构成为多段线 30、直线 27、填充 22、属性 19、器件焊盘 13、器件 9。120 个图元落在 100 个不同的目标参考图像上，中心重合的图元可产生相同视图。[旧版抽样与回执](../a-locate-stdio.md)
- Windows x64 10.0.26300，Ryzen 9 9950X，Node v24.14.0，LCEDA Pro 4.1.128，画布 1377 × 944 像素。宿主已安装 0.6.1，本次在专用可见窗口的独立命名空间加载公开的 0.7.0 包，包 SHA-256 为 `f4b49c90d5f130a2af5941761f42c45356b5f72d2ded75deb071791b13b41439`。结束时核对原注册信息并仅关闭本次新窗口。[预览包](https://github.com/MRNOBODY-ZST/ChatElectra/releases/tag/v0.7.0)
- `inspectSelection` 在每次定位后都只读到先前选中的 U1。宿主设计记录摘要在实验前后一致。源 PCB 和临时副本的磁盘 SHA-256 在关闭窗口后分别与原始输入核对一致。[逐图元记录](receipt.json)

## 怎样确定截图确实到达了目标

1. 对抽样 ID 单独读取原生 `getPrimitivesBBox`，取边界框中心。用原生 `zoomTo` 按中心坐标和固定倍率 40 获取参考视图。等待 230 ms 后读取画布，再等 120 ms 读第二张，要求两次完整 RGBA 图像相同。
2. 在 U1、J4、J5 中选择距目标最远、视口互不重叠且画面不同的一个作为起点。读回实帧并与该起点的参考图像核对，避免把原地停留认成定位成功。
3. 从发出 `locateObject({boardId,id,scaleRatio:40})` 开始计时，收到应答后立即发出无 `region` 的 `captureBoard({boardId})`。以客户端收到首份目标图像的时间作为第二行的终点。核心校验包括板号、ID、缩放边界及其中心、起点图像与目标图像不同、匹配帧的尺寸和全部 RGBA 像素。本机该宿主返回的视口单位由图元的 mil 中心交叉核对，比例为 1 视口单位对 10 mil。
4. 逐 ID 的回执记录独立参考帧、起始帧和实测帧的摘要。首个目标额外归档了两张原始 PNG，可逐像素重算。起点 J4 的丝印、竖向 GND / SENSE2_IO 排针和目标 J9 的横向 VCC / GND 排针可以在图中辨认。两图有 547564 个像素不同。本轮未记录显示器合成时间、刷新周期或者用户反应时间。[J4 起始帧](baseline.png) · [J9 目标帧](target.png)

## 复核与重测

在仓库根目录运行，需 Node 22+、已安装的 extension 依赖以及具有 Pillow 的 Python。离线校验会重抽 120 个 ID，检查回执内的身份、视口、参考帧摘要、逐次选区和分位数，并解码归档的两张 PNG。

```sh
node evaluation/profile-visible-locate.mjs --verify docs/evidence/a-visible-locate-070
```

实机重测需要可用的官方 CLI、本地 `extension/build/chatelectra-bridge-0.7.0.eext` 和一份完成验收、含原生 `input/` 和 `output/report.json` 的 A 类运行目录。按夹具说明可生成新的 A 类运行。每次使用新输出目录。回执保存本次输入摘要与具体抽样，新生成的板会产生新的 UUID 和图元 ID。[A 类夹具与运行方法](../../../tests/cases/mcu-2l/README.md)

```sh
node evaluation/profile-visible-locate.mjs "<accepted-case-A-run>" "<new-output-directory>"
```

## 从正常工作台入口取得定位确认

另开一份同板的可见工程副本，通过工作台 1.11.0 的 MCP `initialize`、`tools/list` 和 `tools/call` 调用 `locate_board_object({session,boardId,id})`。这次使用机器上常规安装的 0.6.1 插件。工作台对同一序列的 120 个图元各返回一个文本内容块，逐项核对板号、ID 和 `located:true`。**该调用的端到端应答 p95 为 710.04 ms，120/120 次在 1 秒内完成。** [工作台实机回执](workbench-061.json)

| 样本数 | p50 ms | p95 ms | p99 ms | 最大 ms |
| ---: | ---: | ---: | ---: | ---: |
| 120 | 632.4190 | 710.0353 | 852.3701 | 897.3695 |

客户端串行复用已完成握手的 Python 工作台服务。从发出每条 `tools/call` 起计时，到收到并解析工作台应答为止。每次均经过实际部署使用的 Node 适配器启动、官方 LCEDA stdio 子进程启动与握手，以及插件调用。模型思考、工程打开和首次工具发现发生在所测区间之外。0.6.1 按包围框请求宿主适配，返回的确认不含视口边界。此轮最后单独调用 `capture_board_view`，收到并核验 235633 字节的 PNG，未对 120 次定位逐帧验证。上方 0.7.0 的倍率定位实验按每个目标单独比对图像。[命名入口与参数](../../../companion/README.md#让-harness-直接看到-eda-画布)

使用错误 PCB UUID 的请求返回 `BOARD_CHANGED`。在该 0.6.1 窗口向 `locate_board_object` 或 `show_board_object` 传入 `scaleRatio:40`，两者均返回 `PLUGIN_FEATURE_UNAVAILABLE` 并标明需要 0.7.0。适配器测试另核对旧插件收到的定位调用数为零。结束时仍单独选中 U1，源 PCB 和临时 PCB 文件的 SHA-256 与原始输入相同。复验使用下列命令。[逐请求测量脚本](../../../evaluation/profile-workbench-locate.mjs) · [适配器测试](../../../extension/src/board-view.test.mjs)

```sh
node evaluation/profile-workbench-locate.mjs --verify docs/evidence/a-visible-locate-070/workbench-061.json
node evaluation/profile-workbench-locate.mjs "<original-accepted-A2-run>" "<new-receipt.json>"
```
