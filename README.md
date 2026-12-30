# ChatElectra

[实际设计入口及工具职责](docs/agent/AGENT_ARCHITECTURE.md) · [Learning 融合与实测](docs/agent/ASTRA-LEARNING.md) · [PCB 复布评测](evaluation/PCB-BENCH.md) · [每轮更新正式 Skill](training/SKILL-TRANSFER.md)

[L0–L8 硬件设计 Benchmark](evaluation/AgenticPCBDesignBenchmark/README.md) 收录 36 块板的可编辑原理图、出题 Prompt、逐板评分表和本地计分工具。

**跨账号练习**　[完整执行 Prompt](training/PROMPT.md) · [下一位 Agent 接手说明](training/README.md) · [训练计划](docs/PCB-Training-Plan.md) · [按 36 块基准板看 OSHWHub 项目](docs/PCB-Training-OSHWHub.md) · [选题库](docs/PCB-Training-Sources.md) · [离线交接包](training/PCB-Training-Kit.zip) · [校验文件](training/PCB-Training-Kit.zip.sha256)

授权后由执行 Agent [每轮同步脱敏进度和 Skill 复盘](docs/PCB-Training-Plan.md#每轮自动同步)，首轮发布后从 `training/progress/NEXT.md` 续做。改动通用建议前先做 [Skill 对照实验](docs/PCB-Training-Plan.md#skill-对照实验)。原始工程和私有进度保留在 Git 忽略的 `training/runs/`，换机器时单独交接。

**编辑器操作**　[13 个编辑器接口和调用示例](docs/LCEDA-Editor-API.md) · [实机菜单清单](docs/evidence/editor-0100/commands.csv) · [普通版验证记录](docs/evidence/editor-0100/live.json)。可以切页、打开 2D/3D 预览、修改过滤、切换铺铜和图层显示、查看整网线长，或启动差分等长工具。

**本机 Agent**　在仓库根运行 `npm --prefix extension run build:agent`，按[安装说明](.agents/skills/chatelectra-agent/SKILL.md)导入专用的 0.16.2 扩展。保留 0.15 的[单线和差分对补长预览与副本写入](.agents/skills/chatelectra-agent/references/length-tuning.md)。仓库默认的 `chatelectra_online` 由多个 Codex 和 Claude Code 会话共享，同一窗口共用权限，逐次执行调用。私有包含本机密钥，请勿分享。

**普通版与在线工程**　普通版 0.10.1 与私有版使用相同的扩展 UUID，按需选装一种。两者都能通过官方 MCP 和工作台访问桌面在线工程。普通版另支持[手动配对](companion/ONLINE.md)，需单独选择对应服务入口。

**当前进度**　[L3 Run05 双层 STM32F411 开发板](evaluation/AgenticPCBDesignBenchmark/Results/L3-STM32F411-Run05/README.md) 按常规 OSP 打样条件重画，去掉 U3 的 8 个盘中孔。58 网重开回读，普通线宽和线距下限均为 4 mil，12 个实填铜区直连，DRC 与飞线均为零。沿用 Run04 的 J2 双路并联取电针位，合计 15 W 目标待测分流和温升。[孔位对照](evaluation/AgenticPCBDesignBenchmark/Results/L3-STM32F411-Run05/U3.png) · [券资格和手焊复核](evaluation/AgenticPCBDesignBenchmark/Results/L3-STM32F411-Run05/Assembly.md)

[L2 Run04 紧凑布局](evaluation/AgenticPCBDesignBenchmark/Results/L2-Run04.md) · [焊盘与回流复查](.agents/skills/pcb-routing-style/references/pin-paths.md) · [绕行与过孔复核](docs/Agent_Handoff_2026-12-19.md) · [邻线重排对照](docs/evidence/route-audit/L2A-options.md) · [历史实机证据](docs/Agent_Handoff_2026-12-11.md)

ChatElectra 是供 **Codex、Claude Code 等外部 AI Harness** 操作嘉立创 EDA 专业版的工程桥接插件。在 Harness 里提出任务，在 EDA 里查看板和检查结果。插件本地读取工程、执行板级操作并返回 JSON。模型选择、对话上下文与工具调度由 Harness 负责。

已安装插件并打开 PCB 时，先选定对应的编辑器 session，在 Harness 中说「只读当前板，告诉我板名、PCB UUID、铜层和器件数」。有多块板时，用返回的 UUID 指定后续预览的目标。[首次读板](#从安装到第一次调用) · [接入自己的工程](companion/README.md#在自己的-pcb-工程使用-codex-或-claude-code) · [按任务选择 Skill](#从一个具体任务开始)

**希望看着插件改板时**，可以对 Codex 或 Claude Code 说「列出我的可见 EDA 窗口，在 TinyFPGA-BX 工程的配对副本上补回 LED 断线，完成后把画布留在新线上」。工作台通过官方 MCP 找窗口，已安装的插件在该窗口创建副本、落铜、保存。一次可见实测把 LED 飞线从 1 降至 0，全板 DRC 从 21 降至 19，板上只新增一段顶层铜。0.7.0 公开预览版支持从工程首页发现 Board、打开指定 PCB 和定点缩放。[0.7.0 预览安装包](https://github.com/MRNOBODY-ZST/ChatElectra/releases/tag/v0.7.0) · [前后画面与工程回读](docs/evidence/visible-led/README.md) · [可见会话发现](companion/README.md)

**从空白工程开始**，在已装 0.8.0 的客户端对 Harness 说「在 D 盘 Projects 目录新建一个工程，增加第二块 Board，并打开它的 PCB」。插件通过专业版 SDK 创建本地 EPRJ3、原理图与 PCB。工作台 1.10.0 负责找到目标窗口、传回图像。实机在可见窗口创建两块 Board 后冷重开，四份设计文档和两页原理图的 UUID 配对一致。0.8.0 以预览版发布，完整 A/B/C 同包验收对应 0.6.1。[下载 0.8.0 EEXT](https://github.com/MRNOBODY-ZST/ChatElectra/releases/download/v0.8.0/chatelectra-bridge-0.8.0.eext) · [可见建板步骤](companion/README.md#在可见窗口建工程和-board) · [实机回执](docs/evidence/visible-project-creation-080.json)

**#嘉立创EDA AI生态热身赛**　[中文演示 · 4 分 42 秒](docs/demo/README.md) · [0.6.1 插件、校验和与工程回执](https://github.com/MRNOBODY-ZST/ChatElectra/releases/tag/v0.6.1) · [赛事立项与提交](docs/contest-entry.md)

| 在嘉立创专业版重开的工程 | 实际结果 |
|---|---|
| [A · 两层 MCU 采集板](tests/cases/mcu-2l/README.md) | 25 个器件。Codex 根据第一轮真实间距错误调整八只串阻，16 个目标网全部连通。全板 DRC 33 → 0，导出双面 Gerber、钻孔、BOM 和贴片表。 |
| [B · 四层接口板增量改版](tests/cases/eco-4l/bank/README.md) | 44 个器件、88 个引脚，两次从同一源板移动 J2、R1、R2，替换四条 UART 支线。两个最终副本各有 43 网零飞线、全板 DRC 零项，锁定参考线及地铜保持一致。视频采用同一机制的四器件夹具。 |
| [C · 封闭通道与恢复](tests/cases/blocked-channel/README.md) | 两个可走层各有四段锁铜。模型依据对象和层选择停止，恢复后逐项核对设计、飞线及 DRC，新增目标铜为零。 |
| [赛事 CLI 练习 · Type-C 充电 555 呼吸灯](tests/cases/555-breather/README.md) | 保存并重新打开 23 器件的原理图和 PCB。17 个网络、64 个引脚一致，ERC、DRC、飞线均为零。呼吸周期有 SPICE 仿真记录，充电和温升待实物测量。 |

0.6.1 安装包从宿主测试修订 `08f1ed2` 构建。三个 Codex 案例首次均通过，包含建板、模型决策和复验的耗时分别为 **128.915、304.696、46.588 秒**。A 板的独立制造图复算覆盖全部 84 个器件引脚、23 个设计网络和 13 个独立未用脚。[0.6.1 实机清单与复算](docs/evidence/qualification-v061.md) · [制造图逐网核查](tests/cases/mcu-2l/README.md#从终板制造图复算全部网络)

0.6.0 从冻结提交 `300d016` 构建。Codex 参与了 A、B、C 的工程决策，含建板、模型、保存和重开的墙钟时间分别为 127.175、296.492、60.635 秒。五次宿主加载均记录同一安装包 SHA-256。A 的源板含一项网表导入提示，最终副本为单独复制的 PCB；可归因于布线的是 16 个目标网恢复连通。[0.6.0 复验清单](docs/evidence/qualification-v060.json) · [0.5.0 历史回执](docs/evidence/qualification-v050.json)

Claude Code 也在开发修订 `540eb29` 和同一款 0.6.0 安装包上完成了三个案例。A 依据两次真实冲突选择第三个串阻位置；B 查询四个位号，分别给出东北、东南两种改位；C 读取两层锁铜后停止。A、C 来自干净检出，B 在主工作树执行，运行时有并行的文档编辑。案例目录保留模型决策、宿主回执、B 的早期失败和离线重放命令。[Claude A 的布局与制造回执](evaluation/claude-mcu/540eb29-1e8057ab/README.md) · [Claude B 的改位与换线](tests/cases/eco-4l/bank/claude/README.md) · [Claude C 的工具观测与恢复](evaluation/claude-enclosure-v060/README.md)

六个公开板族另做了既有铜段修复。首次留出评测为 **0/54** 完整通过。看过失败后修正板框解析、线宽和孔径导入，第二轮同板工程回归仍为 **0/54**。第二轮有 26 项输入不支持、24 项超时和 4 项其他失败。冻结运行器把尚缺完整源板对照的 `nativeFidelity` 固定为 false；这个总分无法单独衡量能否补铜，需结合每板的连接、DRC、保护对象和恢复几何审阅。Qwiic 有两次把目标飞线从 1 降至 0。每次另报 84 项 LINE 差异，归档把原有记录变化和非目标 LINE 新增合并计数。单独提取的目标线宽 5.98 mil，也超出 6 mil 参考线的冻结容差。另一份 0.6.1 开发回执实际定位到 84 段额外新增的顶层 GND，修改和删除原记录均为 0，且一处新增断连位于其中一段铜。[历史差异复算](evaluation/holdout-v2/qwiic-twist-r0/protection.md) · [有逐项图元身份的新试次](evaluation/rule-regression/qwiic-native-scope/README.md)。BMP280 的独立复验已修复底层线宽缺行，随后停在未建模区域。[底层规则实测](evaluation/rule-regression/README.md) · [首次评测](evaluation/README.md) · [第二轮逐槽记录](evaluation/holdout-v2/README.md) · [导入保真的判据和局限](evaluation/FIDELITY.md)

ChatElectra 0.6.0 还记录了两次 A 板路由中的 MCP 客户端接管。运行中的官方 stdio 进程退出后，第二个进程用相同请求标识继续同一原生作业，保存重开后 16 条目标网全通、全板 DRC 为零，编辑器与扩展实例没有重启。该证据不涵盖编辑器或插件重载恢复。详见[断线接管](docs/evidence/native-route-reconnect.md)。

在开源四层键盘 Key-Gle 上，0.6.1 工作台从 KEY1 飞线预览一段 **5 mil 宽、73.9815 mil 长**的底层铜，用时 4.263 秒。写前复查、复制带原理图的 Board 并保存用时 7.345 秒。副本检查了 3 个底层母区，重铺并保存用时 1.956 秒。独立重开后副本零飞线，DRC 14 → 12 → 11，最终与同样重铺的完整原板逐项一致。制造图上 KEY1 到 GND/VUSB 铺铜并集的净距为 **202519–202539 nm**，本板标称门限约 **199999.6 nm**。冻结的首次留出试次仍为 0/1。[0.6.1 工作台实测、20 项核验和复算命令](evaluation/native-holdout/paired-workbench-refill-061/README.md) · [0.6.0 开发对照](evaluation/native-holdout/paired-workbench-refill-3/README.md) · [首次留出试次](evaluation/native-holdout/masked-r1.md)

在此前的 0.6.0 实验中，TinyFPGA-BX 在读取 70 个网的规则后，已在 28.786 秒内保存一条顶层 LED 补线。重开后 LED 飞线 1 → 0，原有记录保留，新增 DRC 为零。另用带模板原理图的 Board 副本，通过标准工作台补回同一段铜。全板 3 → 2 条飞线，21 → 19 项 DRC，与未遮盖对照逐项一致。KiCad 导入仍有网名大小写差异，严格保真验收仍未通过。Key-Gle 新增写入前的只读检查，可从尚有飞线的源板测出 KEY1 候选到 GND/VUSB 现状铺铜的保守间距 202,518–202,540 nm，并用同一工程的六组标称规则复核。[TinyFPGA 现场回放](evaluation/rule-regression/tinyfpga-net-rule-scan.md) · [配对副本](evaluation/rule-regression/tinyfpga-paired-workbench/README.md) · [Key-Gle 现场及离线证据](evaluation/native-holdout/gap-pour-2/README.md)

工作台在 1.7.0 版已支持保存前审查原生路由副本的改动。下面是当时的实测记录。Qwiic 的一次实测只授权 ENCODER_A，求解器多写了 96 段异网铜。工具按图元 ID 提取目标线，与两端现状锚线比较后拒绝保存，宿主确认 `saved:false`。另一次定向补线采用顶层专用网对规则，实际整段铜到 GND 的净距达到 10.099213–10.100000 mil，全板 DRC 30 → 28，另有 7 根 GND 飞线。[保存前审阅与目标线核对](evaluation/rule-regression/native-workbench-scope/README.md) · [源间距与独立光绘复算](evaluation/rule-regression/qwiic-top-pair-rule/README.md)

可下载带真实原理图和 PCB 的 TinyFPGA-BX 工程，在 EDA 打开 `TinyFPGA-BX/TinyFPGA-BX.eprj3`。44 个共同器件的 Unique ID、224 个逻辑端点和 231 个物理焊盘已在新路径冷重开核对。原理图的封装字段缺失、7 组自动网名差异、10 个未标记孤脚和板上原有 DRC 均可在该工程复查。[可编辑工程 ZIP](evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/TinyFPGA-BX-LCEDA.zip) · [逐脚和 DRC 实测](evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/README.md)

## 从一个具体任务开始

维护 Agent 时可查[指令审计](docs/agent/PROMPT_AUDIT.md)、[加载路径与 Skill 分工](docs/agent/AGENT_ARCHITECTURE.md)、[变更和依据](docs/agent/OPTIMIZATION_CHANGELOG.md)、[评测结果](docs/agent/EVAL_REPORT.md)和[复现步骤](docs/agent/BENCHMARK.md)。日常画板按任务查下表。

| 工程师要做什么 | 入口 |
|---|---|
| 开工前确认免费打样、盘中孔及特殊工艺，确定 DRC 下限 | [制造确认流程](.agents/skills/plan-pcb-fabrication/SKILL.md) · [嘉立创中国站参数与公告](.agents/skills/plan-pcb-fabrication/references/jlc-cn.md) · [双层板孔位预检](.agents/skills/plan-pcb-fabrication/scripts/screen.py) |
| 整板布线或改线前选择走线方向，交付时检查横平竖直、长斜线和非标准角度 | [通用布线风格与几何复核](.agents/skills/pcb-routing-style/SKILL.md) · [离线统计脚本](.agents/skills/pcb-routing-style/scripts/trace_style.py) |
| 找出绕远的支路，检查哪些过孔有同层替代，比较重排邻线和器件改位的代价 | [绕行检测与过孔必要性分析](.agents/skills/pcb-routing-style/references/route-audit.md) · [只读脚本](.agents/skills/pcb-routing-style/scripts/route_audit.py) |
| 复核 USB-C 正反插、保护链、后焊间隙和差分回流 | [Type-C 接口检查表](.agents/skills/review-highspeed-layout/references/usb-type-c.md) |
| 查一个规则的出处、适用型号或工具行为 | [查阅 PCB 知识](.agents/skills/lookup-pcb-knowledge/SKILL.md) · [离线知识库及检索示例](knowledge/README.md) |
| 看飞线被哪个对象挡住，或查验全部可走层是否形成闭合锁铜环 | [诊断飞线](.agents/skills/diagnose-ratline/SKILL.md) |
| 为 1–3 条普通双焊盘信号规划候选，并在一个副本中应用 | [布线 Skill](.agents/skills/route-selected-nets/SKILL.md) · [多网共享通道实测](tests/cases/shared-corridor/README.md) |
| 按原厂示例选件和布局，试排调试口、晶体、双面去耦和串阻 | [元器件布局](.agents/skills/place-interface-group/SKILL.md) · [两段布局课的实操检查表](.agents/skills/place-interface-group/references/placement-workflow.md) |
| 量引脚到电容或上拉的走线，核对两层板的回流铜面 | [焊盘与回流复查](.agents/skills/pcb-routing-style/references/pin-paths.md) |
| 改位后替换指定旧线，核对新增铜与受保护对象 | [ECO 支线替换](.agents/skills/replace-eco-traces/SKILL.md) |
| 在保存前审查原生求解器的全部改动，保存后比较铜与完整 DRC | [复核布线副本](.agents/skills/review-route-copy/SKILL.md) |
| 落铜前检查底层直线断口到异网铺铜的净距，或复核已保存直线的制造图间距 | [复核铺铜间距](.agents/skills/review-pour-clearance/SKILL.md) · [源板候选实测](evaluation/native-holdout/gap-pour-2/README.md) |
| 核查导入原理图后的实际电气网表，定位缺脚、网名变化、拆网或空模板 | [逐脚比较导入前后网表](.agents/skills/review-imported-netlist/SKILL.md) |
| 拿到 BOM、贴片表和钻孔文件后，核对实板位号、装配面、旋转与孔位 | [制造输出核查](.agents/skills/review-manufacturing-outputs/SKILL.md) |
| 按乐鑫指南逐条审查 ESP32-S3 的叠层、电源、晶振、射频、Flash、UART、USB、SDIO、触摸和模组摆放 | [ESP32-S3 布局审查](.agents/skills/review-esp32s3-layout/SKILL.md) · [逐条检查表](.agents/skills/review-esp32s3-layout/references/esp32s3-pcb-layout.md) |
| 按 TI SPRACU1A 逐条审查 AM64x、AM243x 的 DDR4 或 LPDDR4 板级设计 | [AM64x DDR 布局审查](.agents/skills/review-am64x-ddr-layout/SKILL.md) · [逐条检查表](.agents/skills/review-am64x-ddr-layout/references/spracu1a.md) |
| 按 Microchip AN2519 审查 AVR 的电源、RESET、编程接口和晶体 | [AVR 硬件审查](.agents/skills/review-avr-hardware/SKILL.md) · [逐条检查表](.agents/skills/review-avr-hardware/references/an2519.md) |
| 没有器件专用指南时，按 TI SCAA082A 和 ADI MT-094 审查高速布局并估算微带线、带状线阻抗 | [通用高速布局审查](.agents/skills/review-highspeed-layout/SKILL.md) · [SCAA082A](.agents/skills/review-highspeed-layout/references/scaa082a.md) · [MT-094](.agents/skills/review-highspeed-layout/references/mt-094.md) |
| 按 ADI MT-031、MT-101 审查混合信号板的 AGND/DGND 接法、地平面和去耦 | [混合信号接地与去耦审查](.agents/skills/review-mixed-signal-grounding/SKILL.md) · [MT-031](.agents/skills/review-mixed-signal-grounding/references/mt-031.md) · [MT-101](.agents/skills/review-mixed-signal-grounding/references/mt-101.md) |
| 选择或缩小电源和保护器件，核对输入合同与输出预算 | [TI WEBENCH 与原厂资料选型](.agents/skills/design-power-supply/SKILL.md) · [双面布局与实填铜复核](.agents/skills/pcb-routing-style/references/layout-decisions.md) |
| 集成受电、输入保护、PD 失配或多路切换 | [通用受电与输入通路](.agents/skills/design-integrated-sink/SKILL.md) |
| 按 TI SNVA021C 和两份 Infineon 笔记审查开关电源功率级、栅极驱动和 XDPS2201E 的布局 | [开关电源布局审查](.agents/skills/review-switching-power-layout/SKILL.md) · [SNVA021C](.agents/skills/review-switching-power-layout/references/snva021c.md) · [栅极驱动](.agents/skills/review-switching-power-layout/references/infineon-gate-driver.md) · [XDPS2201E](.agents/skills/review-switching-power-layout/references/xdps2201e.md) |
| 按 TI SNLA387 或 Microchip LAN969x 检查表审查以太网 PHY、变压器区域和交换芯片硬件 | [以太网硬件审查](.agents/skills/review-ethernet-layout/SKILL.md) · [SNLA387](.agents/skills/review-ethernet-layout/references/snla387.md) · [LAN969x](.agents/skills/review-ethernet-layout/references/lan969x.md) |
| 按 TI SWRA640H 审查 CC13xx、CC26xx 的射频前端、巴伦、滤波器、晶体和天线匹配 | [CC13xx/CC26xx 射频审查](.agents/skills/review-cc13xx-cc26xx-rf/SKILL.md) · [SWRA640H](.agents/skills/review-cc13xx-cc26xx-rf/references/swra640h.md) |
| 按 ST AN5373、AN2867、AN1709 审查 STM32 的供电、复位、启动、调试口、晶振和 EMC 做法 | [STM32 硬件审查](.agents/skills/review-stm32-hardware/SKILL.md) · [AN5373](.agents/skills/review-stm32-hardware/references/an5373.md) · [AN2867](.agents/skills/review-stm32-hardware/references/an2867.md) · [AN1709](.agents/skills/review-stm32-hardware/references/an1709.md) |
| 按 ST AN4879 审查 STM32 的 USB 外设、VBUS 检测、上拉、供电、时钟和 ESD（原文不含差分走线数值） | [STM32 USB 硬件审查](.agents/skills/review-stm32-usb-layout/SKILL.md) · [AN4879](.agents/skills/review-stm32-usb-layout/references/an4879.md) |
| 按 AMD UG1099 审查 BGA 出线的层数估算、焊盘、过孔、线宽线距和载流 | [BGA 出线审查](.agents/skills/review-bga-fanout/SKILL.md) · [UG1099](.agents/skills/review-bga-fanout/references/ug1099.md) |
| 按 AMD UG583 v1.19 审查 UltraScale 系列的去耦、RFSoC、PS 接口、移植和 SelectIO | [UltraScale PCB 审查](.agents/skills/review-ultrascale-pcb/SKILL.md) · [配电](.agents/skills/review-ultrascale-pcb/references/ug583-pds.md) · [RFSoC](.agents/skills/review-ultrascale-pcb/references/ug583-rfsoc.md) · [PS 接口](.agents/skills/review-ultrascale-pcb/references/ug583-ps-interfaces.md) · [其余章节](.agents/skills/review-ultrascale-pcb/references/ug583-other.md) |
| 按 AMD UG583 v1.19 审查 UltraScale 系列的 DDR4、DDR3、DIMM、LPDDR、RLDRAM 3、QDR 接口 | [UltraScale 存储器接口审查](.agents/skills/review-ultrascale-memory/SKILL.md) · [通用准则](.agents/skills/review-ultrascale-memory/references/ug583-memory-general.md) · [DDR4](.agents/skills/review-ultrascale-memory/references/ug583-ddr4.md) · [DDR3](.agents/skills/review-ultrascale-memory/references/ug583-ddr3.md) · [DIMM](.agents/skills/review-ultrascale-memory/references/ug583-dimm.md) · [LPDDR](.agents/skills/review-ultrascale-memory/references/ug583-lpddr.md) · [其他](.agents/skills/review-ultrascale-memory/references/ug583-other-memory.md) |
| 按 AMD UG863 v1.12 审查 Versal 的配电、DDR4/DDR5/LPDDR4/LPDDR5 等存储器接口、PMC 与 MIO 接口和移植 | [Versal PCB 审查](.agents/skills/review-versal-pcb/SKILL.md) · [配电](.agents/skills/review-versal-pcb/references/ug863-pds.md) · [存储器](.agents/skills/review-versal-pcb/references/ug863-memory.md) · [DDR5/LPDDR5](.agents/skills/review-versal-pcb/references/ug863-ddr5.md) · [接口](.agents/skills/review-versal-pcb/references/ug863-interfaces.md) · [移植与材料](.agents/skills/review-versal-pcb/references/ug863-migration-materials.md) |
| 直接使用嘉立创官方 CLI、MCP 和扩展 API，或给插件注册新接口 | [官方 CLI 使用](.agents/skills/drive-lceda-cli/SKILL.md) · [命令与 API 要点](.agents/skills/drive-lceda-cli/references/lceda-cli.md) |
| 沿实际铜段查 AVR 去耦电容到供电引脚及地返回引脚的路径 | [AVR 去耦支路](.agents/skills/review-avr-decoupling/SKILL.md) · [案例 A 实测](tests/cases/mcu-2l/decoupling/README.md) |
| 核对 TI 指定处理器 DDR4 同一 byte 的 DQS–DQ 归一化 PCB 偏斜 | [按原厂 DRS37 审读时延报告](.agents/skills/review-ddr4-byte-skew/SKILL.md) |
| 在本机重放成功与失败工程，查询历次运行 | [工程验收辅助程序](companion/README.md) |

在 ChatElectra 仓库中可直接启动 Codex 或 Claude Code。在已有的独立 PCB 工程使用时，先从 ChatElectra 根目录运行 `python companion/project.py plan "D:/Projects/MyBoard"`，核对将加入的配置与 Skill，再将 `plan` 换成 `install`。从目标工程启动 Harness 即可使用同一套本机程序，板文件保存在原目录。撤销使用 `remove`。[跨工程接入与卸载](companion/README.md)

开发主线提供 30 个任务 Skill。知识库含 297 张卡、85 份有版本的来源，卡片共引用 687 次，涉及 671 个不同片段。0.6.1 标签保留发布时的 11 个 Skill、64 张卡、51 份来源和 152 处引文。BM25 与稀疏向量融合检索在 333 道有证据开发题中首位命中 297 道、前五命中 333 道，另有 33 道无证据题全部返回空。可以直接问「TinyFPGA 的两种副本分别消除了哪些 DRC，请给我原始证据」，也可以用自有文档的标题或 ID 查到工程范围，回读 Markdown 原文或 PDF 物理页。[知识库命令与索引](knowledge/README.md) · [两种 Harness 的自然语言实测](evaluation/skill-discovery/README.md)

仓库配置声明四个 MCP 服务。用 `companion/project.py` 安装到外部工程时配置其中三个，省去在线服务。工作台版本为 1.13.0，普通扩展为 0.10.1，私有扩展为 0.16.2，共享 MCP 服务为 0.16.0。操作前以实际会话的版本和方法为准。

| 服务 | 作用 |
|---|---|
| 官方 LCEDA stdio MCP | 绑定目标会话，调用插件公开的板级接口。用 `external.chatElectra.bridgeInfo()` 查看已安装扩展的版本和方法。 |
| `chatelectra_online` | [本机 MCP](.agents/skills/chatelectra-agent/SKILL.md) 通过认证的回环 WebSocket 访问工程、画布和原生 API。默认只读，工程操作需在目标窗口开启。 |
| `chatelectra_workbench` | 可预览布线、应用副本、预览并保存配对副本的底层重铺、检查网络与器件组、查询写入回执、核验跨层锁铜闭环，以及测量指定底层走线到异网铺铜的制造图间距。板操作走官方 stdio。间距捕获可在关闭 EDA 后按 `captureId` 复算。[工作台与案例](companion/README.md) |
| `chatelectra_knowledge` | 离线检索厂商原文、工程案例、Markdown 笔记及带文本层的 PDF。按文档 ID 与哈希可回读原始行或 PDF 物理页。在 EDA 关闭时也可查询。需要 Python 3.11+ 和 SQLite FTS5。[范围、导入与查询示例](knowledge/README.md) |

用 `claude mcp get chatelectra_knowledge` 或 `codex mcp get chatelectra_knowledge --json` 核对知识服务。需要单次显式加载时，可在仓库根目录运行 `codex -c 'mcp_servers.chatelectra_knowledge.command="python"' -c 'mcp_servers.chatelectra_knowledge.args=["knowledge/mcp_server.py"]'`。

开发主线的辅助程序也能核对指定窗口。用 `lceda-pro session list` 取得自己的会话，再运行 `python companion/chatelectra.py doctor --session <sessionId>`。输出分别列出官方传输、已启用插件版本、源码期望版本和当前 PCB 状态。[会话诊断](companion/README.md)

## 从安装到第一次调用

下列安装步骤使用 **0.6.1**，在 LCEDA Pro 4.1.128 验证。需保留原理图关联时，在单网预览和写入都传 `copyScope: "board-with-schematic"`。这会在当前工程新增一个 Board，包含独立的 PCB、原理图和图页。普通多网与省略该参数的单网写入使用单独的 PCB 副本。升级扩展后同步更新仓库源码，按发布页的 `SHA256SUMS.txt` 核对文件。[下载 0.6.1 安装压缩包（含 EEXT 与第三方许可）](https://github.com/MRNOBODY-ZST/ChatElectra/releases/download/v0.6.1/ChatElectra-0.6.1-install.zip) · [单独的 EEXT、校验和与实机证据](https://github.com/MRNOBODY-ZST/ChatElectra/releases/tag/v0.6.1) · [配对工作台实测](tests/cases/locked-guard/README.md)

1. 在 Windows 安装并打开嘉立创 EDA 专业版。本版本针对 **4.1.128** 开发，终端应能找到 `lceda-pro`。用 `lceda-pro doctor | Out-String` 检查客户端连接。
2. 用 Node.js 22 或更新版本构建插件。在仓库根目录运行以下命令。

   ```powershell
   npm --prefix extension ci
   npm --prefix extension run build
   ```

3. 在桌面客户端的**扩展管理器**里选择**导入**，打开下载的 `.eext` 或上一步构建命令最后打印的同版本文件，并启用。官方指南列出了“高级”菜单和旧版本“设置 → 扩展”两条路径。导入后用 **ChatElectra → 桥接状态** 核对实际加载的版本。[嘉立创官方扩展指南](https://prodocs.lceda.cn/cn/api/guide/how-to-start.html) · [完整 Windows 安装与三例重放](docs/windows-reproduction.md)
4. 在本仓库启动 Harness。**Codex** 对可信项目加载 `.codex/config.toml`，可用 `codex mcp get lceda --json` 核对。**Claude Code** 加载 `.mcp.json`，按客户端提示允许项目 MCP 后，用 `claude mcp get lceda` 核对连接。两个配置都启动 `lceda-pro --mcp stdio`。在已有会话里新增配置时，重新打开项目会话以加载。[Codex MCP](https://developers.openai.com/codex/mcp) · [Claude Code MCP](https://code.claude.com/docs/en/mcp)
5. 在 EDA 打开要操作的 PCB 标签页。用 `lceda-pro session list | Out-String` 找到**与该工程匹配**的 session。多个编辑器间的 session 和 PCB UUID 各自独立。

使用当前主线工作台时，可以直接对 Harness 说「用我指定的 session 读一次当前板，告诉我板名、PCB UUID、铜层和器件数」。工具 `inspect_active_board` 在该会话内调用插件的 `bridgeInfo` 和 `inspectBoard`。后续预览与写入传回实读 PCB UUID。[工作台调用参数](companion/README.md)

在项目根目录，下面的 PowerShell 命令先检查官方 MCP 握手及工具发现，再读取桥接版本和当前 PCB。把上一阶段查到的正确 session 输入提示框。

```powershell
node extension/scripts/smoke-mcp.mjs
$edaSession = Read-Host '目标编辑器 session'
node extension/scripts/smoke-mcp.mjs --session $edaSession --info-only
$firstRead = node extension/scripts/smoke-mcp.mjs --session $edaSession | ConvertFrom-Json
$firstRead.board
node extension/scripts/smoke-mcp.mjs --session $edaSession --board $firstRead.board.boardId
```

只需检查尚未打开 PCB 的会话时，可运行到 `--info-only`。PCB 打开后，smoke 脚本在 `board.boardId` 返回第一次读到的板号，工作台工具在顶层 `boardId` 返回板号。

若当前 Codex CLI 报 `No MCP server named 'lceda' found`，可从仓库根目录用下面的 PowerShell 命令为本次会话显式加载同一配置。本机 Codex CLI 0.175.0 已用相同参数加 `mcp get lceda --json` 核对到启用的 stdio 配置；Claude Code 的项目配置已返回 `Connected`。[Codex 项目配置与信任](https://developers.openai.com/codex/config-basic/)

```powershell
codex -c 'mcp_servers.lceda.command="lceda-pro"' -c 'mcp_servers.lceda.args=["--mcp","stdio"]' -c 'mcp_servers.lceda.tool_timeout_sec=120'
```

## 在 Harness 里操作

可以直接给 Codex 或 Claude Code 一条这样的指令：

> 通过 lceda MCP 连接我指定的工程会话，先检查 ChatElectra 版本，读取当前 PCB。列出层数、网络数和我选中的图元，再运行 DRC。如果有违规，显示涉及对象和位置。这次只做检查。

官方服务器在 MCP 层提供 `lceda-pro.help`、`lceda-pro.discover` 和 `lceda-pro.call`。插件用 `eda.sys_ExternalApi.register` 在编辑器中注册 **`external.chatElectra`**。每个板级操作通过一次官方 `invoke` 调用。下面是供 Harness 发送给 `lceda-pro.call` 的实际参数形状。

```json
{
  "path": "invoke",
  "input": {
    "session": "<session-id>",
    "code": "return await external.chatElectra.inspectBoard(__CLI__.args);",
    "args": { "limit": 20 },
    "timeout": 30000
  }
}
```

先解析工具返回文本中的 JSON，检查 `ok` 并读取 `data`。CLI 的相应字段是 `value`。查询注册方法可用 `lceda-pro doc external --session <session-id> --class-name chatElectra`。若裸编辑器报告 `COMMAND_SPACE_NOT_READY`，可通过 `invoke` 调用 `eda.sys_Help.help('external','chatElectra','inspectBoard')` 核对元数据，或直接调用 `external.chatElectra.bridgeInfo()`。[官方 CLI 与 MCP](https://prodocs.lceda.cn/cn/api/guide/cli.html) · [上层接口注册](https://prodocs.lceda.cn/cn/api/reference/pro-api.sys_externalapi.register.html)

| 方法 | 参数与效果 |
|---|---|
| `bridgeInfo` | 无需打开 PCB，返回宿主版本、协议版本、方法清单。 |
| `inspectBoard` | 首次请求可传 `{limit:20}`，返回 `boardId`、铜层、器件/网/线段/过孔统计和一页对象。续页带 `boardId, offset, limit`。坐标单位 mil。 |
| `inspectSelection` | `boardId, offset?, limit?`。批量读取工程师在目标 PCB 选中的对象，包括网络和锁定属性。 |
| `inspectNet` | `boardId, net, limit?, cursor?, ratlineCursor?`。返回指定网络的几何、锁定状态、直线/弧线/折线/过孔统计、飞线和计算状态。两个分页游标分别来自 geometry 和 ratlines。 |
| `inspectRegion` | `boardId, bbox, layers?, limit?, cursor?, includePourState?`。按区域分页，返回图元 ID、网络、层、锁定状态、包围盒和支持类型的原生几何。坐标均用 mil，`bbox` 格式为 `{left,bottom,right,top}`。`bridgeInfo.capabilities.regionPourState` 为 true 时可传 `includePourState:true`，查看每个覆铜边框的填充方式、优先级和关联填充状态。 |
| `inspectNetRules` | `boardId, net`。按命名或默认规则查询网络/网络类、各表项的线宽、过孔外径和孔径、Track 与铜线/焊盘/过孔/板框的标称间距、所属差分对。保留配置来源与原始单位，返回尺寸统一为 mil。规则缺失时查看 `state` 和 `reason`。 |
| `previewRouteCopyRefill`、`applyRouteCopyRefill` | 宿主接收活动副本 UUID 与本机已保存的配对布线回执。写入另需全部底层母区 ID、重铺基线和独立请求 ID。在外部 Harness 中调用对应的工作台工具即可自动查询前序回执。[两步使用示例](companion/README.md) |
| `diagnoseConnection` | `boardId, net, layer?, widthMil?, clearanceMil?, marginMil?, limit?, cursor?, ratlineCursor?`。每次分析一根飞线两端的单层直线候选，给出当前页的相交或间距不足对象、实际边间距和差额。结果附未建模对象、几何与飞线的独立游标。 |
| `captureBoard` | `boardId, region?`。抓取当前真实渲染视口，指定与 bbox 同格式的 region 会改变编辑器视口。返回 PNG/JPEG 的 MIME、字节数与 Base64。 |
| `previewPlacement` | `boardId, moves:[{id,x,y,rotation?}]`。按图元 ID 预览未锁定器件的新位姿。坐标为绝对 mil，角度为度，省略旋转则保留原角度。返回变化和本会话的 `previewId`。 |
| `applyPlacementCopy` | `boardId, previewId, requestId`。核验预览后在副本上移动/旋转，回读、保存并返回 `copyBoardId`、状态和已确认器件 ID。 |
| `previewEcoRoute` | `boardId, paths`。为 1–8 个普通双端网列出每条旧铜的 removeIds、目标宽度、层和新路径，返回绑定基线的 previewId。 |
| `applyEcoRouteCopy` | `boardId, previewId, requestId`。在副本替换该次预览中的旧铜，回读几何和保护记录并保存。 |
| `locateObject` | `boardId, id`。将目标标签页的视口缩放到图元，保留已有选区。 |
| `runDrc` | `boardId, limit?`。运行完整详细检查，返回 `state, failedItems, totalCount, checkedAt` 和明细。续页传 `boardId, expectedCheckedAt, offset, limit` 读取同一次报告。 |
| `routeCopy` | `boardId, nets, requestId`。会在当前工程树**新增独立 PCB 副本**，将其设为活动页，在副本上向常规原生路由器提交明确指定的网络。要求网络清单非空且无重复。可选 `layers` 限定未锁定的信号层，`cornerDegrees` 为 45 或 90，`priority` 为 `completion` 或 `speed`。 |
| `routePathCopy` | `boardId, requestId, net, layer, widthMil, points:[{x,y},…], copyScope?`。在副本对指定网写 1 至 128 段同层铜线，回读铜和保护对象后保存。`board-with-schematic` 要求 `bridgeInfo().capabilities.schematicBoardCopy`，回执包含源和副本各自的 `sourcePair, copyPair`。 |
| `routePathsCopy` | `boardId, requestId, paths`。2–3 个不同网各给出 `{net,layer,widthMil,points}`。在同一副本上写入全部路径、回读铜、核验保护对象、保存一次。中途失败的回执列出已确认线段及副本 ID。 |
| `routeStatus` | `jobId`。读取本会话创建的作业进度、错误与副本 ID。 |
| `saveRouteCopy` | `jobId`。在原生路由作业完成后，保存仍处于活动状态的该作业副本，核对 `saved:true`。 |
| `cancelRoute` | `jobId`。在目标副本上请求取消作业，返回宿主确认状态，保留副本供检查。 |

**一次原生副本布线。** 先保存源板需要保留的编辑。在源板活动时用工作台 `capture_native_route_baseline` 绑定会话、板 UUID、目标网、允许的铜层和本次路由请求 ID。随后在官方桥调用 `routeCopy`，用 `routeStatus` 轮询作业。若宿主调用超时，在同一会话和扩展实例中复用路由请求 ID；如果出现 `COPY_DIFFERS`，核对源板编辑和返回的副本。重启编辑器或重新加载扩展后，要按已知副本身份另行对账。

在结果副本仍为活动 PCB 时，调用 `review_native_route_copy` 核对写集。单网直线任务可加 `inspectTargetLine:true` 检查候选的端点与宽度。用户需要保留且写集通过时，用 `save_reviewed_native_route_copy` 重验并保存，再按返回的副本 UUID 冷重开，复核飞线、实际铜、规则和完整 DRC。扩展底层 `saveRouteCopy` 提供作业保存，工作台在此之前增加源板与副本的写集核验。[工作台参数与真实拒绝案例](evaluation/rule-regression/native-workbench-scope/README.md)

### 在 EDA 里对比原板和候选

0.5.0 增加了两个 PCB 菜单。打开原板，选择 **ChatElectra → 记录当前板为原图**。在同一工程切换到布线或改位副本，再选择 **与原图对比**。原生对话框显示新增、移除、修改的原生记录数，以及原本锁定的记录发生了几项变化。可以看变化列表、锁定列表、打开原板或候选，点选可定位的图元会缩放到相应画布。已移除的对象在原板定位。原图基线保留至本次扩展退出或另一次记录，画布在比较期间变化时需要刷新。

Harness 也可用 `pinReviewSource({boardId})`、`compareReviewBoard({boardId,sourceBoardId})` 读取同一统计。该对比覆盖已导出的 PCB 原生记录，整板连通、规则与 DRC 仍分别检查。用 `node extension/scripts/test-live-review.mjs` 可在隔离工程重放：源板 153 条记录，目标副本新增 3 段，锁定记录变化 0。[实机记录](docs/evidence/host-review.json)

### 从一根飞线到可检查的改动

1. 取得 `inspectBoard` 的板 ID 和信号层 ID，选定一个真实网名，用 `inspectNet` 读取焊盘、已有铜与飞线。对该网调用 `inspectNetRules`。例如测试板的配置以 mm 保存默认线宽 `0.254`，换算后是 `10 mil`；其他板取各自的配置值。规则表中的指定层、例外规则和实际对象对需要逐项核对。
2. 将选定的层、线宽和适用间距传给 `diagnoseConnection`，沿 `probe.nextCursor` 读取同一根飞线的剩余几何，沿 `nextRatlineCursor` 切换飞线时清空几何游标。当前计算覆盖异网直线、普通通孔过孔。焊盘边界、弧线、铺铜、板框及禁布区等未建模对象见 `probe.unmodeled`，可通过 `inspectRegion` 或截图继续检查。`no-conflict-in-checked-primitives` 仅描述本页已测对象。
3. 已选择具体路径时调用 `routePathCopy`，模型只传网、层、线宽和转折点。也可调用 `routeCopy` 让原生引擎求解。两种操作分别创建独立副本，适合比较两种方案。继续基于上一版工作时先保存该版，并将该副本的 UUID 作为新源板。
4. 在结果返回的副本上运行 `inspectNet` 和 `runDrc`，与源板的飞线、已有违规、非目标铜及锁定对象比较。`geometryVerified` 表示指定几何已在画布回读，`saved` 表示宿主确认保存。`partial` 会保留副本和已获得确认的写入；同一请求重试会返回已有结果。
5. 调布局时，先用 `inspectBoard` 获取器件 ID，将目标绝对位置交给 `previewPlacement`；核对预览的器件和绝对位姿后把返回的 `previewId` 传给 `applyPlacementCopy`。在 `copyBoardId` 上重新检查焊盘、飞线、DRC 和视图。各写操作共用一个会话锁，原生路由作业用 `routeStatus` 读到终态后释放。

**给 Harness 看图。** 官方 MCP 的 `invoke` 返回 JSON 文本。下面的脚本通过官方 MCP 将图像直接写成本地文件；终端只打印路径和元数据。让 Harness 打开输出文件即可。输出路径须为新文件，省略 `--region` 会抓取现有视口。

```powershell
node extension/scripts/capture-board.mjs --session <session-id> --board <pcb-uuid> --region "50,50,350,250" --out ./pcb-review.png
```

### 让 Codex 或 Claude Code 为普通信号规划走线

同层单网预览和落铜从 0.2.0 起可用，多网同副本写入从 0.3.0 起可用，指定旧铜的 ECO 替换从 0.4.0 起可用。将仓库更新到包含本 Skill 的版本，运行 `npm --prefix extension ci`，在仓库根目录打开 Harness。Codex 从 `.agents/skills` 发现 Skill，Claude Code 从 `.claude/skills` 加载同一份工作说明。[布线 Skill](.agents/skills/route-selected-nets/SKILL.md)

要试用自制样板，在仓库根目录运行以下命令。打开输出路径中的 `.eprj3`，双击工程树中的 PCB，再把该工程的 session 和输出的 pcbId 填入指令。目标目录须为新目录。

```powershell
node extension/scripts/routing-benchmark.mjs --export ./locked-guard-demo
```

> 在 LCEDA 会话 `<session>`、PCB `<pcbId>` 上，为普通信号 LED_SIG 的两个焊盘规划顶层走线。可用范围为左 100、下 300、右 900、上 700 mil，保留中间的锁线。先只给我候选，列出拐点、线宽、间距规则和长度。

预览时脚本从 EDA 读取两端焊盘、飞线、规则和区域障碍。八向 A* 在本机计算路径，返回带 `baselineId` 的 JSON。需要复现 Harness 的动作时可以直接在 PowerShell 中运行下面的命令。

```powershell
$routeArgs = @('--session','<session>', '--board','<pcbId>', '--net','LED_SIG', '--layer','1', '--bounds','100,300,900,700')
node extension/scripts/plan-selected-net.mjs @routeArgs
```

工程师提出“把刚才的候选应用到一个新副本，保存、重开并检查连通和 DRC”后，Harness 用相同参数运行以下写入。每次新的写入意图生成一个 requestId，重试沿用原值。规划器再次读取源板和规则并核对候选；过期预览会返回 `STALE_BASELINE`。写入回执包含副本 ID 和保存状态。按 Skill 在副本上重开检查，并与源板违规明细逐项对比。

```powershell
$requestId = [guid]::NewGuid().ToString()
node extension/scripts/plan-selected-net.mjs @routeArgs --apply --baseline '<预览的 baselineId>' --request-id $requestId
```

当前规划器处理指定层上的一根普通双焊盘信号飞线，可识别矩形、单一闭合直边轮廓（含凹口）和符合限制的 90° 圆角。圆角及斜边按保守包围盒避让。已有铜形成同层、同宽的明确断口时，可按实际线宽接续。网格、搜索窗口和预算均可调整。区域被隔断返回 `blocked` 并附原因，预算耗尽返回 `budget-exhausted`。多端网、已登记差分或等长约束、无法建模的覆铜或局部规则会使候选返回 `unsupported`。时钟及受控阻抗网的电气角色须由工程资料确认。[六种实板轮廓与断口回读](evaluation/outline-regression/README.md)

**实机复验。** 在 LCEDA Pro 4.1.128 的隔离工程中，宽窗口内生成了三段顶层铜，保存重开后飞线由 1 降至 0。收窄同一窗口后，锁线把两焊盘隔开，工程树新增 PCB 数为 0。要独立重跑，先构建插件，然后执行 `node extension/scripts/routing-benchmark.mjs`；可选 `--report ./run.json --images ./run-images` 保存该次运行。隐藏会话使用的插件来源记录在 `bridge.source`。[夹具与判据](tests/cases/locked-guard/README.md) · [实机报告](docs/evidence/route-selected-nets.json) · [源板画布](docs/evidence/locked-guard/before.png) · [保存后的副本](docs/evidence/locked-guard/after.png)

**模型实测。** 给 Codex CLI 0.175.0 提供中文任务、Skill 正文和绑定测试板的只读工具后，模型调用规划器并回报了与实板相符的四个坐标、线宽、线长和基线。该工具只在评测时使用。本机嵌套 Codex 进程尝试用普通只读 shell 启动规划命令时，Windows 沙箱运行服务不可用；从终端直接运行上述 Node 命令已通过实机验证。[模型实测与复现命令](docs/evidence/harness-routing-preview.md)

## 架构、性能与开发

```text
Codex / Claude Code
  -> 嘉立创官方 MCP（本地 stdio，常驻进程）
     -> lceda-pro.call / invoke（显式 editor session）
        -> external.chatElectra（参数、板身份、分页、作业管理）
           -> LCEDA 原生 PCB API（板数据、视口、DRC、路由器）
```

沿用原插件中按宿主图元查询 PCB、按任务配置原生路由、捕获渲染画布的做法，改成同一编辑器会话内的命名工程动作。ChatElectra 的调用全部经官方 `invoke`，端上负责过滤、分页和转换图像。旧版 Python MCP Server、WebSocket Broker 和 HTTP 图片中转均无需启动。实现对照以两个固定 Git 版本为准。[原插件 PCB 实现](https://github.com/jiangyiqi99/lceda_mcp_extension/blob/e64a247505f91fbb1a69a8ca0fdf5005110b787f/src/commands/pcb.ts) · [原插件截图实现](https://github.com/jiangyiqi99/lceda_mcp_extension/blob/e64a247505f91fbb1a69a8ca0fdf5005110b787f/src/commands/capture.ts) · [原 MCP Server](https://github.com/jiangyiqi99/lceda_mcp_server/tree/3564340aef414ae5b85fd7e3246b281b4fcd2dd6)

扩展本身无需 API Key、Python 后端、监听端口或模型依赖。按需获取的数据会经 MCP 进入 Harness 上下文；Harness 所选模型及其数据设置决定后续处理。stdio 把命令启动成本摊到会话内。读板聚合独立宿主查询，只向模型传摘要与限量明细。按网检查在编辑器内过滤，DRC 翻页复用宿主已计算结果。在真实板上，路由器和 DRC 的算法耗时与传输耗时应分别统计。

在本机 **JLCEDA Pro 4.1.128.eafc08c8** 的独立空编辑器中，读取同一轻量命名接口，预热后交替各测 12 次。每次新启 CLI 的中位数 **595.2 ms**，常驻官方 MCP 的中位数 **53.1 ms**。这个测试衡量调用开销。实际板规模、DRC 和布线质量需要板级测量。

**本机工程验收。** 在独立隐藏编辑器中，从最终格式的归档加载编译入口。公共工程动作走常驻官方 MCP，另用 CLI 直接读宿主对象作交叉核验。干净检验用的临时工程与板均有独立身份，布局用例额外访问宿主系统器件库。桌面扩展管理器导入及启动菜单留作安装时核对。

| 实机用例 | 观察到的结果 |
|---|---|
| 两层 PCB、两根刻意相交的异网铜线 | 区域查询分两页返回两个网；宿主 DRC 返回 3 项违规。读取标称线宽 10 mil、线对线间距 6 mil。区域截图经官方 MCP 写出 737 × 608 的 PNG。 |
| 两个同网焊盘相距 700 mil，中间有异网障碍 | 直连诊断定位到异网铜。原生路由限制在顶层运行，在新副本将目标飞线从 1 降到 0；回读保留两根非目标铜线及其中一根锁线。 |
| 向另一副本下发绕开障碍的有序路径 | `routePathCopy` 写入 3 段 10 mil 顶层铜线，逐段回读端点与线宽。保存并重新打开后目标飞线为 0，完整 DRC 从源板的 5 项降至副本的 3 项。4.1.128 的已打开标签页有时暂留旧飞线，核对铜与飞线出现差异时可在保存后重新打开副本再检查。 |
| 移动与旋转一个两脚 C1523 器件 | 从 `(650,700,0°)` 移至 `(670,750,90°)`，回读两个焊盘、锁定邻件和源板，重试没有额外副本。 |
| 源画布未保存、相同请求重试 | 源板未保存的同网几何变化触发 `COPY_DIFFERS`。重试返回已有的作业或副本收据。 |

| 源文件 | 开发职责 |
|---|---|
| `extension/src/index.ts` | 注册外部接口、声明帮助、输入校验和菜单状态。 |
| `board-context.ts`、`host.ts`、`net.ts` | 检查活动板身份，适配宿主读板、选区、视口、网络和 DRC。 |
| `region.ts`、`net-rules.ts`、`capture.ts` | 区域几何、飞线诊断、规则解析和真实画布。 |
| `board-copy.ts`、`placement.ts`、`route-path.ts` | 副本保真检查和写操作互斥、布局预览与应用、按明确路径写铜。 |
| `routing.ts` | 复制 PCB、核对源与副本、限定网络、管理作业和幂等请求。 |
| `extension/scripts/` | 从白名单文件打包、标准 MCP 握手测试、真实宿主集成验收。 |

```powershell
npm --prefix extension test
npm --prefix extension run build
npm --prefix extension run test:live
npm --prefix extension run test:live -- --routing --placement
```

开发新能力时，先冻结输入、目标板和成功断言，再实现一个可独立验证的工程动作，最后用自建板通过外部接口回读。产品范围、技术路线、赛程和逐项验收见[项目计划书](docs/ChatElectra_Project_Plan.md)。
