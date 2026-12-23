# ChatElectra 开发约定

按可独立验证的改动及时提交。完成一个功能、修复或文档更新后，检查差异，运行相关验证，只暂存本次文件并创建单一目的、说明清楚的 Git commit。

## 如何使用 Skill

按当前任务读取相关入口，专项表格、命令和案例按需查阅。用户要求、工程的电气与机构边界、可用工艺、器件硬限制和写入范围必须落实。推荐布局和路径可提出替代方案，用相同约束、焊盘对和回读证据说明代价。不要把某板的阈值、角度、器件或面别套到其他板。

## 项目启动先确认制造工艺

新板、整板重画、换厂或换层叠，首轮按[制造确认](.agents/skills/plan-pcb-fabrication/SKILL.md)补问未决的免费打样、付费边界、盘中孔等特殊工艺和装配。锁定选型前核最新接单公告、组合与券面并记录。只读和原工艺内局部修改不重问。

改 DRC 先留基线。普通线宽和间距最小值尽量取本单允许下限，保留宽松区域默认值和关键网络、安全间距。保存重开核对实际生效值。

## 原理图选型与紧凑布局

- 选型、画原理图或摆件前读[原厂示例复现](.agents/skills/pcb-routing-style/references/example-layout.md)。有适用示例按图落实电路、型号、尺寸、封装、外围、摆放与走线，优先于旧图和通用小型化偏好。逐图列差异、理由和验证。换型同步配对原理图、PCB、接口和 BOM，逐脚核网络、料号与极性。
- 新选电源读[电源设计](.agents/skills/design-power-supply/SKILL.md)，优先评估 TI 集成方案与 WEBENCH，无法求解时用原厂资料继续。入口保护、受电或多源切换逐路查[集成受电](.agents/skills/design-integrated-sink/SKILL.md)。主动指出原理图、选型和可布性问题。
- 整板与功能组先读[试排流程](.agents/skills/place-interface-group/references/placement-workflow.md)。锁定机构与插拔面，交叉选取外围，按实际焊盘比较去耦、复位上拉和收发支路。原厂未指定时依[封装检查表](.agents/skills/place-interface-group/SKILL.md#选封装与排焊盘)评估小封装。MCU 成束绕行时比较可换脚序、顺逆 45° 等朝向、调试口与跳帽移边、小晶体和双面贴装。按关键路径与回流收紧可调板框。

## PCB 布线约定

- 整板、为走线布局、自动或手工布线、改线和验收先读 [pcb-routing-style](.agents/skills/pcb-routing-style/SKILL.md)。普通走线尽量横平竖直，主干平行，短 45° 转角。比较焊盘直出与斜出。受约束网络优先信号完整性和关键回路。[Type-C 专项](.agents/skills/review-highspeed-layout/references/usb-type-c.md)另查。
- 主功率先画连续铜区。新建或重做铺铜时同网焊盘和过孔默认直连，内电层单核。发散只用于原厂、装配或用户明确要求的焊盘，记录位号、理由与验证。[重铺复核](.agents/skills/pcb-routing-style/references/layout-decisions.md#铜区和导线只承担各自需要的连接)查重复线、圆头外凸与邻网缩颈。
- 整板查全网，局部不扩改。按实际回读单列最长斜段、长斜段数量、非标准角度与保留理由，另报 DRC、飞线和未验证项。

## 通过 ChatElectra 操作嘉立创 EDA

在可信工程使用[官方 LCEDA stdio MCP 与工作台](README.md)。用户要观看时用 `list_visible_eda_sessions` 识别窗口，板级操作走该窗口插件。本地工程可用 `open` 配 `headless:false`，复核路径、标题与 session。用 `listProjectBoards` 查目录，`openProjectBoard` 按工程和 PCB UUID 激活。保存后保留可见副本，可用 `locateObject` 定位并用无 region 的 `captureBoard` 或 `capture_board_view` 检查。

按需用 `create_local_project` 和 `open_local_project` 创建并打开返回的 EPRJ3，重新绑定新 session 和工程 UUID。已有工程加空白配对板用 `create_project_board`。创建或重启先复查目录，避免重复。[版本与步骤](companion/README.md#在可见窗口建工程和-board)

1. 核对目标 session、`external.chatElectra.bridgeInfo()` 和 `inspectBoard`，后续传回读的 PCB UUID，取完分页。选线宽或诊断飞线前用 `inspectNetRules` 核规则、单位、层与例外，`inspectRegion` 查障碍与焊盘，`diagnoseConnection` 查指定层直连。核 `hasMore`、`unmodeled` 和规则来源。
2. 改位先 `previewPlacement` 再 `applyPlacementCopy`。指定拐点用 `routePathCopy`，宿主求解用 `routeCopy`。普通双焊盘自动找路按[指定网布线](.agents/skills/route-selected-nets/SKILL.md)绑定网、层和 mil 矩形，只读预览后沿用参数及 baselineId。
3. 创建副本会修改工程。明确授权范围，重试复用同一 requestId。原生布线前 `capture_native_route_baseline` 绑定源板、网络、层和请求。作业 completed 后在活动副本 `review_native_route_copy` 核增删改。保留写集通过的副本用 `save_reviewed_native_route_copy` 并核 saved。
4. 将副本 UUID 绑定[验收](.agents/skills/review-route-copy/SKILL.md)，报告源板、副本、对象、回读、连通性、DRC 和制造缺口。[锁线夹具](tests/cases/locked-guard/README.md)可独立复验保护对象。
