# TinyFPGA-BX 原图、原网表与 PCB 的逐脚对照

同一冻结修订中，直接从 KiCad 原理图和缓存符号库重建的 **70 个电气连通域**全部与上游 `.net` 的端点集合吻合。**224 个逻辑端点**在 PCB 上对应 **231 个有号物理焊盘**，逐个焊盘的网名与导出网表一致。这个结论描述源文件声明的归网。实际铜连通、宿主模板页及原理图的成功导入各有独立的验收条件。[足迹、逐脚与导线证据](upstream-v1.json) · [固定版本源文件](https://github.com/tinyfpga/TinyFPGA-BX/tree/27c97a36958cb65ee7529a5410650d07b9a1a3d2/board)

| 核对对象 | 实测范围与结果 |
| --- | --- |
| 单页原理图 | 84 个符号单元含供电符号和 FPGA 多单元，44 个电气器件、224 个脚、210 根导线、60 个结点。按符号针脚原点、旋转镜像、线段、结点、标签与隐式电源求连通。53 组有显式名称匹配，17 组未标名，按完整端点集合配对。|
| 上游网表 | `.net` 标出 Eeschema 4.0.7、`TinyFPGA-BX.sch`、2018-03-27。先算原图连通再作逐组对照，无导出网缺失、也无多余连通组。|
| PCB | 45 个封装记录。44 件的位号、值和原理图时间戳对应，另有独立的虚拟 OSHW 标志 `REF***`，0 个焊盘。在 224 个逻辑脚中，J3.6 有 6 个 GND 焊盘，SW1.1、SW1.2 各有 2 个焊盘。每一重复焊盘分别计入实物侧的 231 项。|
| TinyFPGA-BX 源文件中的封装差异 | J3 在原图和导出中指定 `Connectors:USB_Micro-B`，PCB 使用 `Connectors_Molex:USB_Micro-B_Molex_47346-0001`。U5 从原图指定的 `SOIC-8-1EP` 命名封装变为 PCB 上的 `SOIC-8`。两处位号、值和元件时间戳仍一致，其制造含义需按封装图与 BOM 核对。|
| 同目录 XML | `TinyFPGA-BX.xml` 文件内写的是 2017 年 `TinyFPGA-ICE.sch`、Eeschema 4.0.6，仅 36 件、48 网、191 节点，缺少 LED。来源识别和计数保存在 `excludedXml`，BX 对照采用同修订的 BX 网表。|

原图中，D2.2 在 (5250,2500)、J5.3 在 (10950,850)、U1.B3 在 (11850,8700)。这三个脚经三处 `LED` 全局标签连接。报告保存标签锚点、导线坐标和每个脚的原始坐标，另外保存 PCB 侧三个焊盘各自的局部坐标、层与网名。每条网络的详细数据可查 `schematicConnectivity.groups` 和 `endpointRows`。[原图几何核验器](../../tinyfpga_legacy_schematic.py)

既有 LCEDA 原板及遮盖板导入回执分别记录，宿主 231 项命名焊盘的 `(net,ref,pad)` 多重集与输入相等，两次都直接保存了三个 LED 端点。回执另载网名枚举的大小写差异样本。这次逐脚表来自冻结的 KiCad 原件；导入回执自身只存全量比较结果和部分具体行。宿主配对副本的原理图仍是两页零电气器件的模板，上游原理图的 LCEDA 导入保真继续留待现场验证。[早期导入回执](../../holdout-native-import.json) · [宿主板与模板页](../tinyfpga-paired-workbench/README.md)

### 导入同修订的整套 KiCad 源文件

在 JLCEDA Pro `4.1.128.eafc08c8` 上运行九组独立导入。此次选择完整原板。原始 `.sch` 文件头为 `EESchema Schematic File Version 2`，配套网表记载生成工具为 Eeschema 4.0.7。整工程输入保留 `.pro`、`.sch`、`.kicad_pcb`、缓存库 `TinyFPGA-BX-cache.lib`、`TinyFPGA-BX-rescue.lib`、本地 `tinyfpga.lib` 和七个 `.kicad_mod`。导入包仅装这 13 个源文件。独立验收从原 `.net` 读取 44 件、224 个脚和 70 个电气连通域。源文件包 SHA-256 为 `6155918517efe385a8929adca8f713b9ea695104afd600844f1acaf1f70b1ca3`。[同修订源目录](https://github.com/tinyfpga/TinyFPGA-BX/tree/27c97a36958cb65ee7529a5410650d07b9a1a3d2/board) · [九组实机回执与逐文件摘要](project-import-4.1.128.json)

本机 CLI 的 `open --path` 接受 `.eprj/.eprj2/.eprj3/.elib`。试验用 `open --headless true` 打开临时原生工程，通过 `sys_FileManager.importProjectByProjectFile` 传入 `File`、类型 `KiCad`、`importOption: 'ImportDocument'` 和 `associate3DModel: false`，目标为新临时目录的 `Offline Client Local Path`。其中一组省略类型，由 SDK 识别。成功落盘的工程均通过另一会话冷重开，绑定工程、原理图、页或 PCB 的 UUID 后读取结果。[导入 API](https://prodocs.lceda.cn/cn/api/reference/pro-api.sys_filemanager.importprojectbyprojectfile.html) · [试验脚本](../../probe_tinyfpga_project_import.py)

| 传入 SDK 的文件 | 落盘、重开与独立核对 |
| --- | --- |
| 13 个源文件的 ZIP | 无压缩且无 MIME 时分别试 ZIP 根目录、嵌套工程目录。根目录另试显式 `application/zip`、DEFLATE 及自动识别类型。五组均返回空结果，输出目录零文件。 |
| 原图与三份库的 ZIP、仅 PCB 的 ZIP | 都用 DEFLATE 和 `application/zip`。两组均返回空结果，输出目录零文件。以上七组失败发生在 SDK 工程发布前，回执没有更具体的错误码。 |
| 原始 `TinyFPGA-BX.sch` 单文件 | 生成一个 Board 下的一张原理图页，工程内没有 PCB。重开后读到 107 条 COMPONENT、129 条 WIRE、274 条 LINE。活动页的 `sch_Netlist.getNetlist('JLCEDA')` 返回空组件表，实得 0 件、0 脚。源图 LED 的 D2.2、J5.3、U1.B3 在该网表中均缺失。 |
| 原始 `TinyFPGA-BX.kicad_pcb` 单文件 | 生成一个 PCB，工程内没有原理图。重开读取到 45 个封装，所有 231 项带号归网物理焊盘的位号、脚号、网名及重复次数均与源板一致。 |

这版 SDK 上，九组调用都未取得电气原理图与 PCB 的原生配对。官方 KiCad 导入说明要求旧版文件先用 KiCad 5.1 重新保存，再用 KiCad 自带归档功能打包。另一个官方图形化迁移助手列出了对 KiCad 原理图、库和工程的支持。本次试验使用固定的原始源字节和可复算的 ZIP。经 KiCad 5.1 重存的工程和独立迁移助手的转换结果仍待实测。[官方 KiCad 导入说明](https://prodocs.lceda.cn/cn/import-export/import-kicad/) · [官方格式转换助手](https://prodocs.lceda.cn/cn/import-export/easyeda-pro-format-converter/)

```powershell
python -m unittest discover -s evaluation -p test_tinyfpga_project_import.py
python evaluation/probe_tinyfpga_project_import.py --out "$env:TEMP/tinyfpga-new-import.json"
```

第一条离线逐项复核图页、七种空返回、源图逻辑脚及 PCB 物理焊盘。第二条从固定修订下载源材料并在离线客户端新临时工程重测，需要一个尚未存在的输出文件。也可通过 `--archive` 指定同修订 GitHub ZIP。

后续采用 KiCad 10.0.8 官方编辑器从缓存恢复符号。保存后的 KiCad 原图保持全部 70 个连通组，经 LCEDA 导入后可读到 44 件、224 脚，严格匹配 59 组。实测差异集中在十个空网单脚和分裂的 GND。两个接地交点的页坐标、WIRE 身份、四个被分离的电容脚及完整制造前原理图网表均已归档。[升级原图、独立回读与复算](kicad10-rescue/README.md)

### 从宿主 PAD_NET 指纹独立复核

后续配对副本试验保存了完整原板、遮盖板、重开源板和重开副本的原生记录 SHA-256。对每条 `PAD_NET`，键中保留了元件原生 ID、引脚号与物理焊盘 ID。枚举实测及源文件中的候选网名，用同一原生记录格式计算摘要，每个快照的 231 个物理焊盘均找到了唯一匹配的负载。四次独立读取的焊盘证据完全一致，报告按内容摘要存储。[原生数据与匹配行](native-pads-v1.json)

绑定宿主元件位号时，先匹配每个封装的物理焊盘数量和**包括重复项的完整焊盘编号集合**。这个步骤只使用编号。U1、J3、J4、J5、U3、U5、SW1 的编号集合均唯一，7 个器件共 130 个物理焊盘可独立绑定到位号，并与上游网表逐项相符。其余 101 项也有经摘要验证的网名；多个源封装共享编号组合，其元件位号保留为未知。LED 的 U1.B3 和 J5.3 可由这份指纹明确定位。第三个宿主焊盘的身份为 `ie70 / 2 / ie16`，该记录写有 LED。D2.2 的位号另有早期 SDK 逐网回读证据。完整 231 项的位号对应仍依赖早期宿主多重集检查。

### 用原生 DRC 违规位置区分两列排针

4.1.128 宿主为两列 14 脚排针记录了 `Other Spacing / otherClearance` 的零距离违规。每项同时给出 Device、TH Pad 的物理 ID、底层编号和以 mil 表示的违规位置。用原生 `PAD_NET` 的组件 ID 与物理焊盘 ID 还原具体脚号，再把该位置投到源 PCB 上两个候选位号同脚号的几何轮廓。计算使用未旋转方形、圆形或等宽高椭圆通孔焊盘的**外边界**，保留包络内、包络外及到边界的有符号距离。违规位置可能位于孔中，不能用作实际焊盘中心或铜接触点。[四阶段实测与每个候选的距离](drc-pad-locations-v1.json)

| 原生元件 | 现场几何见证 | 区分的位号 |
| --- | --- | --- |
| `ie5` | 1–5 脚的 5 个标记全在 J1 对应焊盘的外边界上，差值小于 0.0001 mil；相对另一候选 J2 的对应脚至少距外包络 533.07 mil。 | J1 |
| `ie105` | 6–14 脚的 9 个标记全在 J2 对应脚的包络内，第 6 脚距圆周小于 0.0001 mil；相对 J1 的对应脚至少距外包络 550.78 mil。 | J2 |

判定以两个不同脚上的观测为起点，要求至少一个标记触及外边界，且能用已建模几何排除其他候选。所有候选比较都在读取待核实网名之前完成。四个快照在上述 14 个标记上相同。以几何对应支持两列排针的身份后，28 个物理焊盘的原生网名与源 PCB 逐项吻合。至此有 **130 个**焊盘由唯一编号组合绑定，**28 个**由上述空间对应补充，余下 **73 个**仍缺少可区分位号的几何或明文属性。此处保存的是由 DRC 标记得到的排针对应证据，原生 `Designator` 属性原文、整板电气导入和真实导通须分别核对。

### 用独立实机导入补齐其余 73 个位号

在新的 LCEDA Pro 4.1.128 隔离工程中导入冻结原版，并将两次一致的 SDK 焊盘回读与采集前后的原生 PCB 记录对上。45 个器件原点及 231 个物理焊盘均得到双向唯一的几何对应。每个阶段有 **231/231 个有号物理焊盘对应到源位号且归网吻合，剩余 0 个**。按原生组件 ID 和局部焊盘 ID 对照此前两批证据，这次补齐 35 个器件的 73 个焊盘，含 `D2.2 → ie70ie16 → LED`。[SDK 读数与完整 Designator、COMPONENT、PAD_NET 负载](native-geometry.json) · [逐阶段摘要和新增物理 ID](owner-summary.json)

先用元件面、放置原点、焊盘个数定位元件，再用所属元件、引脚号、铜层和焊盘中心区分各个物理焊盘。源板的局部位置先按封装旋转再平移，底面局部坐标在 KiCad 文件里已经翻面。宿主 mil 坐标乘 0.0254 并反转 Y。匹配不读取网名或位号文字，不拟合平移和镜像，双向唯一后才核对独立位号属性与网名。每轴容差 0.001271 mm，包括 0.1 mil 末位的一半和 1 nm 的源坐标表示余量。实测 39 个顶面元件、6 个底面元件，底面元件共有 25 个实体焊盘。全部 45 个元件的转角以及 231 个焊盘的铜形状、宽高、转角均另行比对通过。最大中心单轴误差与最大焊盘尺寸差同为 0.001260 mm。相同编号的 J3.6 六个物理焊盘及 SW1 两对重复焊盘都按不同位置分别验证。

历史四阶段分别以板 UUID 和归档设计摘要绑定。未遮盖对照、写入前遮盖板、保存重开源板、保存重开副本的每一阶段，**45 个组件负载、45 个明确记载 parentId 和位号的 Designator 属性负载、231 个归网负载全部逐条匹配**。每一类均按原生记录键与 SHA-256 核对。上述数字证明位号、安装面、焊盘几何和声明归网的对应。原理图导入、实物孔铜以及板上两根 +3V3 飞线仍按相应证据单独验收。[新采集器](../../capture_tinyfpga_pad_geometry.py) · [物理焊盘位号与归网核验器](../../tinyfpga_owner_review.py)

## 复算

以下命令在仓库根目录用 Python 标准库运行。首次加 `--fetch` 将五个指定文件下载到用户缓存，每份都验证 SHA-256。缓存齐备后去掉该参数可断网复算。输出包含完整数据，`--verify` 验证全部记录是否与归档一致。生成另一份报告可用 `--out <新文件>`。

```powershell
python evaluation/tinyfpga_electrical.py --fetch --verify evaluation/rule-regression/tinyfpga-electrical/upstream-v1.json
python evaluation/tinyfpga_electrical.py --native-pads --verify evaluation/rule-regression/tinyfpga-electrical/native-pads-v1.json
python evaluation/tinyfpga_drc_pad_locations.py --verify evaluation/rule-regression/tinyfpga-electrical/drc-pad-locations-v1.json
python evaluation/tinyfpga_owner_review.py --verify evaluation/rule-regression/tinyfpga-electrical/owner-summary.json
python evaluation/tinyfpga_owner_review.py --detail
```
