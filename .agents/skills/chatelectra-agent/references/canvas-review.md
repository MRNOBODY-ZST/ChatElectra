# 在 LCEDA 里直接看 PCB 和原理图

适用本机 Agent 的 `online_call`。用 [SDK 画布截图](https://prodocs.lceda.cn/cn/api/reference/pro-api.dmt_editorcontrol.getcurrentrenderedareaimage.html)只取指定标签页的渲染区，不抓整个桌面或工程树。图像是现场观察，实际连接、距离和参考铜还要回读。

## 绑定一次，逐组拍图

1. `online_sessions` 查会话、`serverVersion` 与方法清单，`bridgeInfo` 核插件版本，`listProjectBoards` 核配对关系。两端 0.13.0 起支持下列新方法。它们在只读连接可用，缩放与高亮会改变视图。不要抢用他人窗口。
2. 先由用户或获准的窗口操作激活目标。用下例查当前文档。比对 `result.parentProjectUuid`、`uuid`、`tabId` 和 `documentType`。PCB 为 3，原理图页为 1。传入文档本身的 UUID，原理图要传具体页，不传整份原理图、Board 或 tabId。切换板、关页重开或断线后重核。
3. 看全貌用 `fit`，局部检查用 `region`，保存当前缩放与位置时两个参数都省略。每次都实际查看返回的 MCP 图片，记录阶段与具体对象。仅存下文件名、截图成功或看见高亮回执均不算看过图片。

```json
{"session":"SESSION","method":"apiCall","args":{"path":"dmt_SelectControl.getCurrentDocumentInfo","args":[]}}
```

只截当前 PCB 视口，缩放与高亮均保持现状。

```json
{"session":"SESSION","method":"captureCanvas","args":{"projectId":"PROJECT","documentId":"PCB_UUID"}}
```

[适应所有图元](https://prodocs.lceda.cn/cn/api/reference/pro-api.dmt_editorcontrol.zoomtoallprimitives.html)后取原理图页。PCB 也可用同一参数。检查所需区域没入镜时改用局部图。

```json
{"session":"SESSION","method":"captureCanvas","args":{"projectId":"PROJECT","documentId":"SCH_PAGE_UUID","fit":true}}
```

[局部缩放](https://prodocs.lceda.cn/cn/api/reference/pro-api.dmt_editorcontrol.zoomtoregion.html)后取图。用实际图元外框外扩到可见相邻引脚、器件、过孔和最近障碍。坐标示例仅示意。PCB 用 mil 且 bottom 小于 top，原理图页用 0.01 英寸为一单位，按该页坐标方向传 top 和 bottom。不要给一次调用同时传区域与 `fit: true`。缩放后视口留在目标区域。

```json
{"session":"SESSION","method":"captureCanvas","args":{"projectId":"PROJECT","documentId":"PCB_UUID","region":{"left":200,"right":800,"bottom":250,"top":860}}}
```

## 看清一条网

用 `inspectNet` 核实真实网名和分支。只在确认此网起初没有高亮的专用 PCB 视图使用下面的快捷操作。先取同一视角普通图，再传网名。接口会在原标签内[高亮整网](https://prodocs.lceda.cn/cn/api/reference/pro-api.pcb_net.highlightnet.html)、取图并[取消该网高亮](https://prodocs.lceda.cn/cn/api/reference/pro-api.pcb_net.unhighlightnet.html)。不清空其他网络的高亮。

```json
{"session":"SESSION","method":"captureCanvas","args":{"projectId":"PROJECT","documentId":"PCB_UUID","region":{"left":200,"right":800,"bottom":250,"top":860},"net":"SWDIO"}}
```

- `frameChanged` 只比较缩放后、高亮前后两帧的编码字节。为 true 也要看目标线是否真的变亮。为 false 时插件已经多等了一帧，检查网名、图层可见性及缩放范围。若宿主不把叠加态渲染到图里，在可见画布用下方手动开关和已授权的窗口截图，或按同版几何标注路径并说明来源。不要连续重试或转为导 Gerber。
- [高亮返回 true](https://prodocs.lceda.cn/cn/api/reference/pro-api.pcb_net.highlightnet.html) 也可能表示原本已经高亮。若原来就亮或状态未知，省略 `net` 保持原状。仅在希望明确改变显示状态时调用下方开关。需要多角度检查时先开，再连续取不带 `net` 的图，最后用同一目标和 `enabled: false` 关闭本次开启的高亮。标签变更时停止，在原板核实是否需清理，不能对新焦点盲目取消。
- 高亮网名会显示所有该网分支。只看一个支路时，用 `locateObject` 定位目标 ID 或用包住同一对物理焊盘的 `region`。对照原板与副本时保持图层、方向、窗口比例和范围一致，分别确认各自的 ID。高亮不等于选中导线，也不能证明通路已接通。

```json
{"session":"SESSION","method":"setNetHighlight","args":{"projectId":"PROJECT","documentId":"PCB_UUID","net":"SWDIO","enabled":true}}
```

```json
{"session":"SESSION","method":"setNetHighlight","args":{"projectId":"PROJECT","documentId":"PCB_UUID","net":"SWDIO","enabled":false}}
```

## 看图后立刻作决定

- 试排时对照原理图页与 PCB 全图。确认芯片电源脚、对应的去耦、地端、外部时钟和接口朝向，标出需要抢占同一通道的网络。
- 一组线画完就比较普通图和关键网高亮图。发现回折，按相同的真实焊盘对查首段、异网障碍、路径长度、折点与换层。若想移动阻容，连同两端支路和穿过盘间的第三条网一起看。
- 去耦与回流问题要把电容两个焊盘和对应电源、地脚一起入镜。按实际器件参考图和同版实填铜检查回地是否绕路、是否被狭颈或过孔隔断。整片 GND 高亮不能替代跨层连通检查。
- 保存重开后用同一视角复看关键区域，再核飞线、DRC 和非目标变化。仅在制造验收或实填、开窗、钻孔等疑点需要独立核查时导出同版制造文件。按[分阶段验收](../../review-route-copy/references/copy-checks.md)留同版证据。

单层只见孔阵时，分开查实际铜层、铺铜区域的显示开关、选择勾选和填充摘要。`POUR` 过滤值不证明界面可见。获准切换视图且支持时，保留同一视口开、关和恢复三帧，异网高亮相同则换到有对应导线的层。仅凭画面缺铜不重铺。

## 兼容和失败处理

- 从 0.15.0 起，`captureCanvas` 发现同一普通帧、同一视角下不同网络的高亮图相同，会有限重取。仍有 `conflictingNets` 时，这些图均不能作为独立网的证据。即使 `frameChanged=true`，也需认出两端、线段和过孔。仅有整体变暗时，改为分层局部图并核对原生对象，避免重复切网。
- 0.12.1 等旧插件有 `captureBoard` 时，PCB 可直接取图，参数是 `{"boardId":"PCB_UUID"}`，可选同样的 `region`。原理图不传给它，也不要用通用 `apiCall` 传输 Blob。原理图页需要新版画布方法或获准的界面截图。
- 返回的是一个文本元数据块和一个 PNG 或 JPEG 图片块。直接展示图片块。若需落档，只在已授权位置解码图片块并绑定工程、文档、阶段和视角。不要打印 Base64。单帧上限 4 MiB。图片过大时缩小画布窗口。标签未渲染时确认已激活和就绪后重试一次，不因截图失败重发写板动作。
- 首次联机验收要在同一工程分别看一张 PCB 和一张原理图页，取同一局部的普通图与已知网络高亮图，检查是否真正入图和恢复。记录宿主版本、两端版本、目标与结果。模拟测试只能证明传输与异常处理。
