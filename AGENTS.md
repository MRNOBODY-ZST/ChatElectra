# ChatElectra 开发约定

开发时按可独立验证的改动及时提交。一个功能、修复或文档更新完成后，检查本次差异，运行与改动相关的验证，再创建 Git commit。

每个提交聚焦一个目的，提交说明写清改了什么。只暂存与本次改动有关的文件。

## 项目启动先确认制造工艺

新 PCB、整板重画、换厂或更换层叠时，第一轮就按[打样与制造工艺确认](.agents/skills/plan-pcb-fabrication/SKILL.md)询问尚未明确的免费打样目标、付费边界、盘中孔等特殊工艺和装配条件。先查本项目已有决定，别等到画完才问。锁定选型与封装前核对板厂最新公告、可接单组合与券面，记录结论。只读审查和不改变工艺的局部修改无需重复询问。

按本单可用制造能力、装配与电气要求逐类设置 DRC。普通信号最小线宽与间距尽量取允许下限，保留宽松区域默认值、关键网络和安全间距。调小前留存基线，核对实际生效值。

## 原理图选型与紧凑布局

选型、画原理图和摆件前必读[原厂示例复现](.agents/skills/pcb-routing-style/references/example-layout.md)。有适用的典型应用、示例原理图或 PCB 时，按图实现对应电路、摆放和走线。示例指定的型号、尺寸、封装与外围组合优先于旧图和通用小型化偏好。交付时按图号逐项对照实板，列出偏差、理由和验证。已有工程换型时同步更新配对原理图与 PCB，逐脚核对网络、极性和料号。

原厂未指定时，优先选满足额定值、有效容值、功耗、温升及装配条件的小封装。普通低功耗阻容按[布局检查表](.agents/skills/place-interface-group/SKILL.md#选封装与排焊盘)评估英制 0402、0201、01005。

整板和功能组布局先读[元器件试排流程](.agents/skills/place-interface-group/references/placement-workflow.md)。先定机构和接口，调试排针优先试可插拔板边。交叉选取功能组，按实际焊盘试排并列去耦、复位上拉和收发指示支路。MCU 出线受阻时分别比较调试口和跳帽让位、小封装晶体、双面布件。用关键支路长度和铺铜后的地回路决定位置，再收紧可调板框。

设计入口保护、受电或多源切换时按[集成受电流程](.agents/skills/design-integrated-sink/SKILL.md)逐入口分析。新设计或重选电源时先用[电源设计 Skill](.agents/skills/design-power-supply/SKILL.md)，优先找能取代分立功率管的 TI 集成方案，对照原厂典型电路与参考设计。TI WEBENCH 不可用时按原厂资料继续。主动指出原理图、选型、脚序和可布性问题。MCU 和排针比较换排、顺逆 45° 与其他可行角度，比较双面贴装。主功率先画连续铜区，重铺后查重复导线、圆头外凸与邻网缩颈。按[布局与铜区复核](.agents/skills/pcb-routing-style/references/layout-decisions.md)同步接口表与配对设计。

## PCB 布线约定

新建或重新设计铺铜时，同网焊盘和过孔默认直连，内电层单独核对。只有原厂、装配或用户明确需要时才对特定焊盘设置发散，记录位号、理由并验证。遵循[铺铜连接与实填复核](.agents/skills/pcb-routing-style/references/layout-decisions.md#铜区和导线只承担各自需要的连接)。

整板设计、为走线安排布局、自动布线、手工指定路径、局部改线和验收都先读 [pcb-routing-style](.agents/skills/pcb-routing-style/SKILL.md)。普通走线尽量横平竖直，主干平行，转角用短 45° 过渡。高速、高频、射频及其他受约束网络优先保证信号完整性和关键回路。Type-C 接口同时查[专项检查表](.agents/skills/review-highspeed-layout/references/usb-type-c.md)。

预览时比较焊盘直出和斜出。交付前按实际回读单列最长斜段、长斜段数量、非标准角度和保留原因，与 DRC 和飞线结果分开。整板任务不能只查正在优化的接口，局部任务不扩大改线范围。

## 通过 ChatElectra 操作嘉立创 EDA

Codex 和 Claude Code 是 AI 入口。在可信工程内使用项目的官方 LCEDA stdio MCP 配置。工具发现、调用示例和参数见 [工程桥接使用说明](README.md)。

用户想在桌面上观看时，使用工作台 `list_visible_eda_sessions({})` 辨认工程，所有板级操作通过目标窗口中的 ChatElectra 插件执行。需要打开本地工程时，官方 MCP 的 `open` 支持 `headless:false`；复查返回的会话、路径和标题。0.7.0 的 `listProjectBoards` 可以从已加载的工程首页读取目录，`openProjectBoard` 按工程 UUID 和 PCB UUID 激活标签。把保存后的副本留在可见窗口，可用 `locateObject({boardId,id,scaleRatio:32})` 将视口移到改动，再用无 region 的 `captureBoard` 查看当前渲染。此过程由 Harness 调用 API 驱动。[一次实际可见的补线](docs/evidence/visible-led/README.md)

用户要求建本地工程时，调用工作台 `create_local_project`，用 `open_local_project` 打开其返回的 EPRJ3 路径，按返回的新 session 和工程 UUID 查询目录。已有工程增加一块空白配对板可调用 `create_project_board`，再按其返回的 PCB UUID 打开。这两个创建动作由 0.8.0 起的插件执行，插件重启后先核对工程目录和现有 Board。[创建与重开](companion/README.md#在可见窗口建工程和-board)

先确认目标 session，调用 `external.chatElectra.bridgeInfo()` 和 `inspectBoard`。后续调用传回读到的 PCB UUID，按需取页。在当前工程内新增布线副本属于工程修改，执行前明确目标网与用户意图。产生一个 requestId 并在重试时复用。原生布线前调用工作台 `capture_native_route_baseline`，绑定源板、目标网络、层和本次布线请求。作业 completed 后在活动副本调用 `review_native_route_copy`，核对实际新增、修改及删除。要保留写集通过的副本，调用 `save_reviewed_native_route_copy` 并核对 saved；该工具会先重新核验，再调用底层 `saveRouteCopy({jobId})`。连通性、DRC 和制造约束按[副本验收 Skill](.agents/skills/review-route-copy/SKILL.md)另查。

选线宽或诊断飞线前，用 `inspectNetRules` 查目标网和网络类的标称规则，核对层、单位与局部例外。用 `inspectRegion` 获取障碍物和焊盘，再用 `diagnoseConnection` 检查给定层上一根飞线的直连候选。查看 `hasMore`、`unmodeled` 和规则来源。要看当前画布，使用工作台 `capture_board_view({session,boardId})` 直接接收插件提供的 MCP 图像。需要单独保存图片时使用 README 中的 `capture-board.mjs`。

已有明确拐点时使用 `routePathCopy`；交给宿主求解时使用 `routeCopy`。器件位置使用 `previewPlacement` 预览、`applyPlacementCopy` 应用。将返回的副本 UUID 绑定到后续检查，回报比较的源板和副本、目标网络或器件、实际回读、DRC 结果和仍待验证的工程约束。

需要为普通双焊盘信号自动找路时，使用 [route-selected-nets](.agents/skills/route-selected-nets/SKILL.md)。绑定 session、源板、网名、层和 mil 矩形后，运行 `plan-selected-net.mjs` 获取只读候选。写副本时沿用预览的参数、baselineId 与本次 requestId。样板的断连、铜路和保护对象可以用 [锁线夹具](tests/cases/locked-guard/README.md) 独立验收。
