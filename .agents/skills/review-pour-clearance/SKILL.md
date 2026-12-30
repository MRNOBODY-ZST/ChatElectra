---
name: review-pour-clearance
description: 测量嘉立创 EDA 底层直线或等宽断口到异网实填铜的净距，离线复算 Gerber。仅对授权的同版配对副本整层重铺，另核同网直连及发散例外。
---

# 测量底层直铜到异网铺铜的间距

## 铺铜前先定同网连接

新建或重做铺铜时按[铺铜连接与实填复核](../pcb-routing-style/references/layout-decisions.md#铜区和导线只承担各自需要的连接)默认直连。仅有原厂、用户或装配依据时局部发散。回读焊盘自定义热焊与内电层规则，并用重铺后的实际铜形确认。以下间距工具仅测异网净距，不能验证同网直连，也不会替你更改连接方式。

遇孔列、窄铜或接地支路时，另核[实际截面和逐层出口](../pcb-routing-style/references/via-checks.md)。

## 底层异网净距

用 `bridgeInfo` 和 `inspectBoard` 绑定 session、PCB UUID。两张 Gerber（底层全对象与仅铺铜）配准后量物理层 2 的**单条圆头直线**到指定网实填并集的边距。按图元 ID 分段测量，不外推到焊盘、其余铜、连通或全板 DRC。

| 场景 | 取证与工作台调用 |
|---|---|
| 已有铜 | `inspectSelection.items[]` 读 `id/layer/type`，或翻完 `inspectNet.geometry` 取 `primitiveId/layerId/type`。确认 SDK `Line`、原生 `LINE` 后调 `review_pour_clearance({session,boardId,traceId,traceNet,pourNet})`，留存 `captureId` 和 `captureDir` |
| 预览直线 | `inspect_route_net` 或 `inspectNet` 确认仅一条活动飞线，两端是不同的底层等宽直线图元。调 `preview_gap_pour_clearance({session,boardId,net,startId,endId,pourNet})`，可传同版 `designSha256`。记录 `captureId`、设计摘要、`projectedCandidate` 和各轴配准余差 |
| 离线重放 | 用 `captureId` 代替 `session`，保持其余身份相同。预览还传原 `designSha256`。[命令与归档](references/captures.md) |

多网最近距离用 `additionalPourNets` 补齐实际参考集合，列 `pourNets` 和 `pourFrames`。指定单网时不扩范围。并集距离不能赋给某一网，逐网距离须有各自归属证据。

## 判断距离

- `bounded` 仅代表当前制造图。预览不证明重铺后的距离、其他障碍或连通。报板号、线 ID、端点、宽度、参考集合、证据目录及完整 `lowerMil` 至 `upperMil` 区间。[锚线配准案例](../../../evaluation/native-holdout/gap-pour-2/README.md)
- 取一般规则和各网绑定的 `Copper Safe Spacing` 中 `Track` 对 `Copper/Plane Zone` 的单元，查层、网对与局部例外。用 `lowerNm`、`upperNm` 比原始阈值（1 mil = 25,400 nm）。下界 ≥ 阈值为满足，上界 < 阈值为不足，跨阈值待判。多网阈值不同，要并集下界达到所有适用阈值才能证明全部满足。另核 [DRC 与配对](../../../evaluation/native-holdout/direct-gap.md)。
- `unknown` 保留原因。锚线缺失或共线导致配准不定、板或签名变化、无法建模绘制指令、实际网超范围、边框无派生填充均不能定论。归属须同板同一时间窗的全局与逐框派生填充佐证。

## 已保存的配对副本重铺

仅授权重铺时保持现有连接。带 `savedDesignSha256` 的布线回执绑定保存时的整板。副本改过连接方式或其他设计记录后，不得沿用旧回执、删除摘要或降级校验。先核变化，若需继续，按授权从符合目标连接方式的源板重新预览、布线并保存配对副本，取得新回执。

1. `route_copy_receipt({boardId:源PCB,requestId:原布线请求})` 核单网 `apply_route_copy` 为 `completed`、`saved:true`、层 2、`board-with-schematic`。在原工程打开 `copyId`，用 `inspect_active_board` 验会话与工程。
2. `preview_route_copy_refill({session,boardId:copyId,sourceBoardId,routeRequestId})` 记录 `baselineId`、`designSha256`、`frames` 的 ID 和网。`legacy-segment-readback` 仅用线段绑定，新回执另核整板摘要。
3. 宿主按整层重建，授权只含部分母区时停在预览，列额外涉及的区域。全层获准才调 `apply_route_copy_refill({session,boardId:copyId,sourceBoardId,routeRequestId,baselineId,frameIds,requestId})`。传完整 `frameIds` 和独立重铺 ID，重试复用原参数和 ID。
4. 回报 `recordChanges`、`protectedRecordsVerified`、各区域 `fills`、`state` 与 `saved`。工程关闭后可按源 PCB UUID 和重铺 ID 查回执。`partial` 或 `outcome-unknown` 先核活动副本和保存状态，不重发。
5. 独立重开同路径工程，定位结果 PCB，核飞线、整板 DRC 分项和实际铜线 ID，重新导出 Gerber 复测。
