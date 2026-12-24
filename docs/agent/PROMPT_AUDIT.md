# ChatElectra Agent 指令审计

审计基线为 [f8880be](https://github.com/MRNOBODY-ZST/ChatElectra/tree/f8880be3c90112c1671d32fc0b0511eaf07677ae)。2026-12-23 取证。此后上游 [b0f679a](https://github.com/MRNOBODY-ZST/ChatElectra/commit/b0f679a) 已包含逐板选题表和交接包，按上游变动单列。本文记录修改前的问题及处理依据，现行行为见[指令架构](AGENT_ARCHITECTURE.md)。

**风险最高的是把有限证据误读成成功。** 预览、写入、持久化、冷重开和工程验收有各自的判据。同样，发现 Skill、读到正文、执行正确与模型回合成功需要分开计数。根指令已经允许自行判断和按需读取，值得保留。此次重点调整任务入口、工具实参、结果校验和异常恢复。

## 审计口径

以 Git 跟踪文件为界。递归枚举路径，筛选入口、配置、上下文相关文本和调用点，再沿执行器核对动态拼接、服务注册、工具回执、持久状态和评分分支。[清单脚本](../../evaluation/instruction_inventory.py)可对可信检出运行，`--catalogs` 还会真正启动本库三项 Python stdio 服务并请求工具目录。脚本读取检出树内容，复算旧版须使用该提交的干净检出。Git 忽略的私人记录、机器级指令、账户、外部插件、模型内部提示均不属于可分发清单。

| 基线证据 | 结果与解释 |
|---|---|
| 路径和入口 | 1,749 个跟踪路径。根 `AGENTS.md` 与 `CLAUDE.md` 各一份，未发现嵌套指令或覆盖文件。另有 `training/PROMPT.md` 和 A1 的 `Prompts.md`，由任务显式选择。 |
| Skill | 30 份主正文，30 个 Claude 转引，65 份参考，22 个脚本目录文件（含测试），3 个专项评测文件，2 份 UI 配置。正文间 61 条去重有向链接，其中 10 对互相引用。 |
| 上下文体积 | 统一 LF 的 UTF-8 字节数为根指令 5,357，Claude 转引 11，30 份主入口合计 86,043，参考合计 1,122,861，训练 Prompt 10,586。文件大小只衡量可供读取的材料。 |
| 服务与扩展 | 仓库两端均配置 4 个服务，3 个自有目录列出知识 6、在线 3、工作台 25 个工具。`registerBridge` 静态注册 28 种方法。各层有转发关系，不能相加为模型可用工具数。 |
| 知识 | [卡片](../../knowledge/cards.json) 297 张，[来源索引](../../knowledge/evidence.json) 85 项、671 个证据段，卡片合计引用 687 次。共享引文按引用次数和独立段数分别统计。 |
| 评测与训练 | 包含[知识开发题](../../knowledge/queries.json)、自然语言发现、锁线和改位夹具、六板留出评测及 [A1](../../evaluation/AgenticPCBDesignBenchmark/README.md) 的 9 级 36 板、360 个评分项。基线已发布 6 轮训练记录。 |

静态扫描用后缀和关键词寻找候选，Markdown 检查覆盖本库指定入口的行内链接、标题锚点和转引。动态生成的 JS、打包文件、PCB 二进制和厂商 PDF 不能仅凭文本命中断定加载。服务清单只证明发现和声明，实机支持的功能受实际扩展版本、工程权限、客户端与活动会话限制。未对所有器件规范作新版签核，未将脚本通过换算为模型正确率或制造通过率。

## 官方依据及适用版本

四个指定入口在审计日均返回 HTTP 200 并通读。表中列出当次原始响应 SHA-256 的前 16 个十六进制字符。后续动态页面和不同内容协商方式可能给出不同字节。

| 官方资料 | 响应摘要 | 用于判断 |
|---|---|---|
| [最新模型](https://developers.openai.com/api/docs/guides/latest-model) | `a48c75fc37493033` | 当日指向 GPT-6.3 Astra。沿用现有约束，逐项试删宽泛要求，用相同任务与推理设置比较。 |
| [提示工程](https://developers.openai.com/api/docs/guides/prompt-engineering) | `ed5808df1dc3e2fd` | 区分消息角色、稳定规则、当次输入与证据。版本化题面和判据。 |
| [GPT-6 Astra 的 Skill 与提示](https://developers.openai.com/blog/rethinking-skills-and-prompts-for-gpt-6-astra) | `a1deee4c0b3ca16a` | 该代通用建议支持轻量入口、按需资料、限定授权和完成条件。文中关于初始描述的说明需按客户端版本复核。 |
| [ChatGPT 中的 Agent 工具](https://help.openai.com/en/articles/20001275-agentic-tools-in-chatgpt) | `fbc0e907b9bc89fe` | 模型、推理选项、工具访问和额度由客户端及工作区决定。以 ChatGPT 登录 Codex CLI 使用 6.3 需 0.177.1 或更新版本。 |

进一步核对的官方资料如下，各项在审计日可访问。

- [6.3 迁移说明](https://developers.openai.com/api/docs/guides/latest-model/gpt-6.3-astra.md)、[模型卡](https://developers.openai.com/api/docs/models/gpt-6.3-astra.md)与[持续推理](https://developers.openai.com/api/docs/guides/persistent-reasoning.md)区分 API 的固定 effort 和持续模式。6.2 的 Pro、Ultrafast 参数不可直接迁移。项目没有常驻 Responses 请求循环，无需在根目录强制切模型。
- [AGENTS.md](https://learn.chatgpt.com/docs/agent-configuration/agents-md.md)、[Skill](https://learn.chatgpt.com/docs/build-skills.md)、[配置参考](https://learn.chatgpt.com/docs/config-file/config-reference.md)、[MCP](https://learn.chatgpt.com/docs/extend/mcp.md)、[子代理](https://learn.chatgpt.com/docs/agent-configuration/subagents.md)与[长任务](https://learn.chatgpt.com/docs/long-running-work.md)给出发现路径和作用域。Codex CLI 0.175.0 默认列描述，0.176.0 起默认只列名称和位置。提高描述质量仍有助于显式选择及其他客户端，不能单独解决新版首轮触发。
- [函数调用](https://developers.openai.com/api/docs/guides/function-calling.md)、[工具设计](https://developers.openai.com/plugins/plan/tools.md)、[元数据](https://developers.openai.com/plugins/guides/optimize-metadata.md)与[工具搜索](https://developers.openai.com/api/docs/guides/tools-tool-search.md)支持明确用途、参数及副作用。本库据此审查 MCP 描述和服务端校验，未启用新 API 功能。
- [上下文压缩](https://developers.openai.com/api/docs/guides/compaction.md)、[会话记忆示例](https://developers.openai.com/cookbook/examples/agents_sdk/session_memory.md)与[工程环境设计](https://openai.com/index/harness-engineering/)用于评估长任务恢复。项目以受控文件、Git 和宿主回读为证，未把会话摘要当作工程真值。
- [评测实践](https://developers.openai.com/api/docs/guides/evaluation-best-practices.md)、[Skill 评测](https://developers.openai.com/blog/eval-skills.md)与[Promptfoo 指南](https://developers.openai.com/api/docs/guides/promptfoo-codex.md)支持使用可执行判据、反例、可追溯输入和重复试验。沿用仓库现有的离线测试与 CLI，未引入评测服务依赖。

曾尝试的 [noninteractive.md](https://learn.chatgpt.com/docs/noninteractive.md) 返回 HTTP 404。依据官方索引改读 [non-interactive-mode.md](https://learn.chatgpt.com/docs/non-interactive-mode.md)，HTTP 200。首次路径未用作结论依据。官方说明用于确认客户端和模型行为，具体电气要求、工程状态与权限仍取自原厂资料、当前用户和本库实现。

## 基线问题与证据

以下文件链接便于转到现行代码。核查原文可运行 `git show f8880be:相对路径`。表中风险来自代码和负例，可由测试触发的误判不代表历史工程实际发生了事故。

| 位置 | 基线问题与可观察后果 | 处置依据 |
|---|---|---|
| [根约定](../../AGENTS.md)与[README](../../README.md) | 每项任务都带有较长的会话、操作和布局细目。README 仍称开发主线 27 个 Skill 和 3 个服务，容易把外部工程配置、历史发布与仓库配置混为一谈。 | 根保留决策边界、强制前置和任务路标。具体流程移到对应 Skill 或引用。保留版本化历史记录。 |
| [CLI 参考](../../.agents/skills/drive-lceda-cli/references/lceda-cli.md) | `get*OrderUrl` 已生成真实订单数据，旧文把确认放在开页前。导出重名示例先提删除旧文件。 | 将授权检查前移至真实副作用发生前。默认使用新路径。查阅、导出、生成订单和付款分别判断。 |
| [布局](../../.agents/skills/place-interface-group/SKILL.md)、[ECO](../../.agents/skills/replace-eco-traces/SKILL.md)和[工作台](../../companion/workbench_mcp.py) | “沿用预览参数”容易误传 moves，缺少预览标识及结果字段说明。旧线清单与点数上限缺失。负坐标和负号开头网名可能被 Node 当作选项。 | 分开写明绝对位姿、预览标识、坐标、范围和操作特有的回执。用单个带等号参数保持原值。 |
| [知识入口](../../knowledge/mcp_server.py)及 [AM64x 审查](../../.agents/skills/review-am64x-ddr-layout/SKILL.md) | PDF 页工具只返回已导入文档的文本，旧指令却要求据此复原图示基准。阻抗检查对部分占位输入仍会给出范围判断。 | 图形回到同版原页。区分资料不适用、证据缺失和外部场求解结果比较。 |
| [在线通道](../../extension/src/online.ts)及[服务](../../companion/online_mcp.py) | 配对握手已限权，旧 `bridgeInfo` 却仍报告完整本机能力，断线和错误结果可能诱发重复调用。 | 只列该连接实际获准的方法与能力，连接失效后先核实现场。此问题影响能力报告，未证明曾经绕过写入限制。 |
| [原生路由](../../extension/src/routing.ts)与[路径副本](../../extension/src/route-path.ts) | 部分网络完成仍可能进入底层保存分支。路径保存前的记录不足以发现保存期间的设计漂移。 | 排除 partial。保存后重新读取同一画布，失配仍保留已保存事实，撤销失效的核验标志。 |
| [DRC](../../extension/src/host.ts)与[写入账本](../../companion/write_receipts.py) | 原分组摘要取固定前缀，完整明细不能证明分组完整。普通走线、重铺、原生保存的成功字段和身份不同。 | 分开续页并绑定同一报告。按操作核对身份、状态、保护对象及回执，结果未知不重发。 |
| [MCU](../../extension/scripts/mcu-2l-model.py)、[四层 ECO](../../extension/scripts/eco-4l-bank-model.py) | 夹具只允许有限决策，却投递整份布局正文。相同任务的两端题面格式不同，观察、建议和可选动作交织。 | 限定为选择一个偏移或按实读坐标生成移动清单。保留主控对实际几何与 DRC 的验证。此结论限这两个夹具。 |
| [Skill 发现](../../evaluation/skill_discovery.py)与[知识问答](../../knowledge/audit_model.py) | 文件名、标题、调用尝试、证据命中和有效回答容易混计。整个目录复制还可能带入评测材料。 | 分列选择、尝试、正文匹配及答案。隔离材料并核对当次返回的来源。正文匹配仍不能证明模型理解。 |
| [锁线写入](../../companion/model_write_eval.py)、[留出题](../../evaluation/model_holdout.py)和[回合解析](../../evaluation/model_process.py) | 只过滤完成的工具事件，会漏看未决调用或失败终态。进程退出码和输出文件可能与最后回答矛盾。 | 新运行先核同一回合、服务、工具、身份、顺序及最终回答。旧紧凑归档另按已有字段回放，不能追认当时缺失的证据。 |
| [专项评测](../../.agents/skills/route-selected-nets/evals/)和[干净检出](../../companion/check_checkout.py) | `assert` 在优化模式可消失，测试进程退出 0 可能没有实际用例。直播脚本固定旧工具数也会误拒兼容新增。 | 用显式判据拒绝不完整结果，核用例数与跳过数。按所需工具与重名检查兼容性。 |
| [记录](../../training/record_round.py)与[同步](../../training/sync_round.py) | 基线和上游 `b0f679a` 仅比较相邻两轮预算。按 A → B → A 交错交接时，最近一轮属于 B，返回 A 后可漏掉 A 的上限变大或已用量倒退。 | 对同一批次查最近一次记录。新批次仍须执行者核实授权，不能以新编号延长旧额度。 |

## 保留与待验证

- 未发现项目自建的全局 System Prompt、Developer Prompt、模型路由服务、子代理角色文件或统一思维步骤。少量模拟工程师措辞在固定评测题中，不能推出它们限制所有任务。为保留可比性，不按关键词改写历史题面、评分表和旧报告。
- 保留 30 个 Skill 的名称和边界。多处互链是选型与布局、诊断与路由、通用表与单项测量之间的条件转交。逐项理由见[职责表](AGENT_ARCHITECTURE.md#技能职责与组合)。本次合并了重复说明和回合校验逻辑，未按长度删除制造、选型、安全或厂商条款。
- 触发效果随客户端、全局配置和提示可见范围而变。真实任务还要测冷启动、跨会话恢复、定位误差、设计退化和独立板族首稿。单次入口选择、固定夹具输入字节和负例通过均不能证明 GPT-6.3 Astra 整体设计能力提升。
- 训练默认批量和离线示例属于不同适用条件。主动续批以用户当次授权为准，不能把某次授权写成所有项目永久有效的默认权限。覆盖表、交接摘要与正式盲测答案分别管理。
