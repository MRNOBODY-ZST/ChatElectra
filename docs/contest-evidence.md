# 参赛目标与工程证据对照

参赛者于 2026 年 12 月 11 日确认尚未立项。本表按项目计划第 10 章的判据复核公开标签 `v0.6.0`（`300d016`），供首次填报时选定可演示、可复验的目标。正式目标及权重以主办方批准的原文为准。0.6.0 的三个 Codex 整例在同一台 Windows 开发机上分别新建工程，各通过一次。[原定判据](ChatElectra_Project_Plan.md#10--如何证明布通专业和稳定) · [同版资格复核](evidence/qualification-v060.md)

0.6.1 的同包复验也已完成。五次宿主加载核对同一 SHA-256，三个 Codex 案例各一次通过。A 的终板 Gerber 和主钻带还独立复算了 23 个设计网络，覆盖全部 84 个引脚，13 个未用脚各自独立。0.6.1 的安装与案例可按冻结源码、工程文件和模型调用记录分步重跑。下表保留此前 0.6.0 的资格基线。[0.6.1 三例实测](evidence/qualification-v061.md) · [A 的制造文件与引脚归属](evidence/mcu-fabrication-v061.json)

| 计划判据 | 已通过及覆盖范围 | 仍缺的证据 |
|---|---|---|
| G1 工程保真 | 三个自制案例的许可写集与恢复判据通过。A、B 可重开，C 恢复设计摘要。B 独立比对 44 个器件、88 个端点。A、B 的默认终板采用独立 PCB 文档；另在 Key-Gle 单网实证了 PCB、原理图、图页都独立配对的 Board 副本。[三例回执](evidence/qualification-v060.json) · [配对试验](../evaluation/native-holdout/whole-board.md) | 跨板与跨格式保真部分完成。六板导入仍有原始孔径、镀层、填充和板框线宽等逐字段差异或待测项。[逐板审阅](../evaluation/FIDELITY.md) |
| G2 连通与完整 DRC | 冻结 A 的 16 个目标网逐网检查实际铜接触。B 的 43 个网络均为宿主零飞线，42 个非 GND 双端网逐一验证顶层铜链，GND 另按原生封装、4 条锁定顶层支线、4 个锁定通孔和 1 个 L2 实心铜区逐脚复核。C 恢复原来 4 条 DRC 与 1 根飞线。[机器读数](evidence/qualification-v060.json) · [B 的 GND 复核](evidence/bank-ground-v060.json) | 任意板型的浮铜、孤立过孔及多层电源地完整连通图仍待验证。A 的 33 项原始 DRC 中还含 1 项原理图网表错误，副本脱离原理图之后消失，不能计作改线收益。[A 的检查范围](evidence/qualification-v060.md) |
| G3 关键意图 | A 串阻朝向、B 的两个绝对改位与四网局部换线、B 的保护参考对及 C 的停止恢复通过。A2 的 C2→U1.6 供电支路在原生板与顶铜 Gerber 中均找到 8 段，累计 304.6287 mil，C2→U1.5 地返回为 325.4875 mil。C3 未指定地返回脚。[去耦与光绘逐段复核](../tests/cases/mcu-2l/decoupling/A2.md) | 供电回路、高速时序、回流与实物性能仍分别需要相应输入和验证。现有 DDR4 专项针对厂商规定的同 byte 报告量，属于只读核查。[DDR4 检查](../.agents/skills/review-ddr4-byte-skew/SKILL.md) |
| G4 质量与观感 | 同一块 A 板的两种合格固定布局均有 43 段目标铜、零新增过孔，线长为 6074.26 和 6045.77 mil。六个外部板族两轮按各自冻结口径均为 0/54 整例通过；已看过结果后的同板修复可评价工程进展。[固定布局对照](../tests/cases/mcu-2l/layout-pair/pair.json) · [公开板复验](../evaluation/holdout-v2/README.md) | 总体优于原生、跨板稳定性与观感均未证实。A、B 评阅表与回收工具已准备，需两位未参加开发的工程师分别评分。B 两张改位图服务不同的出线需求。[盲评说明与表单](../evaluation/blind-review/README.md) |
| G5 产品性能 | 冻结 A 从请求到首次有效板信息用时 11.137 s，其中宿主就绪后读板用时 0.081 s。原生路由调用至终态 4.768 s。另在已打开的 A 板通过官方 MCP 顺序定位 120 个随机有效 ID，120 个应答均匹配，p95 为 55.76 ms。[阶段读数](evidence/g5-v060.json) · [宿主定位](evidence/a-locate-stdio.md) | 全冷启动超过 2 s 目标。两个远端器件的无界面截图相同，用户可见的居中时间仍待量测。单案各一次的冻结试验不足以估算端到端 p95 或长期成功率，模型账单成本亦待核。已有的本地 SQLite 查询计时单列。[热索引原件](evidence/mcu-index-latency.json) |

## 日常操作和三个演示的区别

在自己的受信任工程内运行接入器，从 Codex 或 Claude Code 确认会话和 PCB 后，可用工作台预览、写入、复查普通双焊盘网，也可通过官方 MCP 调用命名布局与换线接口。0.6.0 的锁线板由程序通过正常 stdio 工具完成预览、写副本、保存、重开和同请求重试。早期 0.4.0 的非交互 Codex 写入试验在客户端批准环节取消，实测创建副本数为零。交互 Harness 在任意用户工程从自然语言到全板设计的成功率还没有测量。[工程接入](../companion/README.md) · [工作台实机](../tests/cases/locked-guard/README.md) · [非交互模型试验](evidence/harness-write-approval.json)

开发主线另用 Claude Code 完成了两份独立的 A 板。两次从五个许可偏移中先后选择 0、+80、−45 mil，对应原生间距冲突 1、2、0 项。控制器执行落位、布线、重开和制造导出。首份目标铜 48 段、6257.98 mil；与 B/C 同修订的第二份为 44 段、6097.76 mil。两份均 16 网全通、零目标过孔。可离线复查各自的观察、决策、BOM、贴片表及 Gerber。[首次实测](../evaluation/claude-mcu/20261211-81580d73/README.md) · [同修订复验](../evaluation/claude-mcu/540eb29-1e8057ab/README.md)

两份 Claude A 板的制造图现可独立复核全板。上下铜、28 个 PTH 及 4 个 NPTH 各自形成相同的引脚分组，23 个设计网络、13 个独立未用脚覆盖全部 84 个引脚。给实际归档加铜、断线、漏钻或互换网络名的六种反例均被检出。[制造图核验与复现方法](../tests/cases/mcu-2l/README.md#从终板制造图复算全部网络)

同款 0.6.0 安装包的 B 案例中，Claude 分别从真实源板读取 J1、J2、R1、R2，选定两组绝对位姿与四条 UART 网络。东北与东南布局改位后原有 13、12 项 DRC，换线并重开后均为零。C 的独立回合调用闭环核验器，报告两个层和八个锁线 ID，恢复后设计摘要、1 根飞线和 4 项 DRC 均与基线相同。模型解释的概括与逐端归属、开发阶段被拒收的 B 回合均保留。[B 的全部试次与复算](../tests/cases/eco-4l/bank/claude/README.md) · [C 的实机与复算](../evaluation/claude-enclosure-v060/README.md)

| 冻结整例 | 模型做了什么 | 专用控制器做了什么 |
|---|---|---|
| A | 看串阻位置与前次 DRC，在预设横移量中先选 0 mil 再选 −45 mil | 提供 8 个允许移动的位号、5 个候选横移量和 16 个目标网，执行预览、移动、宿主求解与独立回读。[控制器](../extension/scripts/mcu-2l-check.mjs) |
| B | 两次通过 `inspect_placement_group` 读取 J1、J2、R1、R2，根据给定方向、位移给出绝对位姿和四个实际 UART 网 | 由该双通道板的几何生成待替换铜路，实际保存两块改版 PCB 并重开比对。[调度](../extension/scripts/eco-4l-bank.mjs) · [板级几何](../extension/scripts/eco-4l-verify.mjs) |
| C | 根据控制器给出的实测两层铜环证书选择停止并恢复，答出板号、层与锁铜 ID | 建测试板和诊断副本，读几何求证书，重开并核对恢复结果。Claude Code 另有调用通用几何工具的独立试验。[Codex 控制器](../extension/scripts/blocked-channel.mjs) · [Claude 模式](../tests/cases/blocked-channel/verified-enclosure/README.md) |

宿主菜单提供“桥接状态”“记录当前板为原图”“与原图对比”，支持切换板和定位可识别的变化对象。保存后的明细差分有原生回执。TinyFPGA 另有运行中收到取消后返回 `canceled` 的实机记录。两个 A 板隔离会话实际验证了运行中的官方 stdio 子进程退出后，由第二个官方 MCP 子进程用相同 `requestId` 接管同一 `jobId/copyId`，保存重开后 16 网全通、全板 DRC 0、源板和保护记录不变。[断线接管](evidence/native-route-reconnect.md) · [宿主差分](evidence/host-review.json) · [取消回执](../evaluation/native-poll-regression/tinyfpga-bx-R0-native-1.json) · [原生作业实现](../extension/src/routing.ts) · [独立复现指引](windows-reproduction.md)

编辑器或插件重载后的作业恢复、独立用户通过菜单完成安装和复查仍待实机验证。

## 申报用素材与授权来源

| 素材 | 填报或分发范围 |
|---|---|
| ChatElectra 源码和安装包 | 冻结仓库可公开读取，有真实提交、三例、发布包和校验和。该标签根目录没有项目通用 LICENSE；公开说明可写“源码可访问、可按固定提交复建”。为自有作品选择并声明对外开源许可由权利人决定。[固定源码树](https://github.com/MRNOBODY-ZST/ChatElectra/tree/300d016a33410268a6b4766cd622e00b9a9ec617) · [发布附件](https://github.com/MRNOBODY-ZST/ChatElectra/releases/tag/v0.6.0) |
| 安装包内的 SHA-256 实现 | js-sha256 0.11.1 由 Chen, Yi-Cyuan 按 MIT 许可发布。安装压缩包随附项目的版权和许可原文，发布页也提供同一许可的单独下载。[上游许可原文](../extension/notices/js-sha256-LICENSE.txt) · [发布附件](https://github.com/MRNOBODY-ZST/ChatElectra/releases/tag/v0.6.1) |
| 作者先前的扩展与 MCP Server | 作者已允许本项目参考与复用。0.6.0 复用了按宿主查询、配置任务和采画布的思路，发布路径使用官方 MCP。两个对照修订的仓库树均未列通用 LICENSE；旧 Server 树还含宿主资源备份，不随本版打包。来源树和第三方材料需分别确认对外分发范围。[原扩展固定修订](https://github.com/jiangyiqi99/lceda_mcp_extension/tree/e64a247505f91fbb1a69a8ca0fdf5005110b787f) · [原 Server 固定修订](https://github.com/jiangyiqi99/lceda_mcp_server/tree/3564340aef414ae5b85fd7e3246b281b4fcd2dd6) · [本版打包清单](../extension/scripts/build.mjs) |
| 案例、器件库、上游硬件 | A/B/C 为自制测试设计，A/B 的原生工程由宿主系统库生成器件实例，授权来源与自有控制器代码分别处理。六板目录的清单按设计逐个固定来源、修订、许可文件及哈希，涵盖 CC BY-SA 3.0/4.0、CERN-OHL-1.2、Apache-2.0。Key-Gle 材料按下方随附说明署名。[A 的器件来源](../tests/cases/mcu-2l/README.md) · [六板清单](../evaluation/holdout-v1.json) · [Key-Gle 来源与 NOTICE](../evaluation/native-holdout/README.md) |
| 厂商知识 | Espressif 指南摘引与七张改编卡适用 CC BY-SA 4.0，中文卡收窄适用条件。TI 与 Microchip 项列出修订、页码、原厂链接和短引文。工程师自行导入的本地文档与官方指南保留各自授权。[知识材料与许可说明](../knowledge/README.md) |

**Key-Gle 研究附件署名**

硬件设计来自 @clomads / vdbx.io 的 Key-Gle，固定修订 `a84da78465f0fc2ee06b5334a71222cd4f0e09b6`。ChatElectra 在隔离工程中遮盖一段底层 KEY1 铜、在独立 Board 副本补线，并导出几何、网表及 DRC 对照。附件中的硬件设计衍生部分沿用 CC BY-SA 4.0。第三方来源依上游 NOTICE 的分项说明。[上游设计](https://github.com/vdbxio/key-gle/tree/a84da78465f0fc2ee06b5334a71222cd4f0e09b6/hardware) · [LICENSE](https://github.com/vdbxio/key-gle/blob/a84da78465f0fc2ee06b5334a71222cd4f0e09b6/LICENSE) · [NOTICE](https://github.com/vdbxio/key-gle/blob/a84da78465f0fc2ee06b5334a71222cd4f0e09b6/NOTICE.md) · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)

提交页面可使用仓库地址、带话题的 4 分 42 秒中文演示、0.6.1 安装包的三个 Codex 案例、0.6.0 安装包上的三个 Claude 案例、555 练习的工程／仿真结果及上面的来源说明。独立工程师评分、新用户 Windows 复现、打样后的充电电流与温升实测分别依赖外部评阅、独立环境和实物仪器。本人立项、宣传授权、获批目标及权重、提交回执和审核结论以活动账号为准。未取得获批原文时，不能从工程三例推导官方完成率。[填报草案与官方入口](contest-entry.md) · [视频和章节](demo/README.md) · [555 练习](../tests/cases/555-breather/README.md)
