# ChatElectra 实际设计与训练共用方法

2026-12-30，在 `codex/self-study-20261225` 上从 `fdc2d07` 开始。结论适用于含本次变更的检出。入口和工具都能独立回归。没有启动新的训练轮、发布插件或向远端推送。

[完整工作约定](../../AGENTS.md) · [37 个入口与工具分工](AGENT_ARCHITECTURE.md) · [训练 Prompt](../../training/PROMPT.md) · [每轮同步](../../training/SKILL-TRANSFER.md) · [机器可读结果](astra-evidence.json) · [PCB 逐项指标和复算](../../evaluation/PCB-BENCH.md)

## 实际画板时有什么不同

原先的六个学习入口和两个案例页由训练任务触发。日常布局、走线和验收的主要入口在新增学习 Skill 后没有同步变化。曾发生本地 main 已合并学习提交，但推理时仍需另查案例才能找到方法的情况。现在同一判据只在日常入口下维护。练习复用判据，评审单独保留历史、相反案例和撤销记录。主流程不需要加载答案或启动训练。

| 目标 | 直接使用的内容 | 实际验证 |
|---|---|---|
| 原理图 | [按功能追源、负载、回路和装配变体](../../.agents/skills/review-imported-netlist/references/schematic-intent.md) | [连线检查](../../.agents/skills/review-imported-netlist/scripts/schematic_wires.py)按页及 WIRE 分组，列交叉、搭接、端接和零长组。逐脚核网表，再看 ERC。 |
| 试排 | [同端点比较和移动负载后的旁路分工](../../.agents/skills/place-interface-group/references/placement-checks.md) | [同面平移计算](../../.agents/skills/place-interface-group/references/placement-candidates.md)由实际焊盘、现版包络和可动集生成绝对位姿。旧避让区漏掉锚点时拒绝计算。需要实际预览及试走。 |
| 布线 | [分流和盘边](../../.agents/skills/pcb-routing-style/references/route-checks.md)、[换层和铜边](../../.agents/skills/pcb-routing-style/references/via-checks.md) | [寻路器](../../extension/scripts/route-planner.mjs)查障碍索引并复用同一搜索中的碰撞结果。端点被矩形挡住时，可用[实铜离线试走](../../.agents/skills/pcb-routing-style/scripts/route_probe.py)。不能以离线结果替换写板基线。 |
| 供电 | [从入口和局部旁路两个起点量回路](../../.agents/skills/design-power-supply/references/return-paths.md) | 固定电容与原脚对，记录供电段、回地、地岛负载及实填铜。区分板上孔、路径用孔和换层。 |
| 高速 | [差分与参考缺口](../../.agents/skills/review-highspeed-layout/references/signal-paths.md)、[DDR 分组与公共时钟](../../.agents/skills/review-highspeed-layout/references/ddr-checks.md) | 两个负载分别对自己的 CK 量偏差，同时报告最差脚与退步项。缺层速、孔深或封装延迟时只比较几何。 |
| 验收 | [分阶段核实写集、旧铜、重铺和冷开](../../.agents/skills/review-route-copy/references/copy-checks.md) | 对照副本身份、物理端点、飞线和逐条 DRC。保留原始失败回执，写入不明先核请求和现场。 |

六个学习入口通过八份按需资料与生产专项共用方法。[覆盖测试](../../tests/test_skill_transfer_routes.py)对 22 个现存案例各选一个代表性风险并检查双端入口。22 个案例已按内容摘要在本机库查到。校验覆盖历史引用、方法入口和代表性反例，不能证明每个自然语言建议都有独立板族收益。原始记录保留在[布局证据](../../.agents/skills/learn-placement-style/references/oshwhub-lessons.md)与[布线证据](../../.agents/skills/learn-routing-style/references/oshwhub-lessons.md)。

### 每轮训练如何更新

开题保留 HEAD、工程版本、委托范围与输入。首稿冻结后，逐条列出哪些判断成立、哪些被反例推翻。能测的写成检查器和回归，新增方法当轮进入正式正文或从正式 Skill 直接可达的参考页。每条结论有原文和理由。新增或修订为 `change`，撤回为 `remove`，复用已有方法为 `retain`，证据不足为 `pending`。后两类仍须绑定现存实操方法。用板族、旧例回归和隔离对照决定是否升级为默认偏好。没有新增知识时不堆砌例句。

