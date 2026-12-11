# 四层低速数字控制转接板

这份可重建工程用于测试已布线板的局部 ECO。工程师把控制器线束接到各组 DUT 端，台架接到 RACK 端，每一路有独立的 330 Ω 串阻，供低速数字调试和限流。20 条信号分成控制台、启动、PWM、编码器、指示灯、操作键、使能/故障、限位、地址绑带、触发/应答十组。板上另有一对两线直通参考接口和两只共地接头。330 Ω 的边沿与负载能力取决于外接设备。本例评估 PCB 几何与连接，电气时间常数、驱动能力、特性阻抗和实物性能尚待单独测量。

## 重建和查看

在仓库根目录运行下列命令。需要本机 LCEDA Pro CLI 可用、已构建项目插件、可访问带两种指定元件的系统库。生成器创建新的目录式工程和独立 headless 会话。加 `--source` 只生成并检查源板。运行后可用 LCEDA Pro 打开目录中的 `.eprj3`。

```powershell
node extension/scripts/eco-4l-bank.mjs --export ./control-breakout
```

- J1–J24 为 TSM-102-01-L-SV 双脚接头，R1–R20 为 0603WAF3300T5E。先在 SCH 中使用原生符号和正交导线建立电路，再在空 PCB 上执行官方 `pcb_Document.importChanges(schematicUuid,true)`，随后放置导入得到的封装、生成铜和丝印。
- 导入后保存、关闭重新打开，比较两侧原生网表的 44 个器件 UID、位号、制造商料号、封装名以及 88 个脚号和网络。宿主 4.1.128 的 JLCEDA 网表将器件和引脚分别放在 `components[uniqueId]` 和 `pinInfoMap[pinNumber]`。打开多块板时接口可能返回多份网表，此样板验证这些表具有完全相同的器件与端点签名，同时从活动 PCB 的物理对象逐脚读回。
- 源板铜层为 1、15、16、2。L2 连续实心地铜经 4 个受保护地过孔接至四个地脚。顶层两条有端子、已配对、已锁定的 REF_P/N 线构成手工参考对。确认 42 个双端网各为单链，43 网全零飞线，原理图严格 DRC 与全 PCB DRC 都通过。
- 两轮均从同一基线移动 J2、R1、R2，J1 固定。位移分别为 `(+40,+110)` 和 `(+40,−110)` mil。布局副本保存后出现断连和 DRC 错误，保留每条明细。每份最终副本仅替换 UART 的四条旧线，新建八个顶层线段。保存重开后核验四网单链、43 网零飞线、零 PCB DRC、保护记录精确不变，重新检查 88 个端点与源原理图一致。默认对照的候选路径由双通道接口的几何规则确定。

[电路与输入规格](contract.json) · [原理图逐脚回读](schematic-readback.json) · [默定位移的宿主报告](bank-report.json) · [默定位移的重开报告](reopen-report.json)

## 用中文改变台架条件

Claude Code 的同板双方向试验使用同一工作台读取与宿主验收路径。两次均通过结构化终答提供绝对位姿和网络清单，重开三块板验证连接、DRC 与四个 GND 焊盘的实际铜路。[Claude 双方向实机回执与离线复核](claude/README.md)

需要已登录并能调用模型的 Codex CLI。在仓库根目录运行第一条命令，复制返回的运行 ID 替换第二条中的占位符。本机运行记录和原生工程位于 `%LOCALAPPDATA%\ChatElectra\runs\<运行ID>`。第一条命令会创建并关闭生成会话，再从独立目录重开工程。第二条离线核对这次运行归档的工程、报告、图像及验收字段。

```powershell
python companion/chatelectra.py run eco-4l-bank --model
python companion/chatelectra.py verify <运行ID>
```

直接运行前面的 Node 生成命令后，也可以自行新建一份原生工程进行同样的重开实测。请提供尚未创建的目标目录。

```powershell
node extension/scripts/eco-4l-bank-reopen.mjs --from ./control-breakout --to ./control-breakout-reopened
```

