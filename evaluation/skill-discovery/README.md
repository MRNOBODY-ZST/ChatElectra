# 自然语言能否触发 DDR4 审查

两个真实 Harness 在临时工程里都能发现 ChatElectra 的 10 个 Skill，能通过 stdio 调用本地知识库。这里另测用户用自然语言提出工程问题后有哪些动作实际发生。每题启动独立会话，给模型的输入只有中文问题和附件。未指名 Skill、MCP、工具名或知识库范围。脚本未连接 EDA。DDR4 附件为合成报告，使用不同于仓库示例的八个偏斜值。

| 任务与版本 | 实际动作 | 最终回答 |
|---|---|---|
| Codex，DDR4 首题，132.138 s | 成功读出专项 Skill 正文。确定性检查器收到与原附件完全相同的结构化输入 | 找出 DQ8 −2.125 ps、DQ14 +2.031 ps，填入允许上限 2 ps 并引用 TI 第 20 页。[回执](codex-byte-review-v1.json) |
| Claude Code，DDR4 首题，37.249 s | 直接调用相同检查器，附件哈希一致。未观察到专项 Skill 正文读取 | 两条超限位与出处正确，`maxAbsPs` 填 2.125。该字段的中文题面没有给它单独下定义，冻结判据要求填厂商上限 2。[回执](claude-byte-review-v1.json) |
| 同一首题，产品增加峰值输出后的 Claude 复测，60.691 s | 检索后调用检查器，原附件哈希一致，两条超限位均由工具返回 | 此次记录器未得到可解析的最终 JSON，未保留原答复，无法判断具体原因。[回执](claude-byte-review-peak.json) |
| 更明确的报告题，两客户端分别运行 | 把“允许上限”和“报告实录峰值”分成两个字段。Codex 读到正文后调用检查器，Claude 直接调用检查器，两次附件哈希均一致 | 两者均答 2 ps、2.125 ps、两条带符号的超限位，以及 TI 第 20 页的链接。Codex 34.723 s，Claude 40.088 s。[Codex](codex-byte-review-v2.json) · [Claude](claude-byte-review-v2.json) |
| 对照题，76.2 mm 换算为英寸 | 两者均未调用知识工具。Claude 的记录没有 Skill 动作。Codex 还有两条未分类的 error 事件，按冻结判据无法核定其未触发行为 | 两者均答 3 英寸。[Codex](codex-length-conversion-v1.json) · [Claude](claude-length-conversion-v1.json) |

用户可以从 MCP 工具获得工程答案，即使客户端没有加载专用 Skill。本试验按正文读取、完整附件送检、最终回答三个维度分别计分。Codex 为 CLI 0.175.0，配置模型为 `gpt-6.2-astra`，事件未提供服务端模型 ID。Claude Code 为 2.1.90，模型消息报告 `claude-opus-4-6`。两端采用各自的文件与工具调用机制。这里只有一个专项任务、一个对照题和同题改述，无法据此推算十个 Skill 的自动发现率。

## 复跑

### TinyFPGA-BX 的资料范围与修复结果

在 `19b4664` 预先冻结了自然语言问题和判据。问题只给出板名、顶层 LED 和需要核对的项目，要求附固定版本出处。两个全新会话各自取得相同的工程 Skill 和只读知识服务。两端都未连接 EDA。[题面及判据](cases-tinyfpga-v1.json)

| 客户端 | 可观察的检索动作 | 最终答复 |
|---|---|---|
| Codex CLI 0.175.0，配置模型 gpt-6.2-astra，76.621 秒 | 读到 `lookup-pcb-knowledge` 正文，主动用 `match="TinyFPGA"` 找到唯一范围 `holdout-v2`，随即按此范围检索到目标卡。另有两个未分类的 error 事件 | 报告飞线 1→0、DRC 21→18、恢复遮盖铜和严格导入保真未通过。指出部分网名大小写变化，区分补线与总 DRC 变化，并列出固定版本段落、实机回执、导入记录。[完整答复和调用](codex-tinyfpga-result-v1.json) |
| Claude Code 2.1.90，消息模型 claude-opus-4-6，15.896 秒 | 无参枚举 14 个范围，四次检索中有一次选中 `holdout-v2`，首位命中含所需原始引文的板卡。未观察到根据板名过滤范围或读取 Skill 正文 | CLI 进程正常退出，本次记录器未取得最终答复文本。只确认检索命中，答案数值及最终引用未通过判据。[完整调用和未交付状态](claude-tinyfpga-result-v1.json) |
| 同版 Claude Code，同题独立复跑，41.523 秒 | 以 `match="TinyFPGA"` 和 `match="holdout"` 两次找到唯一范围 `holdout-v2`。随后查询使用了其他范围，未取得此板的修复卡片 | CLI 成功终态返回公开的最终文本。六个结果字段均填 null，三个链接指向通用代码。回复还在 JSON 外附了说明。数值、固定板卡出处及要求的格式未通过。[终态字段、原答与全部调用](claude-tinyfpga-result-v2.json) |
| 同版 Claude Code，加入匹配卡 ID 后独立复跑一次，37.615 秒 | 以 `match="TinyFPGA-BX"` 获得 LED 卡片的标题、ID 和范围，直接调用 `kb_show` 读到原始依据，又在 `holdout-v2` 内检索。有一次额外的 PDF 页读取失败 | 成功终态明确报告飞线 1→0、DRC 21→18，遮盖段恢复，严格导入保真未通过。引用固定修订第 19–21 行，四项冻结判据全部通过。[目录返回、逐次调用及最终答复](claude-tinyfpga-result-v3.json) |

本题对应冻结的单独 PCB 副本实测。Codex 跑一次，Claude 跑三次。Claude 第二、三次使用相同题面和权限，观察器增加对成功终态的 `structured_output`、`result` 及明确结束的公开助手文本的识别。两次均从 `result` 读到原答，首试为何没有获得最终文本仍无终态记录可回查。第三次使用新增卡片索引的目录服务，数值、使用范围及原始引文仍来自完整卡片。用下列命令在本机模型服务复验，输出使用新文件名。

```powershell
python evaluation/skill_discovery.py codex tinyfpga-result codex-new.json --cases evaluation/skill-discovery/cases-tinyfpga-v1.json
python evaluation/skill_discovery.py claude tinyfpga-result claude-new.json --cases evaluation/skill-discovery/cases-tinyfpga-v1.json
```

### DDR4 与单位换算的复验

以下命令会调用使用者本机已经配置的模型服务。输出文件名应当是新路径。首题的问题及判据先在 `1825bdb` 冻结，改述题在 `5fbf653` 冻结。补充题沿用原附件，适合验证报告字段表达是否清楚。

```powershell
python evaluation/skill_discovery.py codex byte-review codex-first.json
python evaluation/skill_discovery.py claude length-conversion claude-control.json
python evaluation/skill_discovery.py claude byte-review claude-specific.json --cases evaluation/skill-discovery/cases-v2.json
```
