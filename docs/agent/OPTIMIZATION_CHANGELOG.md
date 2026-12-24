# Agent 指令与验证变更记录

本记录比较 `f8880be3c90112c1671d32fc0b0511eaf07677ae` 至 `91553ef10dcfc80a1bb822aa898740ab1b9b9489`，含同期合入的训练工作。各表给出可用 `git show` 查证的提交。软件对照点 `4356fe2` 早于末端的几何诊断、评测校验及说明修正。各轮实测范围见[评测报告](EVAL_REPORT.md)，复跑条件见[复现方法](BENCHMARK.md)。

## 决策依据与常驻指令

- 按 [GPT-6.3 Astra 迁移指南](https://developers.openai.com/api/docs/guides/latest-model)保留项目依赖的约束，比较同一任务下不同入口的效果。项目由宿主调度，未修改宿主系统提示、模型默认值、推理参数或账号权限。API 持续推理的开关与训练续批授权分别管理。
- 按 [Astra 的 Skill 建议](https://developers.openai.com/blog/rethinking-skills-and-prompts-for-gpt-6-astra)分离入口、操作和查证材料。[客户端文档](https://learn.chatgpt.com/docs/build-skills.md)说明 Codex CLI 0.175.0 默认列描述，0.176.0 起默认列名称和位置。因而关键前置保留在[根约定](../../AGENTS.md)，细节按任务加载。模型适用性与文档快照见[审计](PROMPT_AUDIT.md#官方依据及适用版本)。
- `11515e0` 将根约定改为目标、约束、分工与完成证据。删去重复的会话步骤、试排案例与局部布线细目，分别收进工作台参考、布局与布线 Skill。遇到冲突按适用资料和测量结果判断，方案比较固定条件与焊盘对。交接记录目标、约束、对象版本、证据、未决写入与下一步，恢复后先核现场。只有受托训练才执行训练入口。
- 保留新板或工艺变化时一次补问缺项、核制造与费用、DRC 基线及重开检查。保留原厂示例、配对原理图与 PCB、BOM 和接口逐脚核对，优先评估 TI 集成方案与 WEBENCH，无法求解时回查原厂。机构与插拔面先于试排，Type-C 等专项仍须单查。只读、预览、建副本、生成真实订单各有授权范围。
- 两次跟踪文件清单按 UTF-8、LF 统计，根约定由 5,357 降至 3,692 字节，30 份主入口合计由 86,043 增至 88,511，参考资料由 1,122,861 增至 1,128,102。40 题入口实验中，根约定加同一份名称路径清单由 11,508 降至 9,843 字节。入口精简与专业材料扩充同时发生，文件体积不能换算为实收 Token、调用准确率或布板质量。

## Skill 与随附材料

保留 30 个原名和独立入口。无新增、删除、改名或合并 Skill。12 份主文件有差异，其中 8 份改描述、10 份改正文，重叠 6 份。改描述的 8 份同步 [.claude/skills](../../.claude/skills) 转引，共用 [.agents/skills](../../.agents/skills) 的专业正文。以下按任务查阅。

| Skill | 改动位置与提交 | 行为变化及适用条件 |
|---|---|---|
| `design-integrated-sink` | 描述 · `11515e0` | 将保护、限流、防反灌和多源切换归入口受电。板上变换器选型转电源设计，复用工况预算。 |
| `drive-lceda-cli` | 描述、正文、参考 · `11515e0` `91553ef` | [会话与写入](../../.agents/skills/drive-lceda-cli/references/workbench.md)集中核窗口、工程、PCB UUID、可见操作和恢复。[官方 CLI 参考](../../.agents/skills/drive-lceda-cli/references/lceda-cli.md)将真实订单授权前移至调用 `get*OrderUrl` 前。重名导出先换路径，仅获删除该文件的明确授权并核对 URI 后才可删除。客户端超时先查原作业，`completed` 还需核 `partial` 与 `error`。 |
| `review-manufacturing-outputs` | 描述 · `11515e0` | 只读比对两层板交付和导入差异。对照 Gerber 或钻孔不授予下单权限。 |
| `place-interface-group` | 描述、正文 · `11515e0` | 按实际焊盘试排方向、双面、MCU 绕行、换脚及回流。绝对位姿用于预览。应用传 `boardId`、`previewId`、`requestId`，核 `confirmedIds`、`verified`、`copyBoardId`，接口无独立 `saved`。重开检查旧铜与飞线，改线另做 ECO。 |
| `pcb-routing-style` | 正文 · `11515e0` | 接收主功率先规划连续铜、同网直连与发散例外。保留局部修改边界及长斜段、非常规角、回流与飞线核验。 |
| `lookup-pcb-knowledge` | 描述、正文 · `fa7acff` | 区分卡号、适用范围、实际板几何和文件原文。已导入的 `project:` PDF 按文档 ID、SHA-256 和从 1 起的物理页取文字，单次上限 8,000 字符，续读至结束。 |
| `review-am64x-ddr-layout` | 正文 · `fa7acff` | SPRACU1A 图 2-3、3-2 的图示基准及尺寸回到同版原页，文字不足时列未证。 |
| `replace-eco-traces` | 正文 · `2005bd3` | 每条路径核 2–129 个绝对 mil 坐标点和 1–98 个旧直线 ID。旧线集合须完整、可替换且获授权。 |
| `review-avr-decoupling` | 正文 · `2005bd3` | 负坐标用单个 `--bounds=…` 参数，避免误解析为选项。 |
| `route-selected-nets` | 描述、正文、CLI 参考 · `2005bd3` | 限 1–3 个普通双焊盘网或单网等宽直线断口，排除时钟、差分和等长网。基线、层、窗口与参数须相符，多网逐项核 `paths`。负号网名用 `--net=-5V`。随附评测另见下表。 |
| `review-pour-clearance` | 描述、正文 · `2005bd3` | 重铺限获授权的同版配对副本。改动连接或其他设计记录后，禁止复用旧 `savedDesignSha256` 或删摘要绕过校验。 |
| `review-route-copy` | 描述、正文 · `2005bd3` `91553ef` | 原生作业完整且无错误才审查。`drc-snapshot.mjs` 仅比明细指纹及计数。分组须直接查 `runDrc`，明细与组分别续页，绑定同一 `boardId` 和首屏 `expectedCheckedAt`。缺页列未核。 |

`455bda0` 为 `drive-lceda-cli` 新增[标度核对说明](../../.agents/skills/drive-lceda-cli/references/drc-scale.md)、[计算脚本](../../.agents/skills/drive-lceda-cli/scripts/check_drc_scale.py)和[测试](../../tests/test_training_drc_scale.py)。对同一次回读的直线与圆形非镀孔正间隙，统一 mil 和 mm 后计算圆心到有限线段的距离，减去半线宽和孔半径，再与独立规则交叉核对。LCEDA Pro 4.1.128 样本只提示候选倍率 10。退出 0 表示数值吻合，违规仍在。退出 1 表示可疑或矛盾，2 表示不适用或资料不足。弧线、长槽、重叠和未知规则不能套用。

其余 18 份主文件保持原样。它们各有独立输入、器件边界或验收证据，保留理由见[逐项职责表](AGENT_ARCHITECTURE.md#技能职责与组合)。共用工具及评分改动仍会影响调用结果。

- 制造、选型与诊断保留 `plan-pcb-fabrication`、`design-power-supply`、`diagnose-ratline`、`review-imported-netlist`。
- 芯片、接口与电路审查保留 `review-highspeed-layout`、`review-stm32-hardware`、`review-stm32-usb-layout`、`review-esp32s3-layout`、`review-cc13xx-cc26xx-rf`、`review-ethernet-layout`、`review-mixed-signal-grounding`、`review-avr-hardware`、`review-switching-power-layout`。
- 存储与封装审查保留 `review-ddr4-byte-skew`、`review-bga-fanout`、`review-ultrascale-pcb`、`review-ultrascale-memory`、`review-versal-pcb`。

## 工具、回读与副作用

按[函数调用指南](https://developers.openai.com/api/docs/guides/function-calling.md)和项目接口，将参数、能力与错误写入工具描述，能用程序判断的条件由调用端或插件校验。未增加服务或默认写权限。各通路的发现与安装范围见[工具与证据流](AGENT_ARCHITECTURE.md#工具与证据流)。

| 提交 | 位置与变更 | 防止的误判及边界 |
|---|---|---|
| `6da371e` | `knowledge/` 补检索、引用、单位与工程比较说明，阻抗与 DDR4 共用有效值和版本检查。 | 占位输入和浮动版本不足以判定阻抗。仍须外部场求解证据。 |
| `715c7fb`、`167cec9` | 配对连接的 `bridgeInfo` 只报获准方法。`online_mcp.py` 清理断线会话，按操作核业务状态，保留失败证据。 | 握手限权原已存在。权限显示与回执处理的修正不改变授权。失联先核现场，避免重复创建。 |
| `4e529f5` | `extension/src/routing.ts` 拒绝保存部分完成的原生作业。`route-path.ts` 绑定画布，保存后复核设计记录。 | 失配须报告已保存事实和未通过的核验。检测不能撤销已经落盘的改动。 |
| `4b270b7` | 插件补副本参数与核验说明，分开 DRC 明细和分组分页，校验同一报告。 | 明细完整时组仍可能截断。旧插件缺可靠分页时不能推断剩余组。 |
| `4239703`、`91553ef` | `companion/workbench_mcp.py` 和 `write_receipts.py` 分操作核身份、网层、几何及保护证据，转交失败时避免重复副作用。随后收窄恢复说明。 | 本机 `route_copy_receipt` 仅用于 `apply_route_copy`、`apply_route_copy_refill`、`save_reviewed_native_route_copy`。无本机记录仍可能已写。其他方法核各自作业、工程目录和副本。 |
| `f9a2a93` | 工作台实机测试由固定工具数量改为核必需项和重名。 | 兼容新增工具，仍检查缺失与重复。工具列表可见不证明写入成功。 |
| `024bb50`、`f33b885` | 增加根目录 `.gitattributes`，让 CSV/JSON 证据在 Windows 检出时保持 LF，并把干净检出回归、清单结果和可选依赖跳过写入评测报告。 | 解决 `core.autocrlf=true` 导致的固定哈希误报。只稳定文本证据字节，不改变 PCB 工程数据或评分判据。 |

## 动态题面与评测

依据 [Skill 评测实践](https://developers.openai.com/blog/eval-skills.md)和[评测指南](https://developers.openai.com/api/docs/guides/evaluation-best-practices.md)，将入口、权限、读取、作答、回执、实物分开判定。以下交代改动及触发原因，按版本分列的结果由评测报告维护。

| 提交 | 变更与原因 |
|---|---|
| `73f7249`、`4d32126` | `instruction_inventory.py` 核受跟踪入口、转引、链接、配置和本地 MCP 目录。`agent_intents.py` 用 40 道公开开发题分别评估首个入口与允许动作，避免选对 Skill 掩盖越权。 |
| `ddd5e3d`、`86159cc`、`a56f04e`、`fcaadb9` | `skill_discovery.py` 区分尝试、正文证据和有效终答。固定输入提交，隔离运行材料与评分文件，识别多次分段成功读取，拒绝破损证据。DDR4 题核全 8 行。正文匹配不能证明理解。 |
| `e1036b9` | 两个布局夹具共用 `placement_decision.py`。MCU 两层板只选一个偏移，四层 ECO 读取布局后给绝对移动清单。去掉两题整份布局正文投递，保留主控对实际几何和 DRC 的检查。真实整板设计仍按任务查专业资料。 |
| `7f6696a`、`4cebeca`、`a214acc` | 指定网附带评测核回合、预览与可关闭会话归属。写入评测绑定原计划范围及实查副本。留出题须先成功预览，避免事后补做预览被计为合规。 |
| `b98f4ee`、`225dab5`、`8f06ec8` | 提取 `evaluation/model_process.py` 共用 Codex 回合验证，核工具事件、终态及最终回答，纳入控制器源码比较。入口、发现及指定网评测继续拒绝矛盾状态和歧义 JSON。 |
| `35c4e46`、`5eb2f2b`、`23f4b63`、`8cafa0d`、`62c35d7` | 知识问答隔离输出，Codex 与 Claude 核同回合成功调用、适用范围及实际投递引用。历史重建引用另列。拒绝矛盾的 Codex 状态和与末条回答不符的输出文件。 |
| `838cdd0`、`db6d93d`、`745744c` | 锁线题核成对的成功读取与完整决策，区分服务失败、超时和已交付证据。可见板读图在投递和评分时核板身份与公开 PNG 字节、摘要，避免错图得分。 |
| `6981db5`、`d922c80`、`a436f28`、`639d856` | `check_checkout.py` 分列实际执行和跳过，拒绝空跑与含糊结果。Windows 回归暴露模拟环境影响 Git 子进程，分别隔离锁线、写入与留出、铺铜重放的环境修改。 |
| `3df3077`、`3507d66` | 记录原有缺口、实际加载路径、比较版本和复现步骤，使历史结果与新运行能独立追查。 |

## 恢复、复核与回退

同期训练改动 `e66c532`、`bef0623`、`837d614`、`314c770` 处理连续批次预算、默认检查点、同批历史及未完成题续做。选题映射与交接包见 `04805f1`、`b0f679a`、`7499490`，训练进度及中间稿见 `c38a345`、`a6bf380`、`42f50e8`。合并点为 `a0d341d`、`4356fe2`、`db860d6`。续批取决于当次授权，历史覆盖和中间稿不计作独立盲测收益。测试点之后，README 补齐五份报告入口，并将旧版实测、仓库开发版本和外部工程安装范围分列。以当前注册与现场回读核能力。

1. 在独立干净检出用 `git diff f8880be 91553ef -- AGENTS.md .agents/skills .claude/skills` 查指令迁移，按上表运行 `git show <提交>` 查实现和负例。依[复现方法](BENCHMARK.md)生成清单，检查转引和接口，再按相同客户端、权限和预算复测。不要让候选版评分文件进入作答上下文。
2. 旧插件缺字段或 CLI 事件格式变化可能导致拒评。先对照同版真实回执和失败回放，区分协议变化与真实证据缺失。更新后须在新会话确认加载，外部工程先核安装差异。历史紧凑记录只按已有证据报告。
3. 若出现退化，在独立分支按依赖逆序回退受影响的最小改动。Skill 描述与转引同步，工具实现与描述、回执验证与调用方、共用解析器与对应评测配套检查。保留授权与工程硬约束，复跑同题及异常样本。不要整体回退同期合并或重置用户工作区。代码回退不恢复已经保存的工程。
