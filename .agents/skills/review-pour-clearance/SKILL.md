---
name: review-pour-clearance
description: 在嘉立创 EDA Pro 中测量底层直铜与异网铺铜的制造图净距，也可在落铜前预览一条等宽直线锚点之间的飞线。适用于源板间距验证或离线复算两份底层 Gerber。
---

# 复核底层直铜到铺铜的间距

## 已保存的配对布线副本需要重铺时

当用户要重铺该副本底层并保存，从 `route_copy_receipt({boardId:源PCB,requestId:先前布线请求})` 取出单网 `apply_route_copy` 回执。检查 `completed`、`saved:true`、层 2 和 `board-with-schematic`。在原工程打开回执的 `copyId`，用 `inspect_active_board` 核对活动会话与工程。在工作台调用 `preview_route_copy_refill({session,boardId:copyId,sourceBoardId,routeRequestId})`。记录其 `baselineId`、`designSha256` 和 `frames` 中每个底层母区的 ID 与网名。旧布线回执通过实际铜段回读绑定，预览会显示 `legacy-segment-readback`。新回执还核对布线保存时的整板记录摘要。

宿主按整层重建派生铜。用户授权覆盖此次列出的全部底层母区时，调用 `apply_route_copy_refill`，沿用四个预览输入，加上 `baselineId`、完整的 `frameIds` 数组和本次独立的 `requestId`。授权只覆盖部分母区时保留预览，向用户说明实际涉及的其余母区。回报 `recordChanges`、`protectedRecordsVerified`、各区域 `fills`、`state` 和 `saved`。重试沿用相同参数和请求 ID。原工程关闭后仍能用源 PCB UUID 和本次重铺请求 ID 查询回执。若 `partial` 或 `outcome-unknown`，先核查同一副本的活动状态和已保存的工程，避免再次派发。

独立重开同一路径的工程并定位结果 PCB，读取目标网飞线、全板 DRC 分项和实际铜线 ID，再通过下面的 `review_pour_clearance` 导出新 Gerber。将冷重开的制造图净距与该板、该层、各对网实际适用的规则比较。

## 预览尚未落铜的直线

用 `inspect_route_net` 或官方桥 `inspectNet` 确认目标网只有一条活动飞线，读取 `startId`、`endId`。当两个 ID 是底层直线的不同图元，且端点等宽时，可在 `chatelectra_workbench` 调用 `preview_gap_pour_clearance`。传 `{session,boardId,net,startId,endId,pourNet}`。多参考网加 `additionalPourNets` 并列全实际底层填充网。并集的标称阈值需要逐网核对。若要绑定先前已知的同版原生设计摘要，再传 `designSha256`。

记录 `captureId`、`designSha256`、`projectedCandidate`、各轴配准余差和净距区间。离线重放时把 `session` 换成 `captureId`，其余身份相同并传入刚才取得的 `designSha256`。当前源板的两份光绘通过已有锚线配准。若锚线缺失、共线使二维配准无法确定、铺铜范围不全或设计变化，向用户给出 `unknown` 的原因。`bounded` 回答本次拟布直线在现有制造图中到指定铺铜并集的边距，重新铺铜、其他障碍和连接结果各需另外验收。[Key-Gle 遮盖源板的现场回执与复现命令](../../../evaluation/native-holdout/gap-pour-2/README.md)

## 测量已有铜线

现场采集时，在官方 LCEDA MCP 确认目标 session，调用 `external.chatElectra.bridgeInfo()` 和 `inspectBoard`，记录活动 PCB UUID。对于画布选中的一段，从 `inspectSelection.items[]` 取 `id`、`layer` 和 `type`。也可用精确网名调用 `inspectNet`，按 `geometry` 游标取页，从 `geometry.items[]` 取 `primitiveId`、`layerId` 和 `type`。核对目标为物理层 2 的单个直线图元（SDK 类型 `Line`，原生记录 `LINE`），记下该 ID、精确网名及参考铺铜网名。沿同一路径的多段直线各有独立 ID。

在 `chatelectra_workbench` 中发现 `review_pour_clearance` 后优先调用该工具。现场传 `{session, boardId, traceId, traceNet, pourNet}`，记下返回的 `captureId` 和 `captureDir`。要复算该工具已采集的工件，传 `{captureId, boardId, traceId, traceNet, pourNet}`。现场与离线各使用相应的一组参数。实际读取和制造导出走官方 LCEDA MCP，几何计算在本机进行。

