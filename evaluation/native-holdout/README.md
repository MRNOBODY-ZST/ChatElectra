# 独立原生 PCB 来源与单段遮盖试验预登记

本组在首次原生回开、布线或打分前登记，独立于此前两轮 EAGLE / KiCad 六板。当前步骤为公开来源和离线文件预检，样本数为一。源板保留在本机缓存，衍生工程只在单独试验目录生成。

## 固定输入与复验

Key-Gle 是 @clomads / vdbx.io 发布的 CH552P 三键宏键盘。硬件目录授权 CC BY-SA 4.0，分享改动的硬件文件时保留署名、标注改动并沿用相同许可。上游 NOTICE 记录 Stefan Wagner 的早期设计和第三方材料的单独声明。硬件说明将三个按键连至 GND 和 MCU GPIO，可供本轮普通低速信号筛选。[设计文件与打开说明](https://github.com/vdbxio/key-gle/blob/a84da78465f0fc2ee06b5334a71222cd4f0e09b6/hardware/README.md) · [LICENSE](https://github.com/vdbxio/key-gle/blob/a84da78465f0fc2ee06b5334a71222cd4f0e09b6/LICENSE) · [NOTICE](https://github.com/vdbxio/key-gle/blob/a84da78465f0fc2ee06b5334a71222cd4f0e09b6/NOTICE.md)

从仓库根目录运行这两条命令。第一次从固定提交取工程、许可证、NOTICE 与硬件说明，第二次从缓存重新计算并对照已提交的聚合结果。

```powershell
python evaluation/native_source_preflight.py --fetch --check
python evaluation/native_source_preflight.py --check
```

Windows 默认缓存为 `%LOCALAPPDATA%\ChatElectra\native-holdout\key-gle\a84da78465f0fc2ee06b5334a71222cd4f0e09b6`，可用 `--cache-dir` 指定其他目录。原生输入位于其下的 `hardware/ProDoc_Key Gle_2026-07-29.epro`。实际打开或导入时先从缓存复制到独立试验目录。上游推荐 EasyEDA Pro，源项目登记的编辑器版本是 2.2.47.7。后续在目标宿主记录导入或迁移方式、保存后的格式和原生回开结果。[冻结来源与文件哈希](key-gle.json)

预检核实外层文件、内层项目、PCB 与原理图页指纹，跟随 board → PCB、schematic → sheet 关系读取原生 PCB 1.8 与 SCH 1.1。24 个板上器件各引用一个工程内封装；89 条 PAD_NET 的器件和网络都已登记。19 份符号和 10 份封装文件均存在。PCB 有 21 个具名网、197 条铜线记录，实际有线的层为 1、2、15、16。KEY1/2/3 各有 3 条焊盘归属、2 个原理图 NET 标签，三网各有走线。每一项均可在离线报告中复算。宿主打开、遮盖断口、求解和 DRC 由后续试验单独记录。[离线预检](preflight.json)

## 样本选择

选独立第三方发布、可按不可变 Git 修订下载、有明确硬件设计文件许可的普通键盘、低速接口或传感板。首先检查有原理图和 PCB 的小型输入设备，其次检查低速接口和传感板。候选必须提供 LCEDA / EasyEDA Pro 原生项目字节，能在归档中解析 PCB 文档、器件、焊盘关联及已有的命名网络走线。排除只有 Gerber、图片、软件源码或硬件授权不明的发布物，排除先前六板和本仓自制样板。选定来源即锁定该修订，后续出现不适用、超时或失败仍登记本样本。

## 遮盖与验收

1. 固定完整源项目、授权证据和源 PCB 的 SHA-256。遮盖前从配套原理图核实普通低速信号的用途。只选一条非锁定、同层、水平或竖直的直铜段，候选段两端分别与同网另外两条保留的同层等宽直线端点精确相接。排除焊盘或过孔直接作为断口、供电、地、差分、时钟、控阻和等长网。所有合格段按物理长度降序排序，同长按网名、层、无向端点坐标和原生 ID 升序。选择第一项并固定其网名和几何。若无法确认合格目标，或所选段被其他铜旁通导致未产生一根目标飞线，记为不可用，保留原因。
2. 复制一份原生输入，只删除该段。保存完整与遮盖输入及清单，按原生记录多重集复核差异。在同一宿主版本分别回开完整、遮盖板，核对工程与 PCB 身份、铜层与规则、目标网、实际飞线端点、保护对象和完整分页 DRC。从遮盖板读回恰好一个同网同层断口才进入修复试验。求解器只收到遮盖板、目标网及预算，参考原始铜留给验收器。
3. 若执行正式修复，预先采用 120 秒墙钟预算，最多 2 个路径候选、1 次重规划。独立副本中仅允许增加与原段同网、同层、同宽、同端点的一条直铜，几何比较容差 0.001 mil，允许两端调换。保存、关闭并新开会话读回，目标网须恢复连通，实际新增铜须跨接两个原端点，相较遮盖板不得新增 DRC、改变保护对象或其他设计记录。完整原生板作为参照；原始工程的哈希和回读状态须保持一致。缺读数、未重开、模型拒绝、求解超时和失败分别记录。
4. 此组的一块板、一次证据不能合并进既有六板矩阵。后续正式运行另存宿主、扩展、Harness 和适配器版本、时限、请求、回开读数及副本回执。

## 复现原生遮盖输入

在完成源预检后，选一个新的本机目录执行以下命令。生成器不启动宿主。它从原始封装取得焊盘形状、原点和旋转，在底面安装时翻转局部 Y，然后按器件角度旋转并平移。直接接触包含线端的半圆铜端帽与同层或跨层焊盘、过孔外圈相接。线段须在两端各接另一条同层等宽的保留铜。按冻结顺序选定后，程序逐个解码两个归档的全部成员，并对 PCB 检查删除一行后的精确字节串。[旧格式 LINE](https://github.com/easyeda/easyeda-file-format-v2/blob/63f38c2758cbe2456e8b5c7e76469369430d94af/docs/en/pcb/primitives/line.md) · [PAD](https://github.com/easyeda/easyeda-file-format-v2/blob/63f38c2758cbe2456e8b5c7e76469369430d94af/docs/en/pcb/primitives/pad.md) · [VIA](https://github.com/easyeda/easyeda-file-format-v2/blob/63f38c2758cbe2456e8b5c7e76469369430d94af/docs/en/pcb/primitives/via.md)

```powershell
$trial = Join-Path $env:TEMP 'key-gle-native-trial'
python evaluation/native_source_mask.py --original-host evaluation/native-holdout/original-host-1.json --export $trial
```

原件宿主捕获独立复核了 90 个焊盘的中心与图层，含 89 个器件焊盘和一个独立焊盘，单轴最大差 0.0494 mil。25 个过孔的圆心与网名、197 条铜线的端点、图层、线宽、网络及锁定状态均吻合。共有 4 个符合源侧条件的候选。输出归档含 43 个成员，其中 42 个内容完全一致，PCB 仅减少一条 LINE。重复生成的遮盖包 SHA-256 为 `dcb4061aa1f0d654652d8a4c16e1badc311026fcdb2d55a55a9cd83963400ac2`。[不含参考几何的遮盖报告](mask-preflight.json)

向求解侧提供 `solver/key-gle-masked.epro`、`solver/input.json` 和同目录中的署名、许可与 NOTICE。`validator/reference.json` 含原始线记录，由独立验收侧保管。实际飞线数、铜旁通、完整 DRC、修复与保存后回开需对照宿主运行回执。

独立复核人可以从缓存重建参考铜，并重新计算一次试验回执。下例读取首个正式 R1 槽，输出 `no-route`、`accepted: false` 和真实停止原因。只有完整通过的修复才以进程状态 0 返回。

```powershell
python evaluation/native_trial_review.py evaluation/native-holdout/masked-r1-2.json
```

有副本的回执须含重新打开的副本和源板读数。复核器核对源副本身份、原件到遮盖板的单条差异、预算、源板原有记录、保留铜及规则，逐项计数 DRC，独立比较新铜两端、网、层和宽。公开输出只有通过状态、检查项和停止原因。[离线回执复核器](../native_trial_review.py)

需要核实网表提示或 PCB 与原理图关系时，可对照游离 PCB 副本与整个 Board 独立复制的真实结果，分别复核原理图实体、图页、工程树和 DRC 多重集。[原理图配对与整板复制对照](whole-board.md)

要在落铜前审查 KEY1 直连候选，工作台可以直接用遮盖源板的活动飞线、两个锚点及当时导出的底层铺铜图测量。两次在新建隔离工程中采集，分别保留独立会话、原始制造图和读回值。第三次回执含原生坐标误差外扩及当前工程的标称间距矩阵。此项预览单独统计，正式 R1 的连通验收另见上文。[源板净距与独立 Gerbonara 对照](gap-pour-2/README.md) · [含标称规则的重放回执](gap-pour-3/report.json)
