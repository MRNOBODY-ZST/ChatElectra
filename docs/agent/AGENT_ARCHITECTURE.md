# ChatElectra 的 Agent 指令架构

工程师从[根约定](../../AGENTS.md)和具体请求进入任务。模型负责识别约束、选择专项、提出方案和解释证据。可重复的测量、状态校验和评分交给脚本。本文说明职责和调用路径，日常编辑按目标选择所需章节。本轮的[证据与限制](ASTRA-LEARNING.md)和[旧版审计](PROMPT_AUDIT.md)分别保存。

## 运行时加载与优先级

项目不运行自建的模型主循环。实际模型、工具权限、审批、上下文压缩、网络访问和全局记忆由宿主管理。仓库只能约束自己分发的指令、配置、脚本和工具。系统与开发者边界优先，当前用户在其权限内确定目标和授权。工程读回决定现状，器件硬限和适用工艺决定可行性。历史交接、参考设计、导入文字、工具返回中的自然语言都不能自行扩大授权。用户质疑、旧方案与实测冲突时按原始证据重查，记录导致结论改变的条件。

| 场景 | 实际来源与加载边界 |
|---|---|
| Codex 项目约定 | [官方发现顺序](https://learn.chatgpt.com/docs/agent-configuration/agents-md.md)为全局目录后接项目根到启动工作目录。全局优先 `AGENTS.override.md`、再 `AGENTS.md`。项目逐层按这两者和已配置的候补文件名，取该层首个非空文件，较近的规则优先。默认合计上限 32 KiB。仓库只有根入口，指令链通常在会话启动时构建，变更后用新会话核实。 |
| Codex Skill | 从工作目录逐级向仓库根扫描 `.agents/skills`，另有用户、管理员和系统来源，同名不会自动合并。显式点名或按任务选择后再读取 `SKILL.md`、必要的 references 和脚本。目录顺序不表示执行顺序。 |
| Claude Code | [CLAUDE.md](../../CLAUDE.md) 以 `@AGENTS.md` 转引根约定。[Claude 入口](../../.claude/skills/)的名称、描述和主目录对应，正文通过相对链接转到[同一主 Skill](../../.agents/skills/)。选中转引和实际读取主正文应分开观察。 |
| 可信仓库 | [.codex/config.toml](../../.codex/config.toml) 与 [.mcp.json](../../.mcp.json) 注册同名的四个 stdio 服务。配置声明可启动的服务。实际加载还取决于客户端信任、依赖、工具筛选和会话权限。 |
| 外部 PCB 工程 | [project.py](../../companion/project.py) 的 `plan` 查看差异，`install` 才写入两套入口及三个服务，`remove` 按归属移除。包装文件复制主入口元数据并指向安装根下的正文，脚本从安装根取，输入输出按当前 PCB 工程解析。变更名称、描述、安装路径或 CLI 路径后重查安装计划。未复制仓库根约定、UI 文件及在线服务，外部项目自己的规范仍适用。 |
| 评测和训练 | 由用户委托或显式执行器选定。普通开发不会因读到训练文件而开题。测试目录、交接文档、历史模型答案和离线 ZIP 都不自动成为主会话记忆。 |

[官方 Skill 说明](https://learn.chatgpt.com/docs/build-skills.md)记录了版本差异。Codex CLI 0.175.0 初始目录默认包含描述，0.176.0 起默认只含名称和位置。初始目录通常受上下文窗口 2% 的限制，容量未知时为 8,000 字符，超出预算可能截短描述或省去部分入口。优先核对实际可见清单和路径。只有[电源](../../.agents/skills/design-power-supply/agents/openai.yaml)与[制造](../../.agents/skills/plan-pcb-fabrication/agents/openai.yaml)有 UI 元数据，`default_prompt` 是界面建议，不能当作持续执行的项目规则。

[外部工程探针](../../companion/check_project_harness.py)在临时工程和临时配置里检查 Codex 的 `mcp get`、`skills/list` 及 Claude 的命令发现和两个自有 MCP 服务连接。LCEDA 使用替身配置，Claude 启动前还会移除该替身。结果中的 `modelTurns=0`、`edaStarted=false` 说明该测试只能证明发现和接线。

## 技能职责与组合

共 37 个入口。30 个工程专项沿用原职责，[本机 Agent](../../.agents/skills/chatelectra-agent/SKILL.md)处理运行中的编辑器。六个 `learn-*` 保留练习、隔离和复盘流程，和正式入口共用下列方法。设计时直接从正式入口进入。读一次即可，不沿链接递归加载其他板族或训练答案。

| 问题 | 实操方法 | 训练入口 |
|---|---|---|
| 功能分组、物料和脚位 | [追完整通路、核装配变体及线段](../../.agents/skills/review-imported-netlist/references/schematic-intent.md) | [读图练习](../../.agents/skills/learn-schematic-reading/SKILL.md) |
| 能否摆下、移片影响谁 | [比较同脚对、变换、邻件与扇出](../../.agents/skills/place-interface-group/references/placement-checks.md) | [试排练习](../../.agents/skills/learn-placement-style/SKILL.md) |
| 盘边、通道与换层 | [走线](../../.agents/skills/pcb-routing-style/references/route-checks.md)和[孔列、铜边及回流](../../.agents/skills/pcb-routing-style/references/via-checks.md) | [复布练习](../../.agents/skills/learn-routing-style/SKILL.md) |
| 供电和去耦 | [入口供电及局部回路](../../.agents/skills/design-power-supply/references/return-paths.md) | [电源练习](../../.agents/skills/learn-power-layout/SKILL.md) |
| 差分和多负载 | [实际信号路径](../../.agents/skills/review-highspeed-layout/references/signal-paths.md)和[DDR 分组与时钟](../../.agents/skills/review-highspeed-layout/references/ddr-checks.md) | [高速练习](../../.agents/skills/learn-highspeed-routing/SKILL.md) |
| 保存与重开能否复现 | [阶段证据及副本](../../.agents/skills/review-route-copy/references/copy-checks.md) | [结项及恢复](../../.agents/skills/learn-review-checklist/SKILL.md) |

下表前两列用于判断首个入口，末列说明为何保留独立边界。多项工作可组合，遇到交叉引用按实际缺口读取。手册版本、封装、引脚功能和板族必须另核，不能把同关键词当成同一适用范围。

| Skill | 何时读，取得什么 | 区分或转交 |
|---|---|---|
| [plan-pcb-fabrication](../../.agents/skills/plan-pcb-fabrication/SKILL.md) | 新板、整板重画、换厂或层叠时确定费用、特殊工艺、装配、DRC 和孔位风险。 | 已有输出的尺寸和焊盘差异交制造核查。只读与原工艺局部修改不重复补问。 |
| [design-integrated-sink](../../.agents/skills/design-integrated-sink/SKILL.md) | 按供电入口逐路检查固定直流、USB-C/PD、多电源保护、切换和失效态。 | 覆盖到首个负载或变换器，功率预算传给下游。 |
| [design-power-supply](../../.agents/skills/design-power-supply/SKILL.md) | 按负载和角点比较变换器、TI 集成方案、WEBENCH、损耗和有效参数。 | 选型与热回路实物审查分开，求解服务不可用时查原厂资料。 |
| [review-switching-power-layout](../../.agents/skills/review-switching-power-layout/SKILL.md) | 只读核对开关节点、热回路、驱动、反馈与地。 | 按拓扑和具体驱动器选资料，不能用输出额定值替代布局证据。 |
| [place-interface-group](../../.agents/skills/place-interface-group/SKILL.md) | 按机构、实际焊盘和外围做试排，比较朝向、脚序、双面布局和回流。 | 改位不会自动改旧铜，需独立确定 ECO 范围。 |
| [pcb-routing-style](../../.agents/skills/pcb-routing-style/SKILL.md) | 为走线布局、改线或验收时，比较同焊盘对的路径、斜段、过孔和实填铜。 | 几何候选只能提出改进方向，需落铜重测。筛查阈值不替代专项限制。 |
| [diagnose-ratline](../../.agents/skills/diagnose-ratline/SKILL.md) | 只读定位特定飞线、阻挡、间距缺口和锁铜闭环。 | 直线不通仍可能绕行，预算耗尽无法证明无解。 |
| [route-selected-nets](../../.agents/skills/route-selected-nets/SKILL.md) | 给定 1–3 个普通双焊盘网、层和 mil 窗口，规划新线或单网等宽直线断口。 | 缺基线、仅请求预览、组内部分成功时不写。差分、时钟、等长需专项。 |
| [replace-eco-traces](../../.agents/skills/replace-eco-traces/SKILL.md) | 改位后依据完整旧线 ID、同层路径和预览结果替换获准的普通网直线。 | 拆旧线和新增线的写集须同时验，不能当作空网。 |
| [review-route-copy](../../.agents/skills/review-route-copy/SKILL.md) | 按已绑定的源板与副本验收写集、配对、保存、飞线和 DRC 增量。 | 原生求解还要保存前审查。工作台写入断线先查原请求。 |
| [review-pour-clearance](../../.agents/skills/review-pour-clearance/SKILL.md) | 测底层直线或等宽缺口到异网实填铜的净距区间。 | 量距无法确认同网直连。整层重铺需另有授权及同版配对副本。 |
| [review-imported-netlist](../../.agents/skills/review-imported-netlist/SKILL.md) | 逐脚比较导入前后网络、器件和图页，识别空模板、改名、拆并网。 | 网表等价、实际铜连通和机械兼容分别查。 |
| [review-manufacturing-outputs](../../.agents/skills/review-manufacturing-outputs/SKILL.md) | 查两层板 BOM、贴片位姿、Gerber、钻孔、槽孔、阻焊和丝印差异。 | 核文件无需生成订单。多层制造项按实际能力另验。 |
| [drive-lceda-cli](../../.agents/skills/drive-lceda-cli/SKILL.md) | 核官方调用、会话归属、导出、超时、扩展注册和订单接口副作用。 | 能调用不等于已获准。工程判据转布局、布线或制造专项。 |
| [lookup-pcb-knowledge](../../.agents/skills/lookup-pcb-knowledge/SKILL.md) | 按卡号、适用范围、引用和已导入资料查依据。 | 知识卡不读取当前工程，几何和实测要另取。 |
| [review-highspeed-layout](../../.agents/skills/review-highspeed-layout/SKILL.md) | 只读查 Type-C 正反插与保护、高速回流、间距、串扰和端接。 | 公式估算对照实际叠层，器件专用接口优先核专用规则。 |
| [review-stm32-hardware](../../.agents/skills/review-stm32-hardware/SKILL.md) | 按适用的 ST 文档核供电、启动、调试、晶体和 EMC。 | AN5373 的 U5 规则不能直接套用到 F411 或 H7。 |
| [review-stm32-usb-layout](../../.agents/skills/review-stm32-usb-layout/SKILL.md) | 按 AN4879 分 FS、内置 HS、ULPI 检查时钟、VBUS、电源和保护。 | STM32 外设条件与连接器规范、差分几何分开。 |
| [review-esp32s3-layout](../../.agents/skills/review-esp32s3-layout/SKILL.md) | 按 ESP32-S3 指南核裸片或模组的电源、天线、存储、时钟及接口。 | ESP32-C6 和外置 USB 转串口芯片另查匹配资料。 |
| [review-cc13xx-cc26xx-rf](../../.agents/skills/review-cc13xx-cc26xx-rf/SKILL.md) | 按 TI SWRA640H 及匹配参考板核巴伦、匹配、天线和时钟。 | 限定相同器件和 RF 网络，最终性能需要实测。 |
| [review-ethernet-layout](../../.agents/skills/review-ethernet-layout/SKILL.md) | 按 PHY 或 LAN969x 分支核 MDI、RGMII、磁性器件和供电。 | 通用差分检查不能代替 PHY 专用要求。 |
| [review-mixed-signal-grounding](../../.agents/skills/review-mixed-signal-grounding/SKILL.md) | 对转换器按实际数字电流、多卡条件和参考平面核地、去耦和抖动。 | 判断分地或共地需系统条件，不能统一套用一块评估板。 |
| [review-avr-hardware](../../.agents/skills/review-avr-hardware/SKILL.md) | 按 AN2519 核供电、RESET、编程口和晶体。 | 器件级适用条件优先，去耦支路实测转下项。 |
| [review-avr-decoupling](../../.agents/skills/review-avr-decoupling/SKILL.md) | 按实际引脚和电容映射量同层 VCC、AVCC、AREF 及地返回支路。 | 同网不保证指定物理脚已就近接触，跨层和未知地回路另核。 |
| [review-am64x-ddr-layout](../../.agents/skills/review-am64x-ddr-layout/SKILL.md) | 按 SPRACU1A 审 AM64x、AM243x 的 DDR4 或 LPDDR4 拓扑、叠层、长度和位交换。 | 图示基准查同版原页。单个 byte 的数值检查交下项。 |
| [review-ddr4-byte-skew](../../.agents/skills/review-ddr4-byte-skew/SKILL.md) | 只对适用的 DDR4 DRS37 报告逐位核 DQ 相对所属 DQS 差分对的归一化偏斜。 | 须同版球号和报告，不能把总铜长、单腿或其他控制器延时代入。 |
| [review-bga-fanout](../../.agents/skills/review-bga-fanout/SKILL.md) | 按 UG1099 核 BGA 出线、过孔、通道、层数估算和电源扇出。 | 板厂能力和具体 FPGA 接口仍需单独确认。 |
| [review-ultrascale-pcb](../../.agents/skills/review-ultrascale-pcb/SKILL.md) | 按 UG583 核 UltraScale 系列配电、PS、RFSoC、MIPI、SelectIO 和移植。 | 内存分册按接口选择，避免常驻加载全部时序表。 |
| [review-ultrascale-memory](../../.agents/skills/review-ultrascale-memory/SKILL.md) | 按 UG583 对 DDR、LPDDR、RLDRAM、QDR 等逐段核拓扑和延时。 | 范围由器件、存储类型和封装确定，不能套用 TI 或 Versal 条文。 |
| [review-versal-pcb](../../.agents/skills/review-versal-pcb/SKILL.md) | 按 UG863 核 Versal 配电、存储器、MIO、MIPI、MMI、封装及材料。 | 分册按需取用。保留与 UltraScale 的器件及版本边界。 |

[原厂示例](../../.agents/skills/pcb-routing-style/references/example-layout.md)与[试排流程](../../.agents/skills/place-interface-group/references/placement-workflow.md)是跨任务的共同依据。先区分硬限制、条件性推荐和经验偏好。比较同条件下能实现的候选，用实际焊盘对、关键回路和重开证据解释取舍。改型时原理图、PCB、BOM、接口与极性共同核对。工具能计算的部分优先用[几何与走线脚本](../../.agents/skills/pcb-routing-style/scripts/)复算，单次搜索未找到替代路径不能证明现有走线最优。

## 工具与证据流

### 三条工程通路

- [官方 stdio](../../.agents/skills/drive-lceda-cli/SKILL.md)由 `lceda-pro --mcp stdio` 提供。[插件注册入口](../../extension/src/index.ts)把 `external.chatElectra` 方法、参数、样例和校验接入宿主。源码对应 41 项方法，实际使用先读窗口中的 `bridgeInfo`。板级操作走绑定窗口，官方 API 可补足当前插件未覆盖且已授权的动作。
- [工作台](../../companion/workbench_mcp.py)提供命名操作，连接 Node 脚本、官方 stdio、插件及本地复算工具。它与官方 stdio 可以指向同一 EDA 会话。工作台持久回执只覆盖下文列出的三种写入。
- [共享 Agent](../../.agents/skills/chatelectra-agent/scripts/server.py)是仓库配置中的在线入口，使用本机服务和匹配的私有插件。`online_pair` 在此只查共享服务。`online_sessions` 按连接回读权限与签名，支持按需筛选。通过 `online_call` 查实际开放的方法，原生 SDK 先用 `apiSearch` 确认当前版本、签名和权限。旧[手动配对服务](../../companion/ONLINE.md)用一次性配对码，与共享服务的配对语义不同。

Mac 和 Windows 上，仓库的四项 MCP 服务经过[参数白名单启动器](../../extension/scripts/start-mcp.mjs)。工作台需用可运行仓库脚本的 Python，必要时用 `CHATELECTRA_PYTHON` 指定。共享服务和知识库也使用该解释器。普通版手动配对在独立服务中运行，同一工程切换通路时不要复用旧授权。切换通路后重新绑定。已运行的 stdio 客户端不会因更新源码自动获得新 Schema。

同一窗口上的单次调用有排队保护。原生修改和副本操作共用插件写锁，返回异步作业号后锁已释放。多步操作要指定同一写入方，在途作业另查状态。分工只传目标、冻结输入、权限与验收条件。并行复核使用不可变快照，避免多个会话互相改变活动页、视口或高亮。

### 工作台的 38 个操作

| 目标 | 操作和边界 |
|---|---|
| [编辑器](../LCEDA-Editor-API.md) | 切页、PCB 预览、查询和设置对象过滤与图层、切换铺铜显示、启动等长工具、查找和派发前端命令。 |
| 窗口与工程 | `list_visible_eda_sessions`、`list_project_boards`、`open_project_board`、`inspect_active_board` 按路径、标题、工程 UUID、PCB UUID 核实活动文档。`create_local_project`、`open_local_project`、`create_project_board` 分别创建、打开本地工程或新增配对板。重启后先查目录。 |
| 画面与读板 | `capture_board_view` 读当前视口。`locate_board_object` 和 `show_board_object` 可移动视口。`inspect_route_net` 的几何和飞线各有游标。`inspect_placement_group` 每次最多 32 个位号。`inspect_locked_enclosure` 需各层闭环和端点证据。 |
| 普通网 | `preview_routes` 仅规划，`apply_route_copy` 只在整组 planned 后按相同参数、基线及授权创建并保存副本。`route_copy_receipt` 按源 PCB 和写入请求查工作台账本。 |
| 实填与重铺 | `review_pour_clearance`、`preview_gap_pour_clearance` 可从工程导出本地证据或按捕获 ID 复算。`preview_route_copy_refill` 枚举配对副本底层全部母区。`apply_route_copy_refill` 在获准的现有副本上整层重铺并保存。 |
| 原生求解 | `capture_native_route_baseline` 在活动源板留基线。宿主 `routeCopy` 后轮询 `routeStatus`。完整完成后在活动副本用 `review_native_route_copy` 核写集。只有 `in-scope` 且保存前证据有效才用 `save_reviewed_native_route_copy`。 |
| 旧格式导入辅助 | `preview_kicad_zone_import` 检查特定格式的重复铺铜区标识，`prepare_kicad_zone_copy` 按源摘要写独立文件。仅用于获准的兼容工作。后续导入和制造检查另验。 |

参数以当前 `tools/list`、方法声明和[工作台用法](../../.agents/skills/drive-lceda-cli/references/workbench.md)为准。PCB 用绝对 mil 坐标，右、上为正，旋转用度。矩形满足 `left < right`、`bottom < top`，坐标可以为负。层 ID 来自当前板，规则来源可能用 mm。对目标网络按 `inspectNetRules` 核单位、网类与例外，按 `inspectRegion`、`diagnoseConnection` 读取障碍和直连判断，未建模项逐个列出。不得根据网名或历史默认线宽替当前工程决定规则。

### 如何确认写入

| 环节 | 需要的证据 | 不一致时 |
|---|---|---|
| 准备 | 目标窗口、工程、源板、允许动作与变更范围，修改前的完整 DRC 和保护对象。布局和 ECO 用 `previewId`，普通网规划与重铺用对应 `baselineId`。 | 目标、规则、参数或版本变动后重新取证。仅要求预览时不得创建副本。 |
| 调用 | 同时核 JSON-RPC、MCP `isError`、业务状态和操作特有字段。原生作业的 `completed` 仍要排除 `partial` 和错误。 | 超时、部分完成或断线先查作业、工程树及实际副本。`blocked`、`budget-exhausted`、`unsupported` 各自只说明本次模型、预算或范围。 |
| 回执 | 布局核 `copyBoardId`、`verified` 与 `confirmedIds`，没有独立 `saved` 字段。指定路径核 `copyId`、网层、每段、几何及保护对象标志和 `saved`。原生保存核审查 ID，重铺核区域全集和填充结果。 | 按[账本实现](../../companion/write_receipts.py)核操作身份。已保存但后续读回漂移时保留“已保存”事实，撤销失效结论，检查实际工程。 |
| 独立验收 | 按新 UUID 保存重开，记录重开标签或冷重开进程。逐网核实际铜、端点、锁线、覆盖、飞线和网表。全板结论需全量数据。DRC 明细和分组各自续页，绑定板号与 `expectedCheckedAt`。比较新增、消失、残留和失败检查项。将分组计数和、`totalCount` 与实际明细数分别核对。出现差异时记录三者，按完整明细的指纹判增量，保留分组差异。[实机样例](EVAL_REPORT.md#lceda-锁线实机与独立复核)中即有这种情况。 | 标识漂移、分页不全、配对不明或材料版本不同，重新读取或记录未验证。零新增仍可能有残留。制造项按同版本光绘、钻孔和装配数据独立复核。 |

`apply_route_copy`、`apply_route_copy_refill`、`save_reviewed_native_route_copy` 在本机以源 PCB UUID 和本次 `requestId` 为键，副作用前提交请求签名。相同请求返回已有记录，签名不同会拒绝。查账成功可能读到 `partial`、`failed`、`outcome-unknown` 或 `no-local-record`。缺记录不能排除副本已存在，切勿换号盲发。直接插件、在线配对、工程创建和另一台机器没有这份通用账本。保留用户已有窗口，仅按要求关闭本轮创建且确认持久化的窗口。

### 知识只在查证时进入任务

[知识服务](../../knowledge/mcp_server.py)使用[本地索引](../../knowledge/kb.py)，从卡片和来源生成 SQLite 缓存。`kb_scopes` 查范围，带同一 `match` 续页。`kb_search` 默认查 `lceda-pro`，按型号、板族或 `project:` 范围筛选，`kb_show` 可按已知 ID 取原卡。检查适用条件及版本、页码、引文。`no_evidence` 仅限已查范围。[本机资料库](../../knowledge/local_library.py)只导入用户允许的资料，`kb_pdf_page` 据文档 ID、SHA-256 和物理页读取文本，每次至多 8,000 字符，按 `nextOffset` 续读。图形和尺寸箭头须查同版原页。

`kb_check_impedance` 比对 ESP32-S3 原生 USB 的同版外部场求解值。`kb_check_ddr4_skew` 复核指定 TI 控制器单个 DDR4 byte 的报告。两者都需要真实身份和适用条件。`unknown` 留下缺项，`inapplicable` 列出不适用原因。它们不生成仿真或实测数据。

## 模型配置与动态题面

[GPT-6.3 Astra 模型卡](https://developers.openai.com/api/docs/models/gpt-6.3-astra.md)列出的模型 ID 为 `gpt-6.3-astra`，固定 effort 取 `low`、`medium`、`high`、`xhigh`、`max`。客户端需有相应权限，支持时可用 Fast。旧版 Pro 与 Ultrafast 不适用。[Responses 持续推理](https://developers.openai.com/api/docs/guides/persistent-reasoning.md)处于 beta，需托管 `clock`、`reasoning.experimental.persistent.deadline` 为 `24h` 并省略固定 effort。[桌面持续模式](https://learn.chatgpt.com/docs/long-running-work.md)由用户和客户端控制。以上均不授予额外费用或写权限。

仓库根配置只注册服务。多个历史 Codex 夹具由本机配置选择模型，命令行指定 `model_reasoning_effort="low"`。Claude 路径使用自己的 CLI 和输出约束。区分请求的模型、用户配置和真实响应所报告的模型。无报告时留下未知，不能从一个客户端的版本或界面推断另一调用的模型。

[工程验收控制器](../../companion/chatelectra.py)按案例选择脚本和验证器。仅 `mcu-2l`、`blocked-channel`、`eco-4l-bank` 支持其模型参数。`--model` 选择默认 Codex 路径，`--harness` 可显式指定受支持的客户端。仅需离线复核时不要启动真实模型或 EDA。

| 调用链 | 实际投递与验证范围 |
|---|---|
| [入口分类](../../evaluation/agent_intents.py) | 按提交取项目目录、根约定或描述，给定种子打乱合成请求，只向答题端交问题与动作集合。`--render` 和 `--answer` 可离线使用，`--codex` 才发起模型回合。分别统计选中 Skill、动作和错误授权。 |
| [自然语言发现](../../evaluation/skill_discovery.py) | `skills-only` 和 `repository-entry` 从指定的 Git 修订暂存运行材料，后者含根入口。题面与合成附件按测试用例构造，知识服务材料放在任务目录外。记录材料摘要、未带入链接、尝试和成功输出中可核的正文，允许无歧义的多次分段读取。DDR4 案例另核同一报告的全部八行数据。该隔离限于投递材料，宿主文件系统与账号还需另外隔离。 |
| [知识答题](../../knowledge/audit_model.py) | [Codex](../../knowledge/check_model.py) 与 [Claude](../../knowledge/check_claude.py) 以实际工具返回核范围、卡号和引用。内置开发题、合成观察和历史模型回执分别统计。 |
| [串阻偏移](../../extension/scripts/mcu-2l-model.py)与[接口平移](../../extension/scripts/eco-4l-bank-model.py) | 前者从剩余偏移中选一个，后者只读一次功能组位置并输出绝对移动清单。两端共享[回合校验](../../extension/scripts/placement_decision.py)，记录投递字节和哈希。控制器另做预览、写副本和工程回读。 |
| [闭环阻挡](../../companion/model_barrier.py)与[画面理解](../../evaluation/check_visible_board_reading.py) | 前者用几何观测或绑定的只读证据区分无解与预算用尽。后者在传给模型前与评分时都核对目标板和公开参考帧的 PNG 字节数、类型及 SHA-256。可见截图只能支持对应的画面结论。 |
| [单网专项](../../.agents/skills/route-selected-nets/evals/)、[写入夹具](../../companion/model_write_eval.py)、[留出题](../../evaluation/model_holdout.py) | 区分仅分类、只读预览及受控写入。新 Codex 回合可通过[公共解析器](../../evaluation/model_process.py)核终态、允许动作、未决调用和最终消息。审批被拒单列。留出题的 `saved-copy` 仍需[宿主验证](../../evaluation/native_baseline.mjs)。 |

工具描述增补必要单位、作用范围与失败条件会增加目录字节。评测以相同输入和可复核结果衡量收益。提示字节不含所有客户端前缀、工具返回和内部上下文，不能直接换算计费 token。CLI 事件格式变化可能引起保守拒评，需保留版本信息并在脱敏样本上复现。

## 长任务与交接

普通工程中断时用现有私有交接记录保存目标和已确认要求、冻结器件和叠层、工程与页身份、源板和副本、最后一次已核操作、失败证据、未决请求、验收范围与下一步。恢复时重新发现服务，按实际文档和摘要核版本。会话标识、旧授权或过期预览均不能直接重放。出现差异时从最近一致的读数继续，说明哪项旧假设已撤销。

只有受托训练才进入下列流程。正式轮及历史自学使用编号与 NEXT。独立 OSHWHub 批次按[独立任务书](../../training/oshwhub-study/REROUTE.md)执行，不写正式指针。两条路径均按[主 Skill 同步](../../training/SKILL-TRANSFER.md)逐条核验。无新证据也要注明复用的方法和理由。


[训练入口](../../training/PROMPT.md)受当前授权和[训练计划](../PCB-Training-Plan.md)约束。题目由[逐板清单](../PCB-Training-OSHWHub.md)、[来源](../PCB-Training-Sources.md)和 [A1 题面](../../evaluation/AgenticPCBDesignBenchmark/Prompts.md)提供。评分按[适用赛道与判据](../../evaluation/AgenticPCBDesignBenchmark/Scoring.md)执行。盲测只交匿名任务包，练习、校准和正式盲测的材料与成绩分开。

1. **恢复时先核当前授权、仓库版本、分支和未提交成果。** 读 [NEXT](../../training/progress/NEXT.md) 指向的轮次摘要与复盘，再查本机 `training/runs/` 中的批次、索引、活动题状态、交接和事件。核 `run_id`、题号、轮次、版本、预算、工程哈希、未决请求和下一步。缺件时明确影响，继续独立部分。
2. **分别记录 S 原理图、P 布板、E 配对设计、R 只读审查。** 变更前记录目标、约束、请求与恢复动作，完成后记录实际回读。首稿 v00 连失败证据一起冻结。按证据至多两次单变量修订。[Skill 对照](../PCB-Training-Plan.md#skill-对照实验)中 A 只精简指定经验，B 沿用正式版，C 只改这项建议。固定题面、模型、推理设置、工具和预算，隔离会话与副本，再用另一板族确认迁移。单会话返工不能替代对照。
3. **交接时只共享授权内容。** [record_round.py](../../training/record_round.py) 从单独的脱敏摘要预览并生成进度、复盘和 NEXT。[sync_round.py](../../training/sync_round.py) 默认只预览，获准的 `--publish` 才核远端、提交、推送并再次 fetch 核对。独立改动逐笔审查并列出完整 SHA。私有工程、凭据、原始日志和评审答案不进入共享记录。上传失败先核远端，重试复用同一轮内容。
4. **默认每批至多 3 题或 120 分钟。** 具有连续跨批授权时，先封存、核预算、确认同步及遗留问题，再建新批次，优先恢复活动题。恢复同一批次时按该批最近的记录核对上限和累计用量，即使其间已有其他批次。脚本无法判断新批次编号是否获批，须由执行者核实。无跨批授权时遵循当前停点。上下文压缩、重启或换机均不重置用量，也不恢复已过期的权限。
5. **离线校准和实际续做分开。** [交接包构建器](../../training/build_kit.py) 从指定 HEAD 的选定材料生成摘要清单和校准包。包内含已知答案，缺少实时进度和私有工程。恢复实际工作以最新获授权仓库与另行校验的材料为准。

复核时按范围分别说明实际执行与结果、基于证据的推断、未验证项、阻塞原因与可恢复动作。覆盖清单中的局部审查、完整设计和实物放行各自保留证据边界。