若在终端操作，或需要指定证据存放路径，从当前工程运行下列 PowerShell。将 `$repo` 设为工程接入器显示的 ChatElectra 安装根，替换会话、板 UUID、图元 ID 及两处网名。`$capture` 指向当前工程下一个未使用的目录。程序保存底层全对象图、仅铺铜图及 `native.json`，可以随时复算。

```powershell
$repo = 'D:/Tools/ChatElectra'
$capture = Join-Path (Get-Location) 'pour-clearance-01'
$line = '<直线图元ID>'
$signal = '<走线网名>'
$reference = '<参考铺铜网名>'
python "$repo/evaluation/capture_pour_clearance.py" $capture --session '<session>' --board-id '<PCB UUID>' --trace-id $line --trace-net $signal --pour-net $reference
```

若已有上述入口保存的捕获，核对 `native.json` 中的 `trace.id`、`trace.net`、`pourNet` 与请求一致，然后用工程的 Python 3.11+ 和 Node.js 22+ 在本机复算。Node.js 用于按采集器相同的序列化规则重算图元摘要，LCEDA 可以关闭。

```powershell
$observed = Get-Content -Raw -Encoding utf8 (Join-Path $capture 'native.json') | ConvertFrom-Json
python "$repo/evaluation/review_pour_distance.py" $capture --trace-id $observed.trace.id --trace-net $observed.trace.net --pour-net $observed.pourNet
```

复算项目已归档的真实用户入口样例时，设置 `$capture = "$repo/evaluation/rule-regression/bmp280-user-pour-entry/capture"` 即可执行上面两行。[实机采集与离线复算回执](../../../evaluation/rule-regression/bmp280-user-pour-entry/live-entry-1.json)

若用户要的是这根直线到多个异网铺铜的最近间距，列出该底层所有实际铺铜网。Workbench MCP 的现场及离线调用都支持例如 `"pourNet":"GND","additionalPourNets":["VUSB"]`，其余字段与单网模式相同。使用 CLI 时保留一个 `--pour-net`，为其他网分别增加 `--additional-pour-net`。报告列出 `pourNets`、`pourFrames` 和到整个并集的净距。当用户指定只查一个网时，保持其范围；多个参考网的独立距离需要各有网络归属的图形证据。

```powershell
python "$repo/evaluation/review_pour_distance.py" "$repo/evaluation/native-holdout/direct-gap-capture-2" --trace-id bd944c15aa589c90 --trace-net KEY1 --pour-net GND --additional-pour-net VUSB
```

这个固定样本中，底层 GND 与 VUSB 共三个母区。读取一般及各网实际绑定的 `Copper Safe Spacing` 矩阵中 `Track` 对 `Copper/Plane Zone` 的单元，核对表的适用层、局部例外及网对覆盖。若参考网采用不同阈值，该并集的下界达到所有相关阈值时，可以证明每一项满足。与 DRC 对照时，核对分项和 PCB 对原理图的绑定是否一致。[Key-Gle 光绘实测、阈值与 DRC 差异](../../../evaluation/native-holdout/direct-gap.md)

仓库中较早的 `bmp280-copper-capture` 研究包采用保存重开回执作身份依据。遇到该包可直接运行以下两条命令，分别取得制造图边距和已配准的 SDK 原生面边距。采集格式及两者差约 5 mil 的原因见[实测说明](../../../evaluation/rule-regression/bmp280-copper-capture/README.md)。

```powershell
$sample = "$repo/evaluation/rule-regression/bmp280-copper-capture"
python "$repo/evaluation/gerber_pour_distance.py" $sample
python "$repo/evaluation/pour_clearance_bounds.py" "$sample/native.json" "$sample/bottom-copperfilled.gbl" --net GND
```

报告板 UUID、走线 ID 和端点、线宽、参考网、证据目录，以及 `lowerMil` 到 `upperMil` 的完整区间。距离取整条圆头铜线与参考网实际铺铜图形并集之间的最近边距。若有适用的最小间距，说明阈值及其来源，用原始 `lowerNm`、`upperNm` 比较，1 mil 等于 25,400 nm。下界达到阈值即可确认该对象对满足要求，上界低于阈值即可确认不足，区间跨过阈值时仍待判定。整板其余铜、焊盘、连通性与 DRC 另有独立对象和判据。

`unknown` 时返回具体原因。两张图按对象类型导出，铜所属网络需通过同一板、同一时间窗内全局及各边框关联的派生填充核实。若实际铺铜网超出指定集合、所选网的边框缺少派生填充、采集中活动板或记录签名变化，或制造图中的绘制指令无法建模，就保留未知。
