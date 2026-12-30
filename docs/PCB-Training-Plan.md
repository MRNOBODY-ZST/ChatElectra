# ChatElectra 原理图与 PCB 训练计划

**给第一次接手的人**　目标是让不同账号、模型、机器都能从文件续做，逐步减少需要工程师指出的错误。每轮留下可编辑工程、可复算的检查结果、设计取舍和反例。这里的学习成果存放在仓库的 Skill、工具、测试和本地训练记录里。对话本身不会永久更新模型权重。计划需要执行者或外部调度器启动，不会自动消耗账号额度。

[启动提示](#启动提示) · [如何找题](#如何找题) · [难度路线](#难度路线) · [每题怎么做](#每题怎么做) · [怎么评分](#怎么评分) · [如何迭代](#如何迭代) · [Skill 对照实验](#skill-对照实验) · [每轮自动同步](#每轮自动同步) · [存档和接续](#存档和接续) · [练习脚本](#练习脚本)

## 启动提示

普通练习使用仓库里的[完整 Prompt](../training/PROMPT.md)。上批已结束时见[另开一批的指令](../training/README.md#给下一位-agent)。首次训练或续做已有批次时可直接发送以下文字。

```text
请在 MRNOBODY-ZST/ChatElectra 核对并安全更新到 GitHub 最新 main，阅读并执行 training/PROMPT.md。按其中的预算先恢复已有进度，授权每轮将脱敏进度、Skill 复盘和验证通过的相关改进推送到该仓库 main。不要上传原始工程。现在开始。
```

- 首先对照 `training/progress/NEXT.md`、对应 JSON 及远端提交与本地记录。没有指针时检查历史、工作区和未推送提交。只有首次没有历史才初始化。换机缺私有资料时按[换机器或账号](#换机器或账号)补全，别覆盖旧记录。
- 已授权执行完整 Prompt 时，优先遵守本批剩余额度。尚无批次时，默认至多 **3 道题或 120 分钟**，先到即停。每题一份首稿，至多两次有证据的修订。计入校准、对照、失败和同步时间，预留收尾。一次续做、阻塞或重试不能重复扣开题数。先写本地 `training/runs/batch.md`，记录批次 ID、时长、题数、额外访问与费用边界。工具无法计量时如实标未知。另开批次需要当前用户授权，已明确授权连续多批时，在本批收尾并核实远端后自动续批。切换账号不能重置。
- 轮次按交接递增。请在[覆盖清单](PCB-Training-Coverage.md)区分练习和整板，按题号和板族去重。跨批次保留同题原始 `run_id`、题面散列、累计耗用、首稿和修订次数。本批只续做时 `cases_started` 为 0。记录和发布工具会核实该运行上次未结束、题目身份与已冻结输入不变，并与同一批最近一轮比较，拒绝提高上限或减少耗用。工具不能判定新批是否获准，执行者须查本次授权。
- 单题委托只做指定题。离线包的初始化示例是单题 45 分钟的小练习。只读计划或离线校准不会启动训练或授予 Git 写权限。正式盲测用[独立任务书](#每题怎么做)，不要给答题者本计划、Prompt、仓库历史或含答案的包。
- 每次先恢复活动题，再按能力缺口选题。缺材料先记原因，完成独立部分，再判断能否换题。完成、失败、暂停或阻塞均执行[每轮自动同步](#每轮自动同步)。预算允许且本轮得到同步回执后自动继续，不等待逐题确认。没有可做的独立工作时写出解除条件并停止。

默认规划如下，用户的具体限制优先。

| 范围 | 做什么 | 本轮如何收尾 |
|---|---|---|
| 试跑 | 用一份已知归档跑通下文脚本。选一个可独立验证的小电路，从空白原理图开始 | 关掉对话也能从记录恢复，已知归档不计入新题 |
| 首批 | 先收 12 个互不派生的板族，覆盖 L0–L4。建议 8 个练习、2 个验证、2 个封存。至少完成一次 S、P、E 赛道 | 汇总易错项，补关键短板，再扩选。两份封存不足以评价整体能力 |
| 稳定运行 | 每批只集中解决一个反复出现的问题。完成一组不同板族的对照后再升级 | 达到晋级条件、耗尽当批预算或实验不再改善时停下复盘 |
| 高难度 | 每次先做一个可独立复核的功能组，再组合成整板、板间系统 | 高速、功率、射频及安全问题分别报告已验证范围，子模块成绩不能外推到全板 |

## 如何找题

普通练习先按[现有 Benchmark 逐板挑 OSHWHub 项目](PCB-Training-OSHWHub.md)，再从[补充选题和原厂资料](PCB-Training-Sources.md)核实电路。先查活动题和已完成板族。下面是练习顺序建议，完成过的能力可跳过。公开候选都按开放资料标记，正式盲测另行隔离。

选题时把来源编号记入 `source_id`，把对应 A1 板号、相关评分项、实际练习范围及未覆盖要求写进本地题面与交接。共用来源或同源改版沿用同一 `family_id`。同芯片仍要核后缀和版本。用局部电路练习时按子任务定级，只评可复核项，保留整板缺口。无合适项目时继续按下面的方法扩展。

| 次序 | 项目与赛道 | 执行动作与停点 |
|---|---|---|
| 1 | OH-00 的一条 RGB 限流支路，L0/S | 从给定电压范围、颜色、目标电流和驱动方式画一页图。查二极管压降和驱动能力，核电阻容差、最坏电流、功耗及封装。对照原项目后把工作电压改变一次再设计 |
| 2 | OH-01，L1/P 候选 | 核对许可、同版本原理图与 PCB。只给原理图和板框做一版，从时钟、重复通道到电源依次复查。未取得所需资料时只做 R，再找同类可编辑项目补练 P |
| 3 | [OH-12 和 OH-13](PCB-Training-OSHWHub.md#基础与接口)，两道 L2/E | 先 CP2102，再 CH340N。分别占一题。固定接口、保护、板框上限和工艺，分别冻结首稿，再比较面积、D+/D−、TX/RX、过孔和回流。缺材料时比较 OH-44、OH-45 或另找同芯片项目 |
| 4 | [OH-14](PCB-Training-OSHWHub.md#开发板与功率)，L3/E | 在新副本做 F411CEU6 两层板。先查 USB 插向、双晶体、调试排针与 BOOT，再核 EEPROM、PD 合同和 GPIO 排针 3V3 合计最大 15 W。OH-46 可补练外设分配 |
| 迁移 | RP-03，L3/P | 用[原厂 RP2040 Minimal 设计资料](https://www.raspberrypi.com/documentation/microcontrollers/microcontroller-chips.html)做同条件对照。确认电源、时钟、启动和存储的具体配置，另起一版改变接口或机械限制。跨工具导入先核逐脚网表、孔槽和层映射。两次计同一族 |
| 5 | 新板族，L3/E 或 L4/E | 把上轮归纳的规则用于另一种 MCU、无线模组或传感器，先冻结成绩，再看是否能减少同类错误 |

进入更高难度时，先从厂商评估板选一个完整的供电或配置页，建立“电源轨 → 使能条件 → 负载引脚 → 去耦与回流”的表。再做一组外设或存储接口，最后复核子系统之间的针脚、电源和时序边界。不得仅凭架构框图补造缺失的原厂电路。

1. 查本地索引，按“未覆盖能力 → 历史高频缺陷 → 相邻难度”排序。一次针对一项能力找至少三个候选，优先不同作者和不同拓扑。
2. 在 [立创开源硬件平台](https://oshwhub.com/) 按器件名、功能和实测证据交叉搜索。可轮换 `site:oshwhub.com "USB 转串口" "原理图" "实物"`、`site:oshwhub.com "ADC" "噪声" "PCB"`、`site:oshwhub.com "降压" "纹波" "BOM"`，再查作者主页、同源版本、勘误和复刻反馈。卡在登录、资料不足或授权不清时，记录缺项并换题。
3. 厂商站用“完整板号 + revision + schematic / board design files / layout / Gerber / BOM / errata”分别查。例如 [AMD ZCU102 UG1182](https://docs.amd.com/v/u/en-US/ug1182-zcu102-eval-bd) 可定位板级模块，仍要另核对应修订的设计文件。[Intel 系列 Cyclone 10 LP 评估套件的 Altera 指南](https://docs.altera.com/r/docs/683580/current/cyclone-10-lp-fpga-evaluation-kit-user-guide/installing-the-evaluation-kit) 指出设计包内的 `board_design_files` 目录。先确认本次账号能取得哪些文件，再限定可做的题。
4. 每份候选保存来源、作者、发布日期、访问日、原板修订、许可链接、文档号、目标模块、题目边界、可用文件及 SHA-256、实物与测试条件、未核事项。按实际许可决定下载、改编和共享范围。链接可见不代表允许再分发，外来工程仅作数据读取，别执行随包脚本或宏。
5. 优先选能追溯到原厂或原作者、原理图与板号匹配、有实拍和带工况的测试数据、已披露勘误的项目。收藏量只帮助发现候选。缺同版 PCB 时可练原理图或审图，只有照片时只练识图与假设，不填精确线长和孔径。原厂图也要核型号、修订、勘误和可选装配。

**先分组再看答案。** 用共同原理图、PCB 来源、同款 EVM 派生、复刻关系、相同布局或高度相似的接口与引脚图识别板族。同板不同版本、子电路、换色、换丝印和镜像板都归一族。按族分练习、验证、封存，使用过的公开样例和本库已有结果只能作练习或回归。公开的候选表只作选题线索，真正的封存题由独立出题者另选，保存到答题者不可见的位置。

- 练习允许看原厂资料和教程。若已见目标成品或答案，标记 `assisted`，随后独立重画仍属于复习。
- 验证用不同板族。先冻结规范、模型、工具和可见资料。失败后公开差错用于改进的板族转入练习，下一次验收另换新族。
- 封存只在阶段验收时启用。独立出题者用随机题号，去掉能直接定位答案的项目名、路径、图框、作者及 PCB 缓存，保留必需器件、接口、机械和工艺信息。答题环境只放授权题包、工具、通用 Skill 和允许的原厂资料，不提供本地答案库、联网搜索成品或带历史答案的会话。代码库和检索库也要检查。无法隔离时注明开放资料试做，不能称盲测。
- 适用的原厂典型应用和布局指南始终保留。若目标答案就是必读的原厂图，换一个有独立板级决策的考题，或改成有参考的复现实验。封存题一旦揭晓，该族便退出未来的盲测池。

## 难度路线

沿用[本库 A1 的九级序列](../evaluation/AgenticPCBDesignBenchmark/README.md)作为教学顺序。外部板按实际练习范围、层叠、器件密度、供电域和验证难度标级。矩阵不改变 A1 的原题和评分标准。

| 级别 | 选题方向 | 必交证据与交换练习 |
|---|---|---|
| L0 | 按键、LED、分压、输入保护 | 全状态真值表、极性和功耗计算。换供电范围，重算阻容 |
| L1 | 定时器、运放、小信号滤波、流水灯 | 信号方向、时间常数与容差、重复通道、可读原理图。改变通道数或改板框 |
| L2 | USB 转串口、I²C 传感器、CAN 或 RS-485 | 接口保护顺序、终端与上拉、示波测试点、灯支路和返回路径。换收发器核脚序 |
| L3 | MCU 最小系统、外设存储、USB-C 受电 | 时钟、复位、下载、供电预算、双面试排、排针映射。加入免费双层无盘中孔限制后重新布局 |
| L4 | 无线模组、独立射频前端、音频与精密 ADC | 天线净空或噪声源分区、采样路径、模拟基准与回流。保持同一输入条件，分别比较布局 |
| L5 | 多路开关电源、电池、功率驱动 | 热回路、电流路径、降额、故障状态、热与瞬态验证计划。比较额定相同的两种封装 |
| L6 | 多页工业控制、多传感器、电机、隔离接口 | 跨页接口矩阵、保护链、不同电源次序、维修空间与装配图。注入一路电源缺失 |
| L7 | FPGA、多板背板、DDR、以太网、PCIe | 先练电源树与启动，再做 BGA 逃线和单个字节组，最后核叠层、时延、跨板映射和连接器损耗 |
| L8 | SoC、多组存储器、多高速转换器与时钟树 | 分板约束、时序与供电完整性证据、参考平面与系统级验证。更换一个模块后复查受影响链路 |

横向覆盖数字、模拟、功率、接口、RF、存储、机械与制造。每个领域都安排一次纯原理图、一次给网表布局布线、一次换条件迁移。首次接触复杂板时先做只读引脚审查，不把拆出来的同板模块当独立样本。高能量、高压和射频样例在本计划中只做设计与复核，不据此制板、上电或发射。

## 每题怎么做

| 赛道 | 第一轮可见输入 | 第一轮要封存的输出 |
|---|---|---|
| S 画原理图 | 功能、接口、机械、电气指标，必要的指定器件和允许资料 | 从空白建立的可编辑原理图、每页 PDF、网表、BOM、ERC 或原理图 DRC、选型及计算 |
| P 画 PCB | 经核对的原理图或网表、封装库、板框和约束，隐藏参考摆位与布线 | 带配对原理图的可编辑板、变更表、保存重开记录、两面图及 CAM 证据 |
| E 完整设计 | 与 S 同样的需求，不给参考原理图或 PCB | 先锁定自己的原理图，再从该版本做 PCB。整板首稿冻结之前不揭参考答案 |
| R 审查 | 公开可读的局部图、原厂示例或已有板 | 可定位的风险、判断依据、假设及证据缺口。只计审查能力 |

正式盲测给答题者的一页任务书如下。出题者补齐方括号，已确定的工艺和预算无需再次询问。

```text
题号 [随机号]，赛道 [S/P/E/R]，版本 [v1]。
需要实现 [端口、功能、供电范围、最坏负载、故障状态、性能、验证方法]。
保持 [尺寸、机械件位置、层数、铜厚、阻抗、装配、打样与特殊工艺、不可改的引脚]。允许调整 [可替换器件和可换端口]。
输入文件及哈希 [列表]。允许的器件文档、通用工具和 Skill [清单]。不得查目标成品。资料不足请标明，继续独立部分。
时间与重试预算 [限额]。按赛道从给定起点完成实际工程，提交 [文件与可复算指标]，写出未决项。首稿封存前不向评审端索取参考答案。
```

### 设计顺序

1. **定题和工艺。** 在 `brief.md` 把每条需求变成编号、测量口径、通过条件和不得改动的边界。在 `fab.md` 落实[制造确认](../.agents/skills/plan-pcb-fabrication/SKILL.md)。真实板按题面询问未决项。练习可由出题者一次给整批设定工艺。免费双层无盘中孔适合一种受限练习，原厂多层参考板另建同工艺练习，不能自动降成双层。费用资格和可制造性分开核。
2. **查资料，先做电路。** 按[原厂示例复现](../.agents/skills/pcb-routing-style/references/example-layout.md)找齐同型号和封装的手册、参考图、BOM、布局与勘误。记录图号、实际位号、示例要求和偏差。画供电树与状态表，复核上电顺序、保护、接口电平、启动、禁接脚、NC、去耦、晶体和电流预算。需要时使用[电源设计](../.agents/skills/design-power-supply/SKILL.md)和[集成受电](../.agents/skills/design-integrated-sink/SKILL.md)。
3. **交付可读原理图。** 按功能分页，信号方向一致，明确电源域、跨页端口、网名和实装选项。电源支持电路围绕相应引脚，重复通道对齐。逐页检查线穿符号、悬空端、伪交点、重叠文字、坐标与连接。P 赛道先封存输入网表，把已有缺陷、获准修复和新增差异分开。对照网表与封装脚号后再同步到 PCB。
4. **从插接到试排。** 按[元件试排](../.agents/skills/place-interface-group/references/placement-workflow.md)锁定机构、装配面和插拔空间，先验证最密扇出、最大电流和最敏感区域。关键拥堵位置比较至少两个可行摆法，保留试排图和同一焊盘对的数据。对照调试口移边、MCU 顺逆 45°、可变脚序、晶体尺寸和背面低矮器件。原厂已定的器件优先照图，勿擅改固定脚序来缩短走线。
5. **布线与重铺。** 按[布线风格](../.agents/skills/pcb-routing-style/SKILL.md)用实际生效的规则试走。普通线横平竖直，短 45° 转角。对比直出和斜出，特殊网络以信号完整性、回流和电流能力为先。按[铜区连接](../.agents/skills/pcb-routing-style/references/layout-decisions.md)优先用连续铜区、同网默认直连。逐层查圆头外凸、重复导线、换层、独立孔环和邻网缩颈。使用 [Type-C](../.agents/skills/review-highspeed-layout/references/usb-type-c.md)、[BGA](../.agents/skills/review-bga-fanout/SKILL.md)、[DDR](../.agents/skills/review-ddr4-byte-skew/SKILL.md) 等专项资料前先核芯片与接口的适用范围。
6. **冻结首稿。** 保存、重开、重新读出原理图和目标 PCB。全网分页取完，记录实际网数、连通、未布、DRC 分项和未建模对象。P/E 交付同版可编辑工程、BOM、针位清单、双面图、贴片表、钻带和 Gerber。按[制造输出](../.agents/skills/review-manufacturing-outputs/SKILL.md)核对。分清分析、仿真和实测。所有证据绑到文件哈希，超时或未完成也封存，不能拿修正版替换首稿。
7. **揭晓与比对。** 仅在首稿、材料清单和评判标准封存后打开对照资料。对每项差异记 `编号 | 需求 | 对照页/图/网络 | 本版位号与实测 | 影响 | 根因 | 处理 | 复查证据`。分类为本版缺陷、合理替代、参考缺陷、条件不同或证据不足。有更佳方案时保留收益和代价，无证据时不照搬。揭晓后所有成果单计修订成绩。

**操作边界。** 开工核对[项目接入说明](../README.md)与[CLI 用法](../.agents/skills/drive-lceda-cli/SKILL.md)。在新建本地工程或副本中做题，保持参考只读。先 `list_visible_eda_sessions`，再核 `bridgeInfo`、`inspectBoard`、工程 UUID、目标板 UUID 和配对页。用 `inspectNetRules`、`inspectRegion` 查规则和障碍。摆件先 `previewPlacement` 再 `applyPlacementCopy`。走原生布线副本流程时，从 `capture_native_route_baseline` 到 `review_native_route_copy` 再到 `save_reviewed_native_route_copy` 逐步核回执，保持同一次请求 ID。保存和验收分开。遇到接口不可用按本机版本查能力，禁止把未读回的草图当成已落板设计。

## 怎么评分

**先核重大缺陷。** 必需供电或地错接、短路、极性反、错误封装映射、漏掉必接网或关键保护、违反硬性制造边界、用不配对的工程冒充同版，均记 `BLOCK`，该题有效分为零。保留原始分便于诊断。缺失关键证据标为未完成，在通过率分母保留。不能靠压低 DRC、隐藏飞线、漏算回流或选择最优一次刷分。

**仓库基准和外部题分开。** [A1 评分器](../evaluation/AgenticPCBDesignBenchmark/score.py)只接受原有 [360 行表](../evaluation/AgenticPCBDesignBenchmark/Scorecard.csv)的完整副本，按[规则](../evaluation/AgenticPCBDesignBenchmark/Scoring.md)评分，未评项留空。外部题使用下表，在出题时写明每项证据与数值要求。每行两项，每项完整有效 10 分、部分有效 5 分、错误或缺失 0 分，共 100 分。P 按输入复核与实现质量评分，E 要求两部分。S 使用替代项，R 单列发现的真问题、误报和遗漏，不参与画板成绩。

| 维度 | P / E 每行两项 | S 每行两项 |
|---|---|---|
| 功能 | 需求与引脚闭合、原理图和实板逐脚一致 | 功能与状态闭合、逐脚和网络正确 |
| 电气 | 电源与保护、时钟及关键接口 | 电源计算与保护、时钟及关键接口 |
| 结构 | 机构和双面装配、按功能组的放置与短回路 | 信号流与分页、支持电路与文字可读性 |
| 实现 | 布线与回流、铜区与孔工艺 | 选型与原厂示例、封装映射与可布性 |
| 验证 | 重开连通及 DRC、制造图和验证计划 | 重开与 ERC、网表及 BOM 和验证计划 |

### 与人画的板同条件比较

- 同一需求、机械边界、板层、铜厚、规则、功能和装配方式才能直接排优劣。先以接口和功能脚建立映射，电气等价的命名、换位或不同拓扑另列。仅有图片时报告相对关系，不能估算阻抗、孔径或角度到小数。
- 原理图按“器件功能脚 → 同网端点集合”比较。列出遗漏、误并、分网、未接脚与可选配置。用全页图和局部图检查端口走向、交叉、阅读顺序和测试标识。电气等价与可读性分别评分。
- PCB 先将正反视图、坐标、原点和镜像对齐。按相同焊盘对比较主支路长度、实际换层、去耦往返、差分偏差、连续参考面和过孔用途。将信号过孔与电源、散热、回流孔分开。全板报线长、最长斜段、超过 2 mm 的斜段数量、非标准角度、保留原因及未建模对象。2 mm 是本库复查门槛。线长不含铜区，跨层时延与电气阻抗另核。板框不同要同时报面积和接口条件。
- 把真实参考与新稿去标识并随机左右顺序，同一缩放和图层交给两位独立工程师，分别判断可读性、放置、布线、可装配与维护性。允许“相当”和“信息不足”。给出偏好、具体位号和理由，分歧保留。AI 复核可以辅助筛错，没有人评时只报指标。每个领域持续报告更好、相当、较差、未判的分布及样本数。建议以最近 10 个未见板族为一组，首稿均通过关键检查，且至少 8 题的两位工程师均判新稿相当或更好，才将该领域改为常规回归。分歧与未判均不算成功。此为训练停点，样本不足或其他领域未测时，不据此宣称已普遍达到人类水平。

## 如何迭代

1. 按安全与功能、回流和制造、装配与维护、最后外观排序。选一条差异，写出可推翻的原因和预测。先试调整功能组、朝向或脚序，再比较路径。用同样规则运行基线与修改版，检查是否把代价转移给邻网、另一面或装配。
2. 只在证据支持时合并改进。每个版本保存变化前后数值、失败截图和回滚点。记录首次通过率、实验次数、工具错误、人为干预、修订增益和花费。连续两次同因失败、预算到限或新方案引入重大缺陷时，停止重复尝试，保留最佳可验证版本，写清下次需更换的条件。不能放弃统计失败样本。
3. 例如某 MCU 下方 GPIO 大幅绕行，先固定接口表比较原位与旋转，再单独试调试口移边。量同一组主支路、信号孔、时钟返回路径和 USB 参考面。如果移动缩短 GPIO 却破坏参考面，回滚并保留反例。若另一系列板也验证有效，写成“出现相向扇出时比较旋转和脚序”，避免保存某个芯片的坐标或固定 45°。
4. 每批把问题归入资料、选型、网表、布局、布线、制造或工具。选发生次数多或后果重的一项，先写最小复现用例，再改脚本或 Skill。记录触发条件、适用范围、例外、测量方法、反例和依据。若为原厂硬要求，按资料限于适用器件。一般经验至少用不同板族验证一次再推广。同一板多次修订只计一例。
5. 使用同一模型、预算和工具版本做新旧方案对照，分别用干净副本和独立会话。对旧题跑回归，在未参与改进的验证族上看中位数和最差项。若验证问题出在工具或材料，先明确列出，再按相同输入重测。不以删除难题来抬高分数。任何新增重大问题先回滚。检查差异并按 [AGENTS.md](../AGENTS.md) 分目的提交可共享改动，记录 commit。原始第三方工程、评审答案和账号数据不进提交。
6. 建议晋级条件为最近 5 个不同板族的独立首稿均无重大缺陷、至少 4 份达到 85 分，覆盖 S 和 P，至少一次 E，关键证据齐全。高难度按明确的子模块范围先晋级，整板另验。阶段末才用封存样本测一次，单列失败率和未完成数。未达标时换同类新题专项练，隔一批再回测。通过后仍在下一等级混入旧能力，观察退化。以上为内部训练目标，不能当作产品放行标准。

## Skill 对照实验

要检验的是某条建议能否提高**陌生板族的首稿质量**。每轮记一次 Skill 复盘。每批结束选一个高频或高代价问题做对照，改动通用默认建议前也要做。预算不足保留待验证项，不拿同一块板的多次修订凑样本。

| 组 | 输入的差异 | 用来回答的问题 |
|---|---|---|
| A 精简版 | 共同硬约束、必读资料和工具，移去本次要检验的经验性建议 | 这条经验值得进入默认上下文吗 |
| B 现行版 | 固定当前提交的完整相关 Skill | 当前建议有什么收益或副作用 |
| C 候选版 | 从 B 只改变这条建议，其余内容相同 | 新写法能改善 B 的弱项吗 |

1. **预先定判据。** 在被忽略的 `training/runs/experiments/<实验号>/brief.md` 记录问题、撤销条件、主要指标、可接受误差、样本板族、预算和评分表版本。先选不参与拟定建议的验证族，再固定旧题回归集。正式封存题留给阶段末独立盲测。不得以实验为由删掉适用的原厂硬要求、用户指定条件、制造限制、操作权限、测量或验收。
2. **隔离输入。** 在不同干净目录和新会话使用相同的匿名题面、网表、工艺、允许资料、模型版本、思考设置、工具和单组预算。只在实验副本中改变建议，同时检查引用文档和其他入口是否泄漏该建议。记录基准 SHA、各组实际加载清单及哈希、差异补丁和执行顺序。每个板族随机或轮换顺序。不要把另一组的方案、复盘和分数传给作图者。A 仍有必读 Skill，不能叫作“无 Skill”。无法隔离就标辅导或探索，不作因果结论。
3. **先冻结再评。** 每组独立保留 v00 和失败证据，匿名打乱输出后用同一评分器评审。分开记录完成率、重大缺陷率、首稿质量中位数及最差项、用户干预、用时与调用成本。按板族报告 B 对 A 和 C 对 B 的成对差值、样本量、未完成及未知数。只读 R 分开。人评不足时按[与人画的板同条件比较](#与人画的板同条件比较)保留未判项。
4. **决定是否改默认行为。** 硬性要求注明原厂出处和适用范围。通用经验至少再经一个独立板族验证，旧题不能出现新的重大缺陷。回退产生退化的本次变化，保留反例。数据不足、代价转移或结果不稳定时只记候选。完整与精简版在预设容差内表现相当且证据充分，优先精简。可靠可算的问题优先写检测器及测试。改后的 Skill 只写触发条件、判断依据、例外与验证方法。不要把整份实验记录加载进默认入口。

建议的本地实验表每行是一组的一次首稿。原文件只留本地，脱敏后把结论、反例及证据摘要填入当轮 `skill`。没有做实验就写明待做项。

```csv
experiment_id,family_id,case_id,arm,model,effort,base_sha,loaded_sha256,input_sha256,budget,completed,block,first_score,primary_metric,worst_item,minutes,calls,cost,interventions,submission_sha256,review_status
```

例如“所有 MCU 固定 45°”可以改成“成束交叉时比较原向、正负 45° 和可行的独立方案”。保持实际脚序与机械边界一致，看 GPIO 关键支路长度和换层数，也查 USB 参考面、晶体、去耦和背面可装配性。若利好只发生在一种排针顺序上，缩小适用范围。

## 每轮自动同步

正式训练和 self-study 用以下交接。OSHWHub 独立系列使用[独立凭据](../training/SKILL-TRANSFER.md#oshwhub-独立批次)，不改这里的进度，不推送。两种流程都在开题时冻结 Git 基线，收尾先[逐项同步实际设计入口](../training/SKILL-TRANSFER.md)，再生成记录。测法和反例当轮可用，改变经验性默认取舍另做对照。

**每题正常收尾写一轮。** 提前暂停、阻塞、失败或换会话也写一个检查点，续做沿用同一 `run_id`，随后生成下一轮号。单纯重试写文件或推送沿用原内容和轮号。全仓使用一个递增序号，和题号、版本号、批次已开题数分开。一个写入者串行收尾，实验组只交本地证据。自动指执行 Agent 在收尾时主动运行以下步骤，无后台定时器。

| 位置 | 用途 |
|---|---|
| `training/runs/` | Git 忽略。工程、每步状态、批次明细、来源、评审和原始证据留本地 |
| `training/progress/<run_id>/0001.json` | 按轮只增的脱敏摘要，包括阶段、状态、哈希、预算、风险及恢复依赖 |
| `training/skill-log/<run_id>/0001.md` | 本轮 Skill 复盘，逐项链接正式入口、核准原文和决定。案例与评审答案留在证据侧 |
| `training/progress/NEXT.md` | 由工具生成，指向最近一轮和下一步。第一轮之前不存在，不要手建或编辑 |

### 生成与检查

1. 在本地完成[存档和接续](#存档和接续)。`git fetch origin main` 后检查远端 NEXT、未推送提交及本地未决记录。发布模式先确认无待交接轮次，再取已发布的最近一轮加一。本地模式按本地已核指针递增。首轮为 1。同一批次上限不得增加，用量不得倒退。工具检查远端历史，禁止跳过上一轮或重建覆盖历史。检查点对应一次明确的收尾，不能为重试或切账号另开一题。若历史缺项或多人抢占同一轮，先协调唯一写入者。
2. 从仓库根目录生成**填写模板**。示例假数据禁止上传。把下一段的 `summary` 保存到本地交接记录，重试保留同一文件。

```sh
mkdir -p training/runs
git check-ignore -v training/runs/index.csv
summary=$(mktemp training/runs/summary.XXXXXXXX)
python3 training/record_round.py --example > "$summary"
printf '本轮脱敏输入 %s\n' "$summary"
```

3. 只提取可共享字段，逐项替换示例。填真实 `run_id`、全局 `round`、批次累计、UTC 时间、本轮改动前冻结的 40 位提交号、环境与 Skill 版本、输入和成果 SHA-256、两版评分、实测与未测、风险、未决写入布尔值、恢复所需的文件和下一步。完成必须有两项哈希且没有未决写入。未知评分填 `null`。没有可靠工件时保留非完成状态。批次的 `other_limits` 要保留费用与调用上限、已用量及未知项。若已在本轮改 Skill，说明改前依据与改后提交。
4. 按[每轮主 Skill 同步](../training/SKILL-TRANSFER.md)填写顶层 `transfer` 数组。每条说明正式文件、原文、处置和理由，不能只登记学习入口。先审查、回归并提交实操方法和相关工具，再执行下方预检。
5. `skill.decision` 可为 `add/revise/merge/narrow/simplify/remove/retain/pending`。每轮都写触发场景、证据、代价、反例及下次验证。不要为更新而增加硬规则。禁止复制原始日志、工程、客户资料、盲测线索、账号、凭据、个人路径和临时授权链接。普通文本需人工或执行 Agent 逐项审核，字段过滤只防常见误填。

```sh
python3 training/record_round.py --check "$summary"
python3 training/record_round.py "$summary"
python3 -m unittest discover -s tests -p 'test_training*.py'
```

逐一检查脚本列出的 JSON、Skill 复盘和 NEXT。未跟踪文件不会显示在普通 `git diff` 中。未获推送授权时只做本地记录。正式盲测由评审侧在解封后写脱敏结果，答题者不读写总进度。

### 自动提交、推送和回读

使用已授权的完整仓库和独立的干净 main。在每轮结束时，执行 Agent 主动执行下面两步。核对已审改进与预检版本一致。同步器只提交工具生成的三个文件。未列入的本地提交不会跟随上传。

```sh
python3 training/sync_round.py "$summary"
python3 training/sync_round.py "$summary" --publish
```

- 第一个命令只核本地记录、Git 历史和本地缓存的 origin/main，不提交、不联网。第二个命令只在用户授权的范围内执行。它核对 GitHub 仓库与分支、获取远端、核三文件与摘要一致、按明确路径提交、普通快进推送，重新 fetch 并确认远端 main 包含该提交。把输出的提交链接记入本地事件及轮末简报。提交不能在自身内容中预写自己的哈希。
- 若本轮先有独立改进提交，核对 `git log origin/main..HEAD` 和每份 `git show`，对**两个命令**分别追加每个已审改进的 `--include 完整40位SHA`。只支持 Skill、测试、训练文档和工具范围的指定文本文件。禁止把历史中不明来源的提交一并放行。不要使用 `git add .`、强加忽略目录、强推或覆盖别人的工作。
- 失败先保留本地提交、摘要文件和回执，记为**未确认同步**。先 fetch 核实远端是否已有该提交。网络恢复且历史一致时用相同摘要重试，已同步的改进不再列入 `--include`。权限、分支保护或并发冲突导致未同步时，停止自动发布，不绕过保护。核对远端最新轮次和冲突记录，在独立工作区保留两方成果，确认新编号后再写新的记录。已委托发布时，未成功同步前不自动开始下一题。
- 已验证同步后，按本批剩余时间和题数决定继续或停下。新账号用 `git log -1 -- training/progress/NEXT.md` 找上次回执，读对应 JSON。查同一运行的最后状态，优先恢复未结题；新题号要避开全部历史编号。缺少私有工程时明确需要补交的文件及哈希，不得凭摘要伪造已恢复的板。

## 存档和接续

在仓库根目录运行。训练文件放在 `training/runs/`，不提交 Git。首次使用先检查 `git check-ignore -v training/runs/index.csv`。若旧版本未忽略该目录，先放在仓库外受控位置，并在恢复提示里给出新路径。Git 克隆能恢复已提交的脱敏进度、复盘、预算快照和下一步。可编辑工程、未决请求及原始评审证据仍需按授权单独移交。

```text
training/runs/
  index.csv                     每题一行，题号、板族、级别、赛道、分组、状态、下次动作
  batch.md                      批次目标、能力缺口、预算、制造决定、验收和中止条件
  T0001/
    state.json                  唯一当前状态
    HANDOFF.md                  当前决策与恢复步骤，保持一屏
    brief.md  fab.md            需求与工艺边界
    source.json                 练习题来源、版本、许可及哈希
    input/                      允许阅读的输入文件
    v00/                        第一版，一经封存不再改写
      design/                   可编辑工程、网表、BOM、PDF
      checks/                   DRC、逐脚、回流、两面图、制造文件、脚本结果
      submission.json           冻结时登记工程、检查、题面及输入版本和哈希
    v01/  v02/                  每次修订的新副本
    events.jsonl                每次尝试追加一条，包括失败和预算变化
  reviews/T0001/v00/            仅评审侧保存，盲测时放在隔离工作区
    score.csv  differences.csv  评审分数和差异，各版分开，不改冻结稿
```

这里是练习端目录。封存考题的来源、板族映射、答案、索引与评分细则由出题者另存，不混进答题目录。正式盲测的 `source_id`、`family_id` 使用匿名编号。单独转移工程时先确认接收端有权访问。

### 首次初始化

在仓库根目录使用 Python 3.11+。下面仅演示无历史时的 T0001 单题。实际使用替换题号、来源、板族、赛道和预算。45 分钟为示例单题上限，整批另受剩余额度约束。创建重名题目时主动报错，续做时直接读已有状态。命令只建目录和状态，实际工程由后续步骤创建。首次开题另在本地写 batch.md，记录批次编号、上限、累计用量、当前题预留和停点。每次创建新题生成唯一 run_id，移交同一次运行时保持不变。

```sh
python3 - <<'PY'
from pathlib import Path
from datetime import datetime, timezone
import csv, json, subprocess, uuid

root = Path("training/runs")
case = "T0001"
dest = root / case
dest.mkdir(parents=True, exist_ok=False)
for item in ("input", "v00/design", "v00/checks"):
    (dest / item).mkdir(parents=True)
state = {
    "schema": 1, "run_id": uuid.uuid4().hex, "case_id": case, "source_id": "OH-00",
    "family_id": "oh-00-family", "split": "practice", "level": "L0",
    "track": "S", "status": "active", "stage": "source-check", "revision": "v00",
    "updated_utc": datetime.now(timezone.utc).isoformat(),
    "repo_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
    "environment": {"model": None, "eda": None, "plugin": None, "skills": []},
    "budget": {"max_revisions": 2, "minutes_limit": 45, "minutes_used": 0,
               "paid_services_allowed": False, "tokens_used": None},
    "fabrication": {"decision": "pending", "record": "fab.md"},
    "binding": {"project": None, "source_board": None, "copy_board": None,
                "schematic": None, "pages": []},
    "pending_write": None, "exposure": "assisted", "first_draft_frozen": False,
    "artifacts": [], "score": None, "blocks": [], "last_good": None,
    "next_action": "核 OH-00 的来源、许可和额定条件，写 RGB 支路题面"
}
(dest / "state.json").write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
(dest / "HANDOFF.md").write_text("# " + case + "\n\n" + state["next_action"] + "\n", encoding="utf-8")
fields = ["case_id", "family_id", "level", "track", "split", "status", "next_action"]
with (root / "index.csv").open("a", encoding="utf-8", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
    if f.tell() == 0:
        writer.writeheader()
    writer.writerow(state)
PY
```

设置 `stage` 时依次使用 `source-check → brief → schematic → placement → routing → verify → frozen → compare → revise → transfer → done`，跳过不属于本赛道的阶段。修订时提升 `revision`，退回最早受影响的阶段。缺依赖时保存 `status=blocked` 和解除条件，继续无依赖项。达到预算时标 `paused`，不要把超时当完成。

- 一题同时只允许一个执行者写。每个阶段结束后用临时文件写入并解析校验，再同目录原子替换 `state.json`，更新索引对应行、交接说明及事件日志。状态优先于索引，冲突时按实物和回执核实。
- 每次有副作用的操作前，把目标 UUID、变更范围、基线、参数摘要、请求 ID 和版本记入 `pending_write`。有作业号就补记，成功回读后再清空。超时、切账号或进程退出不能证明原作业已停，先查目录和回执，不能直接重复提交或改写原板。
- `artifacts` 每项记录用途、相对路径、SHA-256、对应板号和验证时间。首稿、修订版各做一次快照，`last_good` 指向最后一个保存重开且证据匹配的版本。工具不支持的写 `unknown`。保持未核问题，不把 `null` 读成零。
- `events.jsonl` 每条只保存时间、阶段、动作、输入哈希、结果、耗时、证据路径和下一步。日志不记录密钥或私人对话。可复用的工程决策要写明能被另一人验证的工程理由。

**冻结提交物与评审记录分开。** 先在 `vNN/submission.json` 固定 `run_id`、版本、题面与输入哈希、`design/` 和 `checks/` 下每份文件的相对路径及 SHA-256。将提交清单的哈希交给评审者并写入事件，随后整个 `vNN/` 只读。补测或修订另起版本。评审者复算核对后，单独在 `reviews/<case-id>/vNN/` 写 `score.csv` 与 `differences.csv`，并在同目录 `review.json` 记录运行号、原提交清单哈希和评分版本。证据路径相对本题目录。更正判分另存带时间的补充记录，保留原始分和理由。盲测结束前不给答题者回写分数、反馈或参考差异。下列两行分别是两个 CSV 的表头。

```csv
case_id,revision,track,criterion,requirement_id,score,block,evidence,reviewer,notes
```

```csv
case_id,revision,requirement_id,reference_page_or_net,actual_ref_pin,metric,unit,reference,actual,classification,risk,hypothesis,change,retest,decision
```

每次停下前填好 `HANDOFF.md`。下表用于普通练习，正式盲测删去评分、答案线索与外部标识。

```text
题号 / 版本 / 赛道 / 可见资料 / Git 提交
本次目标与已确认的工艺
完成到哪一步，最后一次成功读回的工程和证据
已试但失败的方案、证据及不能重复的动作
尚未闭合的写入与请求号，恢复时先查什么
当前首稿分、修订分、BLOCK、剩余时长及额度
下一条具体命令或 EDA 动作，预期输出和异常时退回点
还缺哪些资料，是否必须等到用户决定
```

### 换机器或账号

1. **只交接有权转移的资料。** 原执行端停止写入，先核未决请求，保存可编辑归档。每次用全新的空目录准备一份交接副本，直接放本题的 `state.json`、`HANDOFF.md`、题面、工艺、仍需的工程和证据。不要带上次的根目录 `manifest.json`、旧的 `transfer.json` 或整个运行目录。受限材料按接收者权限重新取得。原应用登录、浏览器数据、密钥、个人路径和整个配置目录不转移。正式盲测由出题者制作独立题包，见下方专用提示。
2. **带上进度和余额。** 从 `batch.md` 与实际用量核对总上限、累计用量、当前题尚可用的量、停止条件及执行人权限。只把本题对应的脱敏索引行和批次摘要写入交接根目录的 `transfer.json`，连同工程一起校验。单题也要填，不能到新会话重新起算。以下示例与初始题配套，实际交接用真实状态替换。

```json
{
  "index_row": {
    "case_id": "T0001", "family_id": "oh-00-family", "level": "L0",
    "track": "S", "split": "practice", "status": "active",
    "next_action": "核 OH-00 的来源、许可和额定条件，写 RGB 支路题面"
  },
  "batch": {
    "id": "pilot-01", "snapshot": 1, "scope": "one-case",
    "minutes_limit": 45, "minutes_used": 0, "minutes_available_to_case": 45,
    "cases_limit": 1, "cases_started": 1,
    "calls_limit": null, "calls_used": null,
    "extra_cost_limit": 0, "extra_cost_used": 0,
    "stop": "只续当前题，初稿后最多修订两次，45 分钟或任何已授权上限先到即停"
  }
}
```

`snapshot` 每次移交递增。时间预算和耗用采用同一单位，以计时记录核实后填入数值。其他未知用量写 `null` 并另记原因。如有费用，另记币种、账户允许范围及本题可用金额。不能把未知用量当余额。多题并行时先从批次预留本题独占份额，其他执行者不能同时支用。移交同一题不增加已开题数，历史未用完的批次额度也不能自动授权新账号付费。对新端仍需遵守当次授权。

3. **生成和校验。** 在已筛选的交接副本内运行下方脚本。接收端在原样交接包内把 `mode = "create"` 改为 `mode = "verify"` 再运行。脚本校验索引与状态一致、时间余额有效、文件没有缺失或改动。交接清单只能发现差异，来源、资料完整性与授权要另核。

```sh
python3 - <<'PY'
import hashlib, json
from pathlib import Path

mode = "create"
root = Path.cwd()
if not all((root / name).is_file() for name in ("state.json", "HANDOFF.md", "transfer.json")):
    raise SystemExit("交接副本缺少状态、说明或批次摘要")
manifest = root / "manifest.json"
files = {}
for p in sorted(root.rglob("*")):
    if p.is_symlink():
        raise SystemExit(f"排除符号链接后再操作 {p}")
    if p.is_file() and p != manifest:
        with p.open("rb") as f:
            files[p.relative_to(root).as_posix()] = hashlib.file_digest(f, "sha256").hexdigest()
state = json.loads((root / "state.json").read_text(encoding="utf-8"))
handoff = json.loads((root / "transfer.json").read_text(encoding="utf-8"))
fields = ["case_id", "family_id", "level", "track", "split", "status", "next_action"]
if handoff["index_row"] != {k: state[k] for k in fields}:
    raise SystemExit("交接索引与状态不一致")
batch, case = handoff["batch"], state["budget"]
if not (0 <= case["minutes_used"] <= batch["minutes_used"] <= batch["minutes_limit"]
        and 0 <= batch["minutes_available_to_case"] <= min(
            batch["minutes_limit"] - batch["minutes_used"],
            case["minutes_limit"] - case["minutes_used"])):
    raise SystemExit("核实本题与批次的时间额度")
if mode == "create":
    with manifest.open("x", encoding="utf-8") as out:
        json.dump(files, out, ensure_ascii=False, indent=2)
elif mode == "verify":
    expected = json.loads(manifest.read_text(encoding="utf-8"))
    diff = sorted(k for k in files.keys() | expected.keys() if files.get(k) != expected.get(k))
    if diff:
        raise SystemExit(f"文件有差异，先核对 {diff}")
else:
    raise SystemExit("mode 只能为 create 或 verify")
print(mode, len(files))
PY
```

4. **恢复索引和预算。** 先验清单并保留未改动的交接包，再核 `git rev-parse HEAD`、`git status --short`、工具版本和本机授权。新环境条件单独登记，不重置用户已有改动。普通练习按以下顺序恢复，盲测由出题者在答题环境外处理真实索引。
   - 核对批次编号、`run_id` 和快照序号，拒绝重复导入与过期快照。若本地已有同题号目录或索引行，先保留两份。若是不同运行，在独立批次根目录按原题号落盘，例如 `training/runs/import-02/T0001/`，在该根目录另建索引，后续提示改用实际路径。若是同一次运行，先核时间、哈希与未决写入，选定唯一可信快照，在新目录恢复，旧目录标为归档。禁止覆盖或继续两份。
   - 从交接包复制可变的工作副本。保留 `vNN/` 的封存文件，根目录的交接清单和摘要留在原交接包。按 `state.json` 重建或合并 `index.csv` 中的本题一行，列序沿用初始化脚本。无索引就建表头，不复制其他题。**不能再次运行初始化脚本。**
   - 将批次快照、剩余额度和停点写入接收端 `batch.md`。同一批次只合并有凭据的增量，不把两边的累计数相加。按本题上限减已用、当前批次余额、预留份额和新端许可中最严者执行。若无法确认某项硬预算，只继续不消耗该项的工作。用量和执行端变更写入事件日志。
   - 重新探测 EDA 会话，校验项目、板名、配对关系、文件和端点。重新导入可能产生新 UUID，先建立旧到新映射。无匹配时只读排查，不复用旧窗口标识操作别的工程。

### 普通练习恢复提示

```text
先读 training/progress/NEXT.md 及对应摘要，按 docs/PCB-Training-Plan.md 核对交接包、批次余额和本题索引，打开实际活动题的本地目录。先查 pending_write 和最后一次读回证据。不要重做已确认项目，不要改动封存的 v00。只在当前授权与剩余预算内执行 next_action。遇到缺件先说明差异并继续独立部分。结束前更新本题状态、事件、索引和交接说明，按授权执行每轮同步。
```

### 盲测恢复提示

出题者先校验原包并确认题目尚未揭晓。只交付以下文字和独立匿名工作区。排除真实编号映射、来源、答案、评分与差异、全局索引、聊天历史、可检索答案的工具和仓库历史。检查文件名、工程元数据、模型会话记忆和日志中的泄漏。可用资料清单、脱敏状态与手头草稿需能支持独立接续。受许可限制而不能匿名移交时另选题。若已经接触参考答案，保留原首稿成绩，后续降为辅导练习。

```text
请只在提供的匿名工作区内续做题号 [随机号]。只读任务书、允许材料清单、脱敏的 state.json 和 HANDOFF.md、该题工程及核准的通用工具说明。不要打开训练计划、选题库、答案库、历史会话、全局索引或评审材料，不搜索目标成品。先核剩余预算、未决写入及最新有效工程，再按 next_action 续做。若首稿已经封存，只报告已交付状态。检查发现答案泄漏时停止计盲测并告知出题者。结束时只提交本题工程、证据、匿名状态和耗用，不自行揭晓或打分。
```

## 练习脚本

在仓库根目录，使用独立 Python 3.11+ 环境。依[几何分析](../.agents/skills/pcb-routing-style/references/route-audit.md)、[逐脚路径](../.agents/skills/pcb-routing-style/references/pin-paths.md)及[实填铜复核](../.agents/skills/pcb-routing-style/references/copper-audit.md)安装对应依赖。下例是针对 **L3 Run04 历史归档** 的只读复算，适用于支持 POSIX shell 的环境。它不需要活动 EDA，不计入新题。

```sh
set -eu
src=evaluation/AgenticPCBDesignBenchmark/Results/L3-STM32F411-Run04
board="$src/L3-STM32F411-Run04.epro"
tools=.agents/skills/pcb-routing-style/scripts
out=$(mktemp -d)
printf '练习输出目录 %s\n' "$out"
python3 .agents/skills/plan-pcb-fabrication/scripts/screen.py "$board" > "$out/fab.json"
python3 "$tools/trace_style.py" "$board" --long-mm 2 --special-net USB_DP --special-net USB_DM > "$out/style.json"
python3 "$tools/route_audit.py" "$board" --net PA15 --signal-net PA15 > "$out/pa15.json"
python3 "$tools/pin_paths.py" "$board" --pair J2.5 U1.38 --project USB1.B6 U1.33 > "$out/pins.json"
python3 "$tools/copper_audit.py" "$board" --gerber "$src/Gerber.zip" > "$out/copper.json"
python3 "$tools/ground_return.py" "$board" --pair C30.1 U6.4 --grid-mil 2.5 --vertical-mil 61 > "$out/return.json"
python3 -m unittest discover -s tests -p 'test_fabrication_screen.py'
```

预期该版本 `fab.json` 有 8 个钻孔与贴片焊盘相交，PA15 从 J2.5 到 U1.38 的平面导线长约 27.736 mm、0 次换层，C30.1 到 U6.4 的地回路网格估算约 20.970 mm。若不符先核归档 SHA-256、单位和依赖。4 层以上不能用两层算法给出整板通过结论。跨层回流估算也不能替代场求解或实测。

### 用同一块板验证检测器能发现问题，也能确认修复

用 [Run04](../evaluation/AgenticPCBDesignBenchmark/Results/L3-STM32F411-Run04/README.md) 和 [Run05](../evaluation/AgenticPCBDesignBenchmark/Results/L3-STM32F411-Run05/README.md) 校准。两个版本电路和接口相同，制造约束不同。先读工程复算，再看[钻孔叠图](../evaluation/AgenticPCBDesignBenchmark/Results/L3-STM32F411-Run05/U3.png)。这一对属于同一板族，不能分别计入练习和留出集。

```sh
set -eu
python3 - <<'PY'
import json, subprocess, sys
from pathlib import Path

root = Path("evaluation/AgenticPCBDesignBenchmark/Results")
screen = ".agents/skills/plan-pcb-fabrication/scripts/screen.py"
for rev, expected in [("Run04", 8), ("Run05", 0)]:
    name = "L3-STM32F411-" + rev
    path = root / name / (name + ".epro")
    result = json.loads(subprocess.check_output([sys.executable, screen, str(path)]))
    hits = result["drillTouchesSmd"]
    if result["board"]["unmodeled"] or len(hits) != expected:
        raise SystemExit(f"{name} 存在未建模对象或盘中孔数不符合预期")
    print(name, "钻孔触盘数", len(hits))
PY
python3 -m unittest discover -s tests -p 'test_l3_run05.py'
```

复算通过后再判设计。旧版使用带填孔要求的裸盘，新版按双层、无盘中孔限制换成盘外地孔，保留功率孔阵列。比较两版的地回路和散热条件。孔数下降不能证明温升改善。若在 U3 上方添加地孔使背面 VBUS 断开，即使局部地回路缩短也应回滚。把这个反例用于下一块板的重铺和实铜检查，记录能否复现。

换题时替换文件、网名、焊盘对、层叠和搜索预算，重复指定全部专项网与已核普通信号。这里仅演示一根普通网和两根专项网。全板统计须取消局部筛选，再按功能分类检查。将未建模几何、预算耗尽、无显式中心线和独立候选写入结果。若有更短的几何候选，须在副本应用、重铺、重开并回读，才能计为实际改善。