- [正式轮记录](../../training/record_round.py)和[同步](../../training/sync_round.py)核开题基线、已提交正文、链接、工作区一致和续题身份。第 34 轮 T0022 的结构化记录为 L3。保留历史指针，精确识别既有例外，不接纳任意手改。用本地临时 Git 仓库验证了第 35 轮预检，没有产生真实新轮次。
- OSHWHub 独立系列用[案例校验器](../../training/tools/oshwhub_lessons.py)，新结项必须走 `--verify-transfer --current` 和 `--sync --current`。[监控任务](../../training/oshwhub-study/MONITOR.md)核当前提交。原版 22 例能按固定摘要恢复，不能冒充新结项。历史归档、生产方法更新、本机入库和远端发布分别记账。
- 工具验证版本和可达原文。评审仍要核结论与原文是否相关、有无遗漏。裸 Git 提交不触发后台校验。正式远端交接仍有分支、历史白名单及授权检查。详见[操作示例](../../training/SKILL-TRANSFER.md)。

## 官方建议、工程选择及假设

指定六篇均在审查时联网读取。项目通过本机 Codex 或 Claude Code、MCP 和插件执行。未发现项目自建的 OpenAI API 常驻主循环。系统与开发者隐含指令、上下文压缩、持久记忆和平台权限由宿主管理。可核实的上下文包括根文件、目录、客户端实际工具、题面摘要及成功返回的正文。无法从这些记录还原服务端全部消息。

