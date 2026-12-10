# A、B 工程独立观感评阅

## A · 两层 MCU 板

将 [A 的评阅表一](mcu-forms/reviewer-1.html) 和 [A 的评阅表二](mcu-forms/reviewer-2.html) 分别下载给两名工程师。每份表按独立盲码展示两块已保存重开的合格候选，折叠栏可查看初始板以定位 U1、接口和八根串阻。初始板有未布通的目标网，仅作为参照。两份表都附同范围的整板图与左侧 MCU 接口局部，评阅人可独立评估信号流、通道清晰度、装配位号并填写理由。当前尚无外部工程师回传。

两种摆位来自同一原生源板，串阻列相差 35 mil。两个结果各通过 16 条目标网的实际铜连通、全板 DRC 和保护对象检查。原始宿主 PNG 是 737 × 608 像素；当前客户端对三块板均未提供请求的高清制造截图。输入、两终板及对应视窗可由组织者复核。[原生图、位姿与哈希](../../tests/cases/mcu-2l/layout-pair/pair.json) · [独立重开和高清导图能力检查](../../tests/cases/mcu-2l/layout-pair/review-images.json) · [A 的解码表](mcu-forms/organizer-key.json)

收表后使用本页的 `collect.py`，将解码表路径换为 `evaluation/blind-review/mcu-forms/organizer-key.json`。如需为新评阅人重新编盲码，运行 `python evaluation/blind-review/make_kit.py --case mcu-2l ./new-mcu-forms`。

## B · 四层接口板

组织者分别将 [评阅表一](forms/reviewer-1.html) 和 [评阅表二](forms/reviewer-2.html) 的 HTML 文件下载后发给两位硬件工程师。评阅人各自用桌面浏览器打开收到的文件即可，填完点“下载本次评阅”。每人只收到一份表。GitHub 网页预览显示源码，需先下载原文件。当前仓库尚无独立评阅人回传的评分。

三张图取自同一 44 器件工程的初始设计和两份已保存重开的接口改版。表内附两列六行的工程意图示意、同一裁切范围的整板图与 UART 局部图。三项分数分别衡量信号流可追踪性、同组器件方向与通道清晰度、装配位号可读性，取值为 1–5 或“资料不足”。低分和“资料不足”均需写明观测理由。位号本身无法识别时，可指出具体图中位置。截图分辨率限制了装配文字评估，后续可用同条件的原生装配图另开一轮。

两份表使用不同的图像顺序及代号映射。组织者保留 [盲码对应表](forms/organizer-key.json)，在两份 JSON 全部收齐前不向评阅人披露映射，避免发送整个目录、仓库链接或试验成绩。若评阅人之前看过原图，须在表中申报。映射与原图已在公开仓库留档，适合未接触过本例的外部工程师独立评阅。

汇总时保留两份原始 JSON。按 `packet` 和评阅表对应的 K、M、T 解码，再逐图逐维并列两人的分数和定位理由。单人回传注明人数，同分保留并列，`null` 表示资料不足并单列。两份 ECO 的移动目标不同，比较结果描述这一工程在两个真实位置的可读性。当前材料无法区分不同布线算法的优劣。[冻结工程与意图](../../tests/cases/eco-4l/bank/contract.json) · [已保存板的原生验证](../../tests/cases/eco-4l/bank/reopen-report.json)

收到任意份数的真实回传后，可由组织者离线核对。省略回传路径时列出待收表单；仅收到一份时按实际人数并列各维数值与理由。程序验证 HTML 哈希及整套盲码、评分范围、低分或“资料不足”的理由，并拒绝重复表单或重复评阅人代号。输出记录原件 SHA-256 与事先看过图的申报。

```powershell
python evaluation/blind-review/collect.py evaluation/blind-review/forms/organizer-key.json ./review-one.json ./review-two.json
```

要给新一组评阅人生成不同盲码，在项目根目录运行以下命令。生成器需要 Python 3.11+ 和 Pillow，输入来自仓库内三张宿主 PNG。它用相同的像素矩形无插值裁切，剥离原文件名及图片元数据。输出目录须为新目录。

```powershell
python evaluation/blind-review/make_kit.py ./new-review-forms
```
