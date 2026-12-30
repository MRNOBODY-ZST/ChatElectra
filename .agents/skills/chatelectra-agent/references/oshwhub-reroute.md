# 从 OSHWHub 原板清线复布

用于用户指定的固定布局复布。仅在受托时执行。保留作者的原理图、封装、摆位、叠层、规则和板框，在独立副本上清线并自己重走。每组直接看画布，省去逐次导出 Gerber。首个可用工程就开练，优先处理一个拥挤出口和相邻网络，再做完本板。

连续训练另按[复布与经验复验](../../../../training/oshwhub-study/REROUTE.md)在首稿前登记预测，结项前按[主 Skill 同步](../../../../training/SKILL-TRANSFER.md)核实可复用方法和撤销项，维护候选证据并验证知识库最新案例。

## 从原工程开始

1. 到 [OSHWHub 开源广场](https://oshwhub.com/explore) 选有完整原理图和已布线 PCB 的可编辑项目。先挑能做完整板的小项目，再按实际扇出密度、层数、接口与回流要求升级。核对项目详情页、作者、许可、版本和原生文件。记录直链、文件摘要、Board 与配对页、层数、器件数及实有线孔数。若附件版本不符、只有图片或不能取得许可范围内的配对工程，换候选。无法取到真板时报告缺口，不以自建题代替。
2. 原作者工程只读。按许可在获准的私有练习空间打开或导入工程副本，核对真实板和页，先留一份有线参照。可复用已核过来源且摘要一致的本地包。不要为复布重画电路、重新匹配库件或同步未经核实的网表变化。
3. 按[本机 Agent](../SKILL.md)核对 session、工程和当前文档。清线前冻结参照的板图、焊盘网络、位姿、铜、锁定对象、规则、飞线和 DRC。保留原生快照或可恢复的工程。先保存逐网几何，再选最挤的出口与相邻网留局部图。若要独立试走，先由评审侧保管参照，作图者只拿验空后的副本，首稿冻结再揭晓。提前看过作者路线就标为有参考练习。
4. 在练习工程内用[复制板子](https://prodocs.lceda.cn/cn/api/reference/pro-api.dmt_board.copyboard.html)创建配对副本。`dmt_Board.copyBoard` 接受源 **Board 名称**，返回新名称。等工程树就绪后重新列出 Board、PCB、原理图和图页 UUID。确认副本有独立文档，实际盘网、固定物和规则与参照一致。切到副本回读活动 PCB UUID 后才可写。对象 ID 若已变，按器件、物理脚号和几何重新映射。

若准备时间过长，先查[项目索引](../../../../training/self-study/PROJECT_INDEX.md)与本地 `training/runs/oshwhub/inbox/` 中同一作者同一版本的已授权归档。先核有线原稿和工程内配对，网页 BOM 差异单列。位号不同时用 Unique ID、物理脚号和网络成员对账，核原生变更清单。不能确认对应关系、或必须换件、换脚、重建原理图才能使用时换题。用户要求新项目时仍从广场选取，旧归档只作回归。不要为了筛项目先画预览、重建题库或批量导出制造资料。

例如[孙博士研究所的 CH32V003 最小系统板](https://oshwhub.com/sunbooshi/ch32v003)有[网页与工程差异记录](../../../../training/self-study/M01.md)，取其中几个库件重画不能算该板复布。另见[流水灯原板的焊盘对照](../../../../training/self-study/A01.md)。两例仅说明对照方式，不视为新题或授权。

## 在副本清线

先读[布线风格](../../pcb-routing-style/SKILL.md)，列出可清线孔及保护对象。板框、封装内图元、固定填充、铺铜母区、锁线、地缝合孔、散热孔和机械孔均须分类。若清除范围可能包含应保护的对象，缩小范围或更换练习板。不得默认为锁定图元一定会被跳过。

用 `apiSearch` 查宿主可用性和权限。[clearRouting](https://prodocs.lceda.cn/cn/api/reference/pro-api.pcb_document.clearrouting.html) 会直接清除当前板的布线，**没有预览步骤**。通过 `online_call` 的 `apiCall` 传入路径和位置参数。写入需要授权、`write=true`、`projectId`、副本 PCB 的 `documentId` 和每次独立的 `requestId`。仅在整板清线获准且范围吻合时用 `all`。局部清线要在选中前和执行前都确认当前文档仍为副本。

| 练习范围 | `path` | `args` | 调用前确认 |
|---|---|---|---|
| 整板 | `pcb_Document.clearRouting` | `["all"]` | 整板所有可清对象均在授权内 |
| 单网 | 同上 | `["net"]` | 仅选中目标网的一段导线，允许清掉该网全部分支 |
| 一处连接 | 同上 | `["connection"]` | 仅选中目标导线，预先界定允许断开的焊盘、节点及线孔 |

**高亮和选中是两种操作。** 局部清线前在专用副本用 `pcb_SelectControl.clearSelected` 清除旧选区，再用 [doSelectPrimitives](https://prodocs.lceda.cn/cn/api/reference/pro-api.pcb_selectcontrol.doselectprimitives.html) 传 `args: [["副本导线ID"]]`。用 [getAllSelectedPrimitives_PrimitiveId](https://prodocs.lceda.cn/cn/api/reference/pro-api.pcb_selectcontrol.getallselectedprimitives_primitiveid.html) 确认选区恰好是该 ID，核对其网名、层和端点。切过窗口或换过选区须重查。不要把网名或线 ID 当成 `clearRouting` 的参数。接口不可用且已获界面操作授权时，可在同一目标使用[布线 → 清除布线 → 连接／网络／全部](https://prodocs.lceda.cn/cn/pcb/route-unroute/)，不能用启动自动布线代清线。

仅清已核选区所对应网络时，`online_call` 参数如下。替换占位值，检查 `result` 及实际写集。

```json
{
  "session": "SESSION",
  "method": "apiCall",
  "args": {
    "projectId": "PRACTICE_PROJECT_UUID",
    "documentId": "WORK_PCB_UUID",
    "requestId": "NEW_REQUEST_ID",
    "path": "pcb_Document.clearRouting",
    "args": ["net"]
  }
}
```

清线返回成功也要立即查差异。核对实际消失与残留的 LINE、ARC、VIA、泪滴和派生铜，逐个验证保护对象，不能假定过孔随线全部消失。对残留对象先查归属，禁止按图元类型批量删除。预期断点仍有连接时追查并联支路、同网铜区和重铺状态。超时、结果不明或越界时隔离副本，先查原请求、工程树和实际对象，不重发、不保存越界变更。确认写集后保存并重开，目标范围待清线孔归零且保留项吻合，才将这版标为清线基线。

## 边画边看，同一视角比

调用示例见[画布截图与整网高亮](canvas-review.md)。首次可比结果只需一组真实端点的原图、复布图、同网几何与增量检查。后续沿用基线，遇到疑点才补充特写。对照图与测量只在对应版本有效。

- 从清线基线派生练习副本。根据端点、出口、障碍与参考面自主决定顺序。只用显式线段和过孔，逐组回读并核对写集。不改布局，不走自动寻路、`routeCopy` 或 LCEDA CLI。需要回摆时另开布局题。
- 对照版和复布版分别绑定自己的 `projectId`、`documentId`。用 `captureCanvas` 的 `fit: true` 取全图。局部改用相同 `region`、层显示与方向，先取普通图，再在专用无高亮 PCB 窗口传同一 `net` 取高亮图。看实际返回图并核对 `frameChanged`。旧版可用 `captureBoard` 取 PCB 图。高亮范围是整网，分支仍需按[物理焊盘对](../../pcb-routing-style/references/pin-paths.md)追踪。看不到差异先核网名、可见层、视口与图片来源，不能据此认定已连通。
- 同一焊盘对并排报作者、首稿、修订的盘外线长、真实折点、换层、最近障碍、邻网代价和回流缺口。指出一个具体差异及验证办法。每次只改一个主要决策，保留失败方案。只完成局部就列剩余网。
- [重铺和保存重开验收](../../review-route-copy/SKILL.md)核全板及目标飞线、DRC 增减与留存、连通和非目标变化。仅在制造交付、实际铜或开窗有疑问、需要独立核验时取同版 Gerber 和钻孔，一版复用一套。无制造证据就标未验证。
