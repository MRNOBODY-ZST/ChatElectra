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

以下命令会调用使用者本机已经配置的模型服务。输出文件名应当是新路径。首题的问题及判据先在 `1825bdb` 冻结，改述题在 `5fbf653` 冻结。补充题沿用原附件，适合验证报告字段表达是否清楚。

```powershell
python evaluation/skill_discovery.py codex byte-review codex-first.json
python evaluation/skill_discovery.py claude length-conversion claude-control.json
python evaluation/skill_discovery.py claude byte-review claude-specific.json --cases evaluation/skill-discovery/cases-v2.json
```
