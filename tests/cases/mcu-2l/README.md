# A · 两层 ATmega328P 低速接口板

自制 PCB 用 3.3 V 稳压输入和 MCU 内部 RC 时钟，留出 AVR ISP 接口。U1 为 ATMEGA328P-AU，32 引脚 TQFP。8 个双针接口各引出一根信号和地，覆盖 UART RX/TX、两路 ADC 输入及四路 GPIO。每路串接一只 33 Ω 电阻。J9 为稳压电源输入，J10 的 1–6 脚依次为 MISO、VCC、SCK、MOSI、RESET、GND。RESET 有 10 kΩ 上拉。C1–C4 为 100 nF，C5 为输入端 10 µF，AVCC 接 VCC，AREF 仅通过 C4 旁路到地。连接外部 ADC 信号时需满足 MCU 的电气额定值。板上共 25 个器件、4 个 2.5 mm 非金属化固定孔，板框为 1800 × 1600 mil。[布板输入](board.json)

## 元件及引脚来源

MCU 采用芯片资料图 1-1 的 **32 TQFP Top View**。数据手册镜像文件的 SHA-256 为 `29fd4feb39bbbb559e38affe8174f99e9c0827cb2b2b002a5975065301f65d0d`。引脚映射保存在输入的 `channels`、`mcuSupportPins` 与 `intentionallyUnusedPins`。8 个信号各分为 MCU 至串阻、串阻至接口两条目标网，共 16 条。编译输入时由 EDA 在自己的系统库按 MPN 和 LCSC 编码双重比对，实例化后逐位号、逐焊盘读取。仓库记录型号、输入规格和自己的构建程序，运行时使用该用户有权访问的库。[Microchip 产品页](https://www.microchip.com/en-us/product/ATmega328P) · [Atmel 原厂数据手册镜像，第 2 页图 1-1](https://cdn-shop.adafruit.com/datasheets/ATMEGA328P.pdf#page=2)

## 生成源板

需要安装嘉立创专业版，终端可运行 `lceda-pro`，系统器件库可查询。命令在指定新目录创建并保存文件夹工程。打开输出的 `.eprj3` 后双击其 PCB。生成器为该工程建立独立隐藏会话，放置 25 个器件并分配各脚网络，在两层上连接支持网络，锁定其铜与连接器、MCU、去耦件。R1–R8 在输入状态留出整理空间。导出目录同时包含 BOM 和输入验收摘要。

```powershell
npm --prefix extension ci
npm --prefix extension run build
node extension/scripts/mcu-2l.mjs --export ./mcu-input
```

每次生成新的工程、PCB 和图元 UUID。支持网络的几何冻结在输入中，由最初自制方案的原生布线结果提取，共 101 根线段和 4 个过孔。生成器用宿主 SDK 重建并锁定这些记录，再重开源板核对飞线。该夹具检验现有 PCB 的局部改版；随原生工程生成的空原理图页只用于宿主的工程层次。实物供电、ADC 噪声、信号完整性、固件和生产测试另需验证。[冻结的支持铜](protected-copper.json) · [位号与 BOM](bom.csv)

## 改版、独立回验与制造文件

在上一步生成的专用评测工程运行以下命令。程序在该工程新增候选 PCB 副本，源 PCB 始终可单独打开。可写清单限 R1–R8 和 16 条预登记目标网。R.1 应朝向 MCU，R.2 朝向外部接口，两焊盘对齐所分配的水平方向。程序在源板上预览串阻移位，按固定顺序比较不同横向偏移候选的全板 DRC，取首个符合间距要求的方案。在其另一个副本上启动原生求解、保存、重新打开，并核对目标网铜接触图和允许变更以外的设计记录。输出目录须为新目录。

```powershell
node extension/scripts/mcu-2l-check.mjs --input ./mcu-input/case-input.json --out ./mcu-result
```

2026-12-10 在 LCEDA Pro 4.1.128 实机运行时，固定串阻列的横向偏移 0、+45、−45 mil 分别出现 1、2、0 项布局阶段的间距冲突。最终移动并旋转 8 个串阻。重开后的两层 PCB 飞线 16 → 0，全板详细 DRC 33 → 0。独立读取 16 个目标网的实际焊盘、同层铜线宽和跨层过孔，按铜表面接触建图，每个网两端与该网所有铜均在同一连通分量。目标铜共 47 段，6234.48 mil，新增过孔为 0。非目标铜、孔位、固定器件及源板核验通过。[实机报告](run.json) · [布局前](before.png) · [保存重开后](after.png)

本地结果目录还含原生导出的 `gerber.zip`、`pick-and-place.csv` 和 `eda-bom.csv`。本次归档记录了文件大小、SHA-256 与 Gerber 的 15 个成员，包含上下铜、板框、金属化通孔和非金属化通孔钻孔文件。宿主 BOM 与贴片表分别核对全部 25 个位号。交付给板厂前仍须按所选工艺复核叠层、用料和装配面。

### 从终板制造图复算全部网络

两次 Claude Code 改版留下了不同的最终铜形和独立导出的制造 ZIP。两份文件各有 84 个器件引脚。按顶、底层实际铜和钻孔形成的导体分组，71 个已归网引脚分别连入预定的 23 个网络，其中包括全部 7 个支撑网。另 13 个未使用的 MCU 引脚各自独立。在两个数值包络中均得到相同的 36 个分量，未见异网合并、应连网分裂或无端子铜岛。[第一次运行的逐网分组](../../../evaluation/claude-mcu/20261211-81580d73/fabrication-connectivity.json) · [第二次运行的逐网分组](../../../evaluation/claude-mcu/540eb29-1e8057ab/fabrication-connectivity.json)

复算器读取 Gerber 圆笔线与实际闪孔焊盘形状，减去 28 个 PTH 和 4 个 NPTH，保守核对贯通孔周围两面至少 0.01 mm 的设计铜环后连接两面。另将 4 条过孔专用钻带记录与主钻带去重。终板飞针表的 108 行对应 84 个独立引脚。每个引脚都与源板 SDK 焊盘、实际器件移动和终板贴装位姿单独配准，最大单轴差 0.0012192 mm。飞针表将 6 个 MCU 信号改成了自动网名，可按相同的引脚集合追溯原名，例如第二次运行的 `NET_2` 对应 `UART_RX_MCU` 的 R2.1 与 U1.30。另 13 个自动网名是各自未用的单脚。

从仓库根目录运行以下命令，可在独立 Python 环境复算其中一份归档。把运行目录改为 `20261211-81580d73` 可复算另一份。本检查覆盖这块双层无铣槽矩形板的名义制造几何。实物蚀刻、孔壁镀层和电气性能需另行量测。

```powershell
python -m pip install gerbonara==1.5.0 shapely==2.1.2
$case = 'evaluation/claude-mcu/540eb29-1e8057ab'
python evaluation/mcu_plot_connectivity.py $case --verify "$case/fabrication-connectivity.json"
python -m unittest discover -s evaluation -p test_mcu_plot_connectivity_faults.py
```

反例直接改动临时制造文件。在 J1.1 与 J1.2 间加铜会暴露 UART_TX_IO 对地短路，移除 J1.1 首段会把两端分开。两次都保留原飞针表。其他反例覆盖主孔漏钻、过孔专档漏项、两个引脚复用一个孔和 GND/VCC 网名互换。[六项失败注入](../../../evaluation/test_mcu_plot_connectivity_faults.py)

0.6.1 的 Codex 资格运行也独立复算了终板制造图。84 个引脚归入同样的 23 个设计网络与 13 个独立未用脚，孤立铜块 0 个，28 个 PTH、4 个 NPTH 和 4 个重复列在过孔专档的孔均已核对。源板焊盘经终板位姿变换后，与飞针表中心的最大单轴偏差为 0.0012192 mm。解压本版实机证据 ZIP 后，可在仓库根目录运行下列命令。公开清单固定了本次用到的五个输入文件的字节摘要。[本次完整分组](../../../docs/evidence/mcu-fabrication-v061.json) · [五个输入文件的 SHA-256](../../../docs/evidence/mcu-fabrication-v061-inputs.json)

```powershell
$evidence = Read-Host '请输入已解压的 0.6.1 实机证据根目录'
$case = Join-Path $evidence 'runs/a368e618a77b4f53bf22a948434f92c6'
python evaluation/mcu_plot_connectivity.py $case --hashes docs/evidence/mcu-fabrication-v061-inputs.json --verify docs/evidence/mcu-fabrication-v061.json
```

### 同一输入上的基线

运行 `node extension/scripts/mcu-2l-baselines.mjs --input ./mcu-input/case-input.json --report ./mcu-baselines.json`。两次运行均另建 PCB 副本。原布局直接交给原生引擎，16 网连通、零 DRC、目标线长 6789.24 mil，8 个串阻仍在原位。另一对照按固定目标列移动 8 个串阻，出现 1 项焊盘与保护铜间距违规，遂停在布局副本。上面的有界搜索经过两个失败位置后，找到符合约束的第三个位置。这三种运行给出这一个自制设计上的结果；候选决策由本地代码完成。[原生与固定列对照](baselines.json)

### 实际模型选择布局候选

`mcu-2l-check.mjs` 的 `--model` 选项需要 Python 3.11+、已配置模型的 Codex CLI。助手读取 `place-interface-group` Skill、原始串阻位置、剩余可选偏移及前一次实体副本的 DRC 明细。每次模型输出一个候选偏移。控制器验证动作在许可列表中，然后用官方 MCP 执行位姿预览、副本写入、检查和后续布线。评测使用本项目的自制板，模型调用记录仅留本轮观测、数值动作、模型配置、时间和用量计数。

同一冻结板的实测中，Codex 配置的 `gpt-6.2-astra` 先选择名义列位 0 mil，真实 DRC 检出一项焊盘与铜线的间距违规。模型看到位置及对象后选择 −45 mil；移动八个串阻后该项消失，16 网布通，最终整板零 DRC。模型共选两次，比按固定顺序尝试的三次少一次。自首次候选选择至完成回验及导出约 68.7 秒，两次模型调用分别为 24.8 秒和 16.9 秒。相同任务只有这一份模型运行，统计泛化仍待独立板型和重复试验。[含逐步观测、决策、回读与用量的实测记录](model-run.json)

### 从同一源板生成观感评阅候选

既有确定性与模型两份报告使用了相同的 −45 mil 列位，连最终截图的 SHA-256 也相同。原生 R0 的 8 只串阻仍在原位置，0 mil 固定列在落铜前已有间距错误。需要两种满足同一任务条件的布局时，可从同一份新建原生工程分别验证 −45 和 −80 mil 两个列位。两组都维持各通道的 y 坐标和串阻朝向，左、右列的 x 分别为 465 / 1245 mil 和 430 / 1210 mil。

```powershell
node extension/scripts/mcu-2l-pair.mjs --out ./mcu-layout-pair
```

命令分别保存重开的 25 件零违规板、16 个目标网的铜连通图、保护记录校验、装配与制造复核、同视窗 PNG。只有两种位姿都通过、源板 ID 和规范化设计哈希一致、截图尺寸一致且内容不同时，输出根目录才会出现 `pair.json`。原生工程位于 `project/`，`reference/` 和 `alternate/` 各自保留完整报告与制造文件。评阅前由组织者另行对图片盲码。

本次配对从源板 `d711c2fb90fe279d` 出发。重开后两份布局均有 43 段目标铜、零新增过孔、16 条目标网铜连通、全板零飞线与零 DRC。按每段中心线的欧氏长度求和，−45 mil 的结果为 6074.26 mil，−80 mil 的结果为 6045.77 mil，相差 28.49 mil。两份结果的源板截图哈希相同，装配核对均覆盖全部 25 个器件及 4 个非金属化安装孔。这次只比较此板的两个固定列位，未测信号质量或实际板卡。[配对数据](layout-pair/pair.json) · [−45 mil 完整报告](layout-pair/reference/report.json) · [−80 mil 完整报告](layout-pair/alternate/report.json)

| 源板 | −45 mil 列位 | −80 mil 列位 |
| --- | --- | --- |
| [原始画布](layout-pair/source.png) | [重开后的画布](layout-pair/reference/after.png) | [重开后的画布](layout-pair/alternate/after.png) |

三图均为宿主实际返回的 737 × 608 PNG，使用相同的整板观察范围。另将原生工程复制到临时目录，用独立会话核对源板及两份终板的位姿、铜、飞线和 DRC；请求三份 1800 × 1600 制造图时，本机 4.1.128 会话未提供类型声明中标为 alpha 的 `getPngFile`，报告逐板记录了 `unsupported`。可以用下列命令在其他版本复测。[独立重开与制造图能力记录](layout-pair/review-images.json)

```powershell
node extension/scripts/mcu-2l-review-images.mjs --from ./mcu-layout-pair --out ./mcu-review-images
```

### G5 进度与预算

运行 `python companion/chatelectra.py run mcu-2l --model` 时，验收程序在本次运行目录的 `output/progress.jsonl` 逐阶段落盘，也写入 stderr 日志。宿主就绪、首次确认板身份和统计数、源板检查、模型决策、每个布局副本的 DRC、路由和重开回验均带单调时钟时间。原生路由轮询预算 120 秒，到期若仍在求解会请求取消并保留回执。

0.5.0 在 Windows、Ryzen 9 9950X 上的一次新工程实测中，启动独立会话、激活、重开源板用了 12.741 秒。会话准备好之后，首条包含板身份、25 件器件和 23 网的进度在 0.166 秒返回。从就绪至重开布通副本并完成 DRC 为 95.988 秒，其中原生路由派发到终态观察共 5.494 秒。含启动、制造导出和源板复核总计 113.593 秒。两次模型调用耗时和 token 分项可查，实际账户费用未从账单核对。数据为一次运行。[完整阶段记录](../../../docs/evidence/mcu-model-timing.json)

### 制造导出逐位复核

当前生成器会在最终布线 PCB 重开后额外输出 `assembly-board.json`。以生成工程的单件 BOM 作为独立预期，与宿主 BOM、贴片表逐位匹配料号、封装、原生参考坐标、角度和贴片面。两层公制铜层及板框 Gerber 检查格式和实际绘制记录，NPTH 圆孔与板上孔心、直径匹配。一次实机输出逐位匹配 25 个器件，4 个 2.5 mm 非金属化安装孔通过。该检查只核验制造文件的一致性；板厂工艺、贴片机角度校准和实物性能需外部验证。[制造回执](../../../docs/evidence/mcu-manufacturing.json) · [复核 Skill](../../../.agents/skills/review-manufacturing-outputs/SKILL.md)