| 官方依据 | 项目如何使用 |
|---|---|
| [GPT-6.3 指南](https://developers.openai.com/api/docs/guides/latest-model?model=gpt-6.3-astra)与[模型页](https://developers.openai.com/api/docs/models/gpt-6.3-astra) | 支持调用工具、结构化输出和 MCP。固定推理强度与持续推理分开设置。没有把 API 参数写入项目级客户端配置，也未根据上下文容量扩大常驻材料。 |
| [提示工程](https://developers.openai.com/api/docs/guides/prompt-engineering)和[Codex 示例](https://developers.openai.com/cookbook/examples/codex/prompting/readme) | 稳定约定进 AGENTS，当前目标和验收条件随任务。对提示改动使用同一组输入验证，保留版本摘要。 |
| [中文发布说明](https://openai.com/zh-Hans-CN/index/introducing-gpt-6-3-astra/)和[ChatGPT 提示实践](https://help.openai.com/en/articles/10032626-prompt-engineering-best-practices-for-chatgpt) | 发布说明给出定位，不能据此推断布板准确率。目标应具体，按结果修订。 |
| [Codex 项目约定](https://developers.openai.com/codex/guides/agents-md)、[Skill 发现](https://developers.openai.com/codex/skills)和[上下文压缩](https://developers.openai.com/api/docs/guides/compaction) | 入口按需展开。模型可能只看到名称和路径。任务恢复以工程和回执为准，外部项目使用安装根下的真实正文，不依赖本仓库会话记忆。 |
| [函数调用](https://developers.openai.com/api/docs/guides/function-calling)、[结构化输出](https://developers.openai.com/api/docs/guides/structured-outputs)和[评估实践](https://developers.openai.com/api/docs/guides/evaluation-best-practices) | 明确参数与失败条件，校验业务约束，保留负例。厂商 MCP 的动态方法依靠当前窗口签名，未给自定义 MCP 协议生搬 Responses 参数。 |

本项目的工程选择是由模型识别电气意图、可动范围、优先级和取舍，计算程序生成和验证几何。避免要求模型直接猜测焊盘、孔或转折坐标。器件与叠层专用约束、权限和不可逆操作仍由对应流程把关。新假设是主入口直达可以帮助陌生板首稿减少返工。当前结果验证了部分检索与计算能力，尚无足够独立盲测支持这一因果推断。

## 实际加载、运行和失败恢复

审查覆盖项目注册、Codex 和 Claude 转发、安装到外部工程的包装文件、训练历史与当前任务书、知识库及评测程序。另核对了近期迁移、DDR 和插件合并对话与 Git 记录。历史发布和操作授权没有转入当前任务。每个 Skill、工具和控制器的职责及输入输出见[架构表](AGENT_ARCHITECTURE.md)。

- 运行 `evaluation/instruction_inventory.py --catalogs`，核两套 37 个入口和 28 项扩展注册。另按本机工作树配置逐一启动服务并取清单。原生 JLCEDA Pro 4.1.148 提供 3 个工具，知识库 6 个、工作台 25 个、共享 Agent 3 个。目录和上层转发有重叠。只验证了发现、参数、测试所覆盖的操作。未对每个 SDK 方法做实机写入。
- Mac 的默认 PATH 缺少 `lceda-pro` 及 `python`。沿用本地 main 的服务启动与协商逻辑，修复官方 CLI、工作台路径和 `LCEDA-Pro.*` 大小写。知识与共享服务保留现有 Python 环境。当前进程只直接暴露知识库及共享 Agent，独立握手核过其他两项。旧会话需要重新加载相应服务才能看到新工具 Schema。
- 共享服务首查 `online_sessions({"methods":[]})`，再按窗口取指定方法。未传参数仍返回完整目录。以同一批实际 3 个窗口、34/49/49 个方法重放，原完整 JSON 文本为 50,284 UTF-8 字节，现版全量 47,956，名称和权限 2,793，含两个指定方法的签名 5,049。字节量不等于模型消耗。
- [调长回执](../../companion/online_mcp.py)核工程、文档、预览、请求、保存、真实增删和 DRC。用同一批负例回放，旧代码漏报的 25 个失败断言已通过。[共享写锁](../../extension/scripts/agent-write-gate.test.mjs)从 1/5 到 5/5。两项修复源于本地 main 的 `5ed5ed6` 和 `9e472fb`。异步作业仍需核终态，不能因释放锁就认为已完成。没有向用户运行中的 EDA 安装本次构建。
- 旧评测器把 CLI 启动时的 Interrupt 超时告警当成失败。只识别回合前该类告警，拒绝未结束的调用、未授权动作和不完整回合。初次运行无效，不作正确率基线。

## 同条件模型实验

Codex CLI 0.180.0-alpha.5.1，请求 `gpt-6.3-astra` 和 `low`，临时会话，无人工答题。CLI 没有返回可单独确认的实际模型 ID。50 题一次性投递，固定题序 173。分支目标以外的题库、评分器和工具限制保持一致。每组一次，缓存和运行时环境影响计时，不能据此估算长期成本。

| 输入 | 入口与动作均正确 | 动作正确 | 输入 / 输出 token | 秒 |
|---|---:|---:|---:|---:|
| 基线 fdc2d07 | 46/50 | 50/50 | 11,340 / 714 | 25.591 |
| 去掉根约定，仅目录 | 47/50 | 50/50 | 10,261 / 729 | 24.679 |
| 调整分流 943b994 | 50/50 | 50/50 | 11,077 / 687 | 22.538 |
| 加入直接方法入口 123216e | 50/50 | 50/50 | 11,741 / 687 | 23.428 |

最终分类输入比基线多 401 token，未出现误授权副本或无效答案。保留直接入口是为了让日常工作可找到判据。六个学习主文件从 20,914 降到 6,100 字节，训练 Prompt 从 11,946 降到 7,635 字节。实操资料另按需加载。

[自然语言发现测试](../../evaluation/skill_discovery.py)从 Git 修订构造隔离工作目录，不交付历史案例或评分答案。只统计成功工具输出，区分正文、完整段落、最终答案和未分类事件。

| 任务 | 旧 / 新回答正确 | 旧 / 新目标判据完整段落 | 旧 / 新输入 token | 旧 / 新秒数 |
|---|---|---|---|---|
| 两负载共用时钟 | 是 / 是 | 未观察到 / 已观察到 | 37,565 / 23,870 | 20.565 / 14.546 |
| 负载移位和旁路 | 是 / 是 | 未观察到 / 已观察到 | 23,774 / 26,310 | 18.645 / 16.584 |

两个任务的严格整页读取项均未通过。首次检查发现模型可能用搜索只读相关段落，另加逐段全文哈希记录并重跑两版。旧任务答案也正确，不能把读取命中算成正确率提升。独立 DDR4 报告题前后均能回读专项正文、成功调用一次知识工具并命中两个超限位，分别用时 36.292 和 35.470 秒。记录中可分类的失败命令和失败知识工具均为 0，未分类事件保留，不能据此推算所有调用的有效性。未验证跨日自动运行、跨账号恢复和大规模连续压缩后的表现。

## PCB 与原理图验收

[89 个同端点试题](../../evaluation/PCB-BENCH.md)来自 3 个板族的 10 个工程版本。通过单层几何复核的候选从 36 增至 39，碰撞检查预算耗尽从 27 降到 0，仍有 22 题耗尽状态预算。共同解出的 36 题缩短 2.854 mm，多 3 个拐角，近障长度占比从 14.23% 增至 14.83%。精确铜形独立复算得到 60 个候选。不能把这三个数字解释为整板布通率。完整指标含回流、差分、关键网、实际过孔、去耦、制造风险及原作者对照，缺少独立专家评分和实物性能数据。

[配对工程回放](../../evaluation/paired_replay.py)从 TinyFPGA-BX 的真实工程移去一条 LED 顶层铜段。用飞线端点与 630 条异网顶层线复算，矩形报告 `ie972` 受阻，真实线边净距 8.713355 mil，要求 3.937008 mil。补回 109.292598 mil 直线后与归档 PCB 逐字节一致。KiCad 源图在两个原有 GND 交点切分三根线。LCEDA 配对页保持原样。原理图 145 个导线组有 18 组仅含零长段。几何命中还需电气与图面确认。

4.1.148 实机以每会话 OFFLINE 模式在独立临时目录打开改前和改后工程。首次旧脚本继承 ONLINE，未取得就绪工程，已关闭该临时会话。改用显式离线参数后，对照复核完整结束。测试窗口均已关闭，原有会话状态和宿主进程不变。

| 实机读数 | 断线版 | 恢复版 |
|---|---:|---:|
| LED 飞线 / 全板飞线 | 1 / 3 | 0 / 2 |
| PCB DRC | 21 | 19 |
| 配对器件 UID / 逻辑端点 / 实体焊盘 | 44 / 224 / 231 | 44 / 224 / 231 |
| 原理图浮脚 / 缺封装 / 悬空报项 | 1 / 51 / 6 | 1 / 51 / 6 |

逐项 PCB DRC 指纹减少 2，新增 0。两条剩余飞线均为 +3V3。保留 7 组同成员异名及 10 个原理图空网端点。该回放只验证一个修复，不能据此放行生产或宣称已完成新板设计。

## 复现与后续

本次 Python 回归按目录分开运行，`tests` 492、`companion` 147、`knowledge` 41、`evaluation` 343、`extension/scripts` 9，共 1,032 项通过，子例另计。测试缓存取六板的固定修订和 TinyFPGA 五份原资料，逐一核对摘要。旧 Qwiic 金样包含解析器版本，首次用 Gerbonara 1.6.3 比较有两项失败。复测按其原要求隔离使用 1.5.0，其他 CAM 检查仍用 1.6.3，未改金样。TypeScript 检查、431 项 Vitest、两种扩展构建和隔离端口 Agent 联调均通过。模拟插件检查和本机实际读板属于不同证据。

在完整仓库根按需执行。前两条离线检查。模型测试使用当前账号。带 `--host` 的回放会新开两个隔离的本机测试会话，需要可用的官方 CLI。输出路径须为空。Mac 可通过 `CHATELECTRA_LCEDA_CLI` 指向本机可执行文件。

```sh
python3 evaluation/instruction_inventory.py --catalogs
python3 evaluation/pcb_bench.py --compare > pcb-comparison.json
python3 evaluation/agent_intents.py --revision 123216e --surface names --seed 173 --codex gpt-6.3-astra --effort low
python3 evaluation/skill_discovery.py codex power-pair pair.json --surface repository-entry --model gpt-6.3-astra --revision 123216e --cases evaluation/skill-discovery/production.json
python3 evaluation/paired_replay.py --host replay.zip
```

下一轮优先在未参与修改的板族上，用同一脚对、同层叠、同预算比较实际首稿。关注剩余 22 个搜索预算问题、25 个端点受阻，以及缩短走线造成的拐点与邻线代价。验证多网同时落铜后的真实 DRC、重铺和冷开，补做匿名人工质量评分。
