# L0 与 L1 的 PCB 实跑结果

点击版本查看设计说明和检查记录。工程文件可在嘉立创 EDA 专业版打开，原理图和 PCB 分别导出。

|版本|主要变化|PCB|原理图|预览|
|---|---|---|---|---|
|[L0 Run01](L0-RGB-Run01/README.md)|三键混色，顶层完成布线，零过孔|[PCB](L0-RGB-Run01/L0-RGB-Run01-PCB.epro)|[原题](../L0/L0.epro)|[整板](L0-RGB-Run01/L0.png)|
|[L1 Run01](L1-Heart-Run01/README.md)|30 颗灯沿心形排列，补齐 ATtiny85 控制电路|[PCB](L1-Heart-Run01/L1-Heart-Run01-PCB.epro)|[SCH](L1-Heart-Run01/L1-Heart-Run01-SCH.epro)|[整板](L1-Heart-Run01/PCB.png)|
|[L1 Run02](L1-Heart-Run02/README.md)|调整去耦方向，按键与上拉电阻的信号焊盘中心距从 35.04 mm 缩到 2.40 mm|[PCB](L1-Heart-Run02/L1-Heart-Run02-PCB.epro)|[SCH](L1-Heart-Run02/L1-Heart-Run02-SCH.epro)|[控制区](L1-Heart-Run02/Control.png)|
|[L1 Run03](L1-Heart-Run03/README.md)|保持第二版布局，最长斜段从 12.75 mm 缩到 1.98 mm|[PCB](L1-Heart-Run03/L1-Heart-Run03-PCB.epro)|[SCH](L1-Heart-Run03/L1-Heart-Run03-SCH.epro)|[控制区](L1-Heart-Run03/Control.png)|

四版保存时均为 0 条飞线、0 项 PCB DRC 违规。每版目录中的 `check.json` 记录焊盘、网络和检查结果。L1 的后两版包含人工评审反馈。各版均未做实物测试。
