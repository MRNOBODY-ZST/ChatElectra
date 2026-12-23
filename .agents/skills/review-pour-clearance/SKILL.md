---
name: review-pour-clearance
description: 确认同网铺铜默认直连、局部发散例外和重铺后的实际连接。在嘉立创 EDA Pro 中测量底层直铜与异网铺铜的制造图净距，也可在落铜前预览一条等宽直线锚点之间的飞线。适用于源板间距验证或离线复算两份底层 Gerber。
---

# 测量底层直铜到异网铺铜的间距

## 铺铜前先定同网连接

新建或重做铺铜时按[铺铜连接与实填复核](../pcb-routing-style/references/layout-decisions.md#铜区和导线只承担各自需要的连接)默认直连。仅有原厂、用户或装配依据时局部发散。回读焊盘自定义热焊与内电层规则，并用重铺后的实际铜形确认。以下间距工具仅测异网净距，不能验证同网直连，也不会替你更改连接方式。

## 这个 Skill 做什么

量一段**底层直线铜**到**指定异网铺铜的实际填充**之间的边到边距离。

为什么不直接读 EDA：EDA 里的覆铜只有边框，实际填充的形状要从制造导出（Gerber）里取。所以这个 Skill 导出两张底层图，配准后在本机计算。结果是一个区间 `lowerMil` 到 `upperMil`。

按场景选一节：

| 场景 | 用哪一节 |
|---|---|
| 量一段**已经存在**的底层直线 | [A](#a-测量已有的铜线) |
| 线**还没画**，想先知道连上之后离铺铜多远 | [B](#b-预览还没落铜的直线) |
| 一份已保存的配对布线副本要**重新铺铜** | [C](#c-已保存的配对布线副本需要重铺) |

## 适用范围

- 物理层 2（底层）。
- 目标是**单个直线图元**（SDK 类型 `Line`，原生记录 `LINE`）。同一路径上的多段直线各有独立 ID，要分别量。
- 距离取整条圆头铜线与参考网实际铺铜图形**并集**之间的最近边距。

它不回答：整板其余的铜、焊盘、连通性和 DRC。那些各有独立的对象和判据。

## A. 测量已有的铜线

**1. 确定目标图元**

在官方 LCEDA MCP 确认 session，调 `external.chatElectra.bridgeInfo()` 和 `inspectBoard`，记下活动 PCB UUID。

| 起点 | 怎么取 ID |
|---|---|
| 画布上选中了一段 | `inspectSelection.items[]` 的 `id`、`layer`、`type` |
| 知道网名 | `inspectNet`，按 `geometry` 游标翻页，取 `geometry.items[]` 的 `primitiveId`、`layerId`、`type` |

核对它是物理层 2 的单个直线图元。记下：图元 ID、精确网名、参考铺铜的网名。

**2. 调工具**

工作台（`chatelectra_workbench`）有 `review_pour_clearance` 时优先用它。现场和离线各用一组参数：

| 模式 | 参数 |
|---|---|
| 现场采集 | `{session, boardId, traceId, traceNet, pourNet}`。记下返回的 `captureId` 和 `captureDir` |
| 离线复算已采集的工件 | `{captureId, boardId, traceId, traceNet, pourNet}` |

实际读取和制造导出走官方 LCEDA MCP，几何计算在本机。

**3. 到多个异网铺铜的最近距离**

用户要的是这根线到**多个**异网铺铜的最近间距时，列出该底层**所有实际的**铺铜网：

```text
"pourNet": "GND", "additionalPourNets": ["VUSB"]
```

其余字段不变。报告 `pourNets`、`pourFrames` 和到整个并集的净距。

用户指定只查一个网时，保持他的范围。要给出每个参考网**各自**的距离，需要各有网络归属的图形证据。

### 用命令行

要在终端操作，或要指定证据存放路径时，从当前工程运行。`$repo` 是工程接入器显示的 ChatElectra 安装根。`$capture` 指向当前工程下一个**未使用**的目录。

```powershell
$repo = 'D:/Tools/ChatElectra'
$capture = Join-Path (Get-Location) 'pour-clearance-01'
$line = '<直线图元ID>'
$signal = '<走线网名>'
$reference = '<参考铺铜网名>'
python "$repo/evaluation/capture_pour_clearance.py" $capture --session '<session>' --board-id '<PCB UUID>' --trace-id $line --trace-net $signal --pour-net $reference
```

程序保存底层全对象图、仅铺铜图和 `native.json`，之后可以随时复算。

**离线复算**：先核对 `native.json` 里的 `trace.id`、`trace.net`、`pourNet` 与请求一致。需要 Python 3.11+ 和 Node.js 22+（Node 用来按采集器相同的序列化规则重算图元摘要）。LCEDA 可以关着。

```powershell
$observed = Get-Content -Raw -Encoding utf8 (Join-Path $capture 'native.json') | ConvertFrom-Json
python "$repo/evaluation/review_pour_distance.py" $capture --trace-id $observed.trace.id --trace-net $observed.trace.net --pour-net $observed.pourNet
```

多个参考网时保留一个 `--pour-net`，其余每个网加一个 `--additional-pour-net`。

## B. 预览还没落铜的直线

**1. 确认条件**

用 `inspect_route_net` 或官方桥 `inspectNet` 确认目标网**只有一条活动飞线**，读 `startId`、`endId`。

条件：这两个 ID 是底层直线的**不同图元**，且端点**等宽**。

**2. 调工具**

```text
preview_gap_pour_clearance({session, boardId, net, startId, endId, pourNet})
```

- 多个参考网：加 `additionalPourNets`，列全实际的底层填充网。并集的标称阈值要逐网核对。
- 要绑定先前已知的同版原生设计摘要：再传 `designSha256`。

**3. 记录**

`captureId`、`designSha256`、`projectedCandidate`、各轴配准余差、净距区间。

离线重放：把 `session` 换成 `captureId`，其余身份相同，并传入刚取得的 `designSha256`。

**4. 读结果**

| 结果 | 含义 |
|---|---|
| `bounded` | 本次拟布的直线，在**现有**制造图里到指定铺铜并集的边距 |
| `unknown` | 把原因告诉用户。常见：锚线缺失、锚线共线使二维配准无法确定、铺铜范围不全、设计变了 |

`bounded` 不包含：重新铺铜之后的结果、其他障碍、连接是否成功。这三样各需另外验收。

源板的两份光绘是通过已有的锚线配准的。[Key-Gle 遮盖源板的现场回执与复现命令](../../../evaluation/native-holdout/gap-pour-2/README.md)

## C. 已保存的配对布线副本需要重铺

仅要求重铺时保持现有连接规则。若同时获准修改连接方式，先在目标副本完成规则调整和读回，再以调整后的快照重新预览。

用户要在一份布线副本上重铺底层并保存时：

**1. 取布线回执**

```text
route_copy_receipt({boardId: 源PCB, requestId: 先前的布线请求})
```

取出单网 `apply_route_copy` 的回执。检查四项：`completed`、`saved:true`、层 2、`board-with-schematic`。

**2. 打开副本**

在原工程打开回执里的 `copyId`，用 `inspect_active_board` 核对活动会话和工程。

**3. 预览重铺**

```text
preview_route_copy_refill({session, boardId: copyId, sourceBoardId, routeRequestId})
```

记下 `baselineId`、`designSha256`，以及 `frames` 里每个底层母区的 ID 和网名。

旧布线回执通过实际铜段回读来绑定，预览会显示 `legacy-segment-readback`。新回执还核对布线保存时的整板记录摘要。

**4. 确认授权范围**

**宿主是按整层重建派生铜的。** 所以：

- 用户授权覆盖**这次列出的全部**底层母区：继续下一步。
- 用户只授权部分母区：停在预览，向用户说明实际还会涉及哪些母区。

**5. 应用**

```text
apply_route_copy_refill({session, boardId: copyId, sourceBoardId, routeRequestId, baselineId, frameIds, requestId})
```

`frameIds` 是**完整的**母区 ID 数组。`requestId` 是这次重铺独立的一个，重试时沿用相同参数和这个 ID。

回报 `recordChanges`、`protectedRecordsVerified`、各区域的 `fills`、`state` 和 `saved`。

原工程关闭后，仍能用源 PCB UUID 和这次重铺的请求 ID 查回执。

遇到 `partial` 或 `outcome-unknown`：先核查同一副本的活动状态和已保存的工程，**不要再次派发**。

**6. 冷重开后验收**

独立重开同一路径的工程，定位结果 PCB，读目标网飞线、全板 DRC 分项和实际铜线 ID。再按 A 节用 `review_pour_clearance` 导出新 Gerber，把冷重开后的制造图净距与该板、该层、各对网实际适用的规则比较。

## 与间距规则比较

**1. 找对阈值**

读一般规则和各网实际绑定的 `Copper Safe Spacing` 矩阵里 `Track` 对 `Copper/Plane Zone` 的单元。核对这张表的适用层、局部例外和网对覆盖。

**2. 用纳米比较**

用原始的 `lowerNm`、`upperNm` 比较。1 mil = 25,400 nm。

| 情况 | 结论 |
|---|---|
| 下界 ≥ 阈值 | 这对对象**满足** |
| 上界 < 阈值 | 这对对象**不足** |
| 区间跨过阈值 | **待判定** |

多个参考网采用不同阈值时：并集的下界达到**所有**相关阈值，才能证明每一项都满足。

**3. 与 DRC 对照**

核对分项，以及 PCB 对原理图的绑定是否一致。[Key-Gle 光绘实测、阈值与 DRC 差异](../../../evaluation/native-holdout/direct-gap.md)

## `unknown` 的原因

返回具体原因。两张图是按对象类型导出的，铜属于哪个网要通过**同一板、同一时间窗内**全局和各边框关联的派生填充来核实。下面任一情况都保留未知：

- 实际铺铜的网超出了指定的集合。
- 所选网的边框缺少派生填充。
- 采集过程中活动板或记录签名变了。
- 制造图里的绘制指令无法建模。

## 回报

1. 板 UUID、走线 ID 和端点、线宽。
2. 参考网（单个或并集）。
3. 证据目录或 `captureId`。
4. `lowerMil` 到 `upperMil` 的**完整区间**，不要只报一个数。
5. 阈值和它的来源，以及比较结论。
6. 没覆盖的内容：其余铜、焊盘、连通、DRC。

## 可重放的归档样本

**真实用户入口样例（BMP280）**：设 `$capture = "$repo/evaluation/rule-regression/bmp280-user-pour-entry/capture"`，执行 A 节离线复算的两行。[实机采集与离线复算回执](../../../evaluation/rule-regression/bmp280-user-pour-entry/live-entry-1.json)

**多参考网样本（Key-Gle）**：底层 GND 与 VUSB 共三个母区。

```powershell
python "$repo/evaluation/review_pour_distance.py" "$repo/evaluation/native-holdout/direct-gap-capture-2" --trace-id bd944c15aa589c90 --trace-net KEY1 --pour-net GND --additional-pour-net VUSB
```

**较早的研究包（`bmp280-copper-capture`）**：它用保存重开的回执作身份依据。下面两条分别给出制造图边距和已配准的 SDK 原生面边距，两者相差约 5 mil，原因见[实测说明](../../../evaluation/rule-regression/bmp280-copper-capture/README.md)。

```powershell
$sample = "$repo/evaluation/rule-regression/bmp280-copper-capture"
python "$repo/evaluation/gerber_pour_distance.py" $sample
python "$repo/evaluation/pour_clearance_bounds.py" "$sample/native.json" "$sample/bottom-copperfilled.gbl" --net GND
```