实测使用 LCEDA Pro 4.1.128、ChatElectra 0.5.0、Codex CLI 0.175.0（配置模型 `gpt-6.2-astra`）。两次决策分别启动独立的 Codex，会话都从源板 `d7876b5eced0092e` 读取 J1、J2、R1、R2 的真实位置、焊盘网与原生 ID。固定 DUT 端 J1，保留旋转，PCB 坐标向右为正 X，向上为正 Y。模型给出绝对位姿和四个受影响网名，控制器用这些结果生成局部线段并在副本执行。报告中保留了完整中文指令、工具回读和模型答案。[两次模型决策与宿主回执](model/bank-report.json)

| 台架条件 | 重开后 J2 / R1 / R2 的 (X,Y)，mil | 改位后 → 换线后 DRC 项数 | 模型决策用时 | 最终 PCB UUID |
| --- | --- | --- | ---: | --- |
| 出口移到北面。RACK 端及串阻向右 40、向上 110 mil | (1200,490) / (730,440) / (730,540) | 13 → 0 | 38.947 s | `adb7a3f363f1aeea` |
| 改用南面出口。从同一原始板向右 40、向下 110 mil | (1200,270) / (730,220) / (730,320) | 12 → 0 | 33.494 s | `3f85ad91ac214e11` |

源板 J2、R1、R2 分别位于 (1160,380)、(690,330)、(690,430) mil，角度为 90°、0°、0°。两个结果各移除 4 条 UART 旧线，写入 8 个顶层线段，新增过孔 0 个。独立会话重新打开源板和两份最终板，逐一核对每板的 44 个器件、88 个焊盘、42 个双端网的单链、43 个网的零飞线和全板零 DRC。两份结果都保留 42 段非目标铜线、4 个地过孔和 1 块 L2 地铜。报告中的 5 个 PCB UUID 还包含两个保留改位后 DRC 的中间副本。[重开实测](model/reopen-report.json)

本机运行 `aa932db61ff2460bbcac1fbab62f3142` 的独立 `verify` 返回 `passed`，完整本地回执的 SHA-256 为 `217fcb4017bff278538fafe5da62f9e32682e6875660c949ef8314fb048b3e6d`。公开的模型报告省略临时编辑器会话 ID。以下原理图与截图取自前面的默定位移对照。

### 从发布包逐脚复核 GND

0.6.0 的证据 ZIP 内含 B 的原理图网表回读、源 PCB 和两份重开的改版 PCB。下载后在仓库根目录运行以下命令，路径替换为该 ZIP 的实际位置。

```powershell
python evaluation/check_bank_ground.py ./ChatElectra-0.6.0-native-evidence.zip --run-id 0d5cf99524dc40e9a10817ef5096f764
```

检查器按原理图器件 UID、位号和脚号找到 J23、J24 的四个地脚，从原生封装多边形还原旋转后的顶层焊盘，逐脚匹配线端、通孔过孔和同一个 L2 实心矩形。三块板上，每个焊盘的线端均在铜边以内 25 mil，沿 100 mil 顶层线接到孔径 16 mil、外径 36 mil 的过孔。四个完整铜环距地铜外边界最小余量为 264.5 mil。源板与两份改版板的四段线、四个过孔和地铜完整原生属性摘要相同。该核查覆盖本案例的设计铜形，实物孔壁金属化、电流承载和回流阻抗仍需量测。[逐脚几何与 PCB 摘要](../../../../docs/evidence/bank-ground-v060.json) · [下载原始工程证据](https://github.com/MRNOBODY-ZST/ChatElectra/releases/tag/v0.6.0)

![与 PCB 配套的原理图](schematic.png)

| 源板 | 向东北移动后 | 向东南移动后 |
| --- | --- | --- |
| ![源板](source-board.png) | ![东北副本](north-east.png) | ![东南副本](south-east.png) |

截图取自同一尺寸的官方 PCB 编辑器，左下角是 UART 接口组。本机 headless 渲染在申请局部视窗时仍保留整板画面，坐标和变更范围以宿主几何回读为准。四器件局部案例另外保留，记录原生求解器的未完成路径和手动构建 PCB 的旧网表错误。[局部回归案例](../README.md)
