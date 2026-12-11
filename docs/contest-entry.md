# 赛事立项与作品提交

2026 年 12 月 10 日核对。活动开放报名立项及作品提交的区间为 **2026 年 12 月 3 日至 2027 年 2 月 12 日**。参赛者须用本人嘉立创账号报名，限一个项目、一个赛道。官方页面根据账号审核状态切换按钮，未登录页面显示“报名立项”。本文件记录可准备的材料和本人操作入口，账号进度以站点显示为准。[官方活动页](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)

截至 2026 年 12 月 11 日，参赛者确认尚未立项。下方项目名称、赛道和目标简述可用于首次填报。本人提交并取得主办方批准的目标原文后，在作品提交表中逐项核算完成率。

## 报名前的 CLI 练习

页面的“参赛流程 → 测试 CLI”要求手动安装并打开最新版嘉立创 EDA 专业版，然后把练习提示词发送给自己的 Agent，安装使用嘉立创 EDA CLI Skill，做一块锂电池供电、可通过 Type-C 充电的 555 呼吸灯板。公开要求止于上述功能，电池规格、充电电流、接口板尺寸、呼吸周期、实物打样和练习文件上传栏均未在该步骤列出。练习的 EDA 工程、验证记录和电气假设适合保留给本人复查。官方活动页面列出的教程示例视频是主办方的演示。[已完成的本地练习与可重建工程](../tests/cases/555-breather/README.md) · [专业版下载](https://lceda.cn/page/download) · [主办方指定 CLI Skill](https://github.com/easyeda/easyeda-cli-skill) · [练习提示词](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)

前置工程已在嘉立创专业版 4.1.128 上用官方 CLI Skill 建立并重开。23 件、17 网、64 个编号引脚，严格 ERC 与全板 DRC 均为零。3.7 V 下 SPICE 模型给出约 3.39 秒的呼吸周期。报名前请核对官方当前客户端版本。充电、电流与温升的实物记录仍待打样。[练习源文件、波形及验收](../tests/cases/555-breather/README.md)

## 本人立项

1. 登录本人嘉立创账号，从活动首页进入“报名立项”。本地工程与 GitHub 的开发记录可以用于准备填报材料。站点返回“报名立项申请已提交”后仍需等待人工审核。
2. 在活动页面填写真实姓名、联系电话，选择 **AI Agent 赛道（Agent / Skill / Workflow）**。把个人信息留在官方表单中。
3. 项目名称可填 **ChatElectra**。该字段由页面限制为最多 20 个字符。目标简述可按下文核对并修改。AI Agent 赛道至少填一家计划接入的模型厂商，按现有实测可填 **OpenAI、Anthropic**。
4. 本人阅读并决定是否勾选《参赛规则》与《参赛须知》。其中包含主办方免费使用项目图片、视频和相关材料进行赛事宣传、成果展示及案例推广的授权。提交后查阅人工审核结果，若需补充则在同一报名下更新材料。[活动与规则](https://oshwhub.com/activities/ai-hardware-tool-ecosystem) · [隐私政策](https://lceda.cn/page/privacy)

**项目目标简述草案**

面向已有 PCB 设计的硬件工程师，在 Codex 或 Claude Code 中使用嘉立创专业版官方 CLI/MCP 与 ChatElectra 插件读取工程、预览布局及局部改线，在工程副本执行并保存。核心验收覆盖三个样例。A 在两层 MCU 板整理八只串阻并连通十六个预登记信号网。B 在 44 件四层接口板上，将 J2 和两只串阻按两个不同要求改位，替换四网旧铜。两份副本均核对 88 个端点、43 网连通、锁定参考线和 L2 地铜。C 在两层锁铜封堵时给出边界与对象证据，恢复并核验基线。保存重开后逐项检查实际铜连通、全板 DRC 与保护对象。提供可查询并带出处的工程知识卡、中文使用说明、源代码和模型实测记录。

以上目标对应完整 A、44 件 B 和 C。四器件 B 夹具用于中文视频中的局部操作回放。[项目计划](ChatElectra_Project_Plan.md) · [A](../tests/cases/mcu-2l/README.md) · [44 件 B](../tests/cases/eco-4l/bank/README.md) · [C](../tests/cases/blocked-channel/README.md)

## 立项审核通过后提交作品

| 作品表单字段 | 可准备的内容 |
|---|---|
| 项目名称、赛道 | 核对审核通过的项目和赛道。作品表单显示赛道。 |
| GitHub 公开仓库地址 | 填写根地址 https://github.com/MRNOBODY-ZST/ChatElectra 。项目内保留真实开发历史、中文 README、目标验收表和至少三个可运行测试。 |
| 项目演示视频 | 可在评审期间持续公开访问的作品视频 URL，平台不限。使用下方视频介绍页可预览或下载，并在实际发布话题或简介完整保留赛事话题。提交前从退出登录的浏览器检查播放。 |
| 立项目标完成情况简述 | 对本人获批目标逐项填写通过、部分完成和待验部分，附相应板、冻结输入、实测记录、限制。活动说明在提交阶段核验核心目标与加权完成度是否达到 80%。模型、宿主求解器与专用案例控制器的分工，以及系统库、旧插件和评测板的授权来源，可逐项参照[工程与素材核对表](contest-evidence.md)。 |
| 已验证的模型厂商 | OpenAI 的 Codex 在 0.6.1 的冻结宿主测试修订 `08f1ed2` 跑完了 A/B/C。0.6.0 的资格结果也有独立归档。Anthropic 的 Claude Code 在开发主线使用同一 0.6.0 安装包，也分别完成 A 的串阻布局选择、B 的两个方向改位与局部换线、C 的闭环停止和恢复。模型回报为 claude-opus-4-6。B 的开发失败试次均列在案例目录。C 的通过条件采用闭环核验工具，较早单凭原始观测的四次完整通过 0/4。提交时按本人获批目标注明工具条件和每次结果。[0.6.1 的 Codex 三例](evidence/qualification-v061.md) · [0.6.0 历史三例](evidence/qualification-v060.json) · [Claude A](../evaluation/claude-mcu/540eb29-1e8057ab/README.md) · [Claude B](../tests/cases/eco-4l/bank/claude/README.md) · [Claude C](../evaluation/claude-enclosure-v060/README.md) · [C 的原始四次试验](../tests/cases/blocked-channel/claude/runs.json) |
| 参赛话题确认 | 本人核对仓库根 README 与视频发布信息均完整包含 **#嘉立创EDA AI生态热身赛**，再在作品表单勾选确认。 |

视频发布介绍、操作时间轴与字幕已放在仓库。直接下载地址可用来托管媒体；正式填写时选择评委能够打开、看到话题并播放的发布页。报名和作品提交均需在官方活动页面操作，按页面回执保存时间和审核状态。[视频发布介绍](demo/README.md) · [模型实测](../tests/cases/mcu-2l/model-run.json) · [作品提交入口](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)
