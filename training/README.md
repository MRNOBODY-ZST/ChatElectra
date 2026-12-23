# 原理图与 PCB 训练交接

普通练习使用 `main` 上的[最新训练计划](../docs/PCB-Training-Plan.md#启动提示)和[选题库](../docs/PCB-Training-Sources.md)。已克隆完整仓库的 Agent 可直接使用仓库里的文件。正式盲测时，选题人另发匿名题面和允许的材料，执行者不读选题库或交接包里的参考答案。

## 给下一位 Agent

将下面这段交给能访问本仓库的新会话。

```text
请在 ChatElectra 仓库核对 origin/main 最新版本，保留本地未提交工作。阅读 AGENTS.md 和 docs/PCB-Training-Plan.md，执行其中的普通练习启动提示。先检查 training/runs/index.csv、活动题状态、交接记录和本批预算。有未完成题就从下一步续做。首次开始时，先按“练习脚本”复算 L3 Run04 和 Run05，再从选题库 OH-00 的单条 RGB 支路开始第一题。独立完成初稿并封存后再对照参考，记录差异、修订和下一步。默认只做一题，不上传设计、不下单。
```

交接包制作时已完成工具校准，两版 L3 的钻孔触盘数分别为 8 和 0。尚未启动第一轮新题。校准用例属于同一板族，不计入训练成绩。若曾在别处开始训练而本机缺记录，先按[存档和接续](../docs/PCB-Training-Plan.md#存档和接续)恢复已授权的进度，避免重复开题。

## 离线交接包

[下载 ZIP](PCB-Training-Kit-8f4c098.zip) · [SHA-256 校验文件](PCB-Training-Kit-8f4c098.zip.sha256)

这个快照取自提交 `8f4c098`，包含计划、选题库、Skill、复算工具和两套 L3 校准工程。解压到独立目录，先读 `ChatElectra-Training/START-HERE.md`。包中不含 EDA 客户端、插件安装包、登录凭据或个人训练进度。后续计划更新以 `main` 为准。

在 macOS 或 Linux 的仓库根目录校验下载内容。单独下载时，将 ZIP 和校验文件放在同一目录，跳过第一行。

```sh
cd training
shasum -a 256 -c PCB-Training-Kit-8f4c098.zip.sha256
```
