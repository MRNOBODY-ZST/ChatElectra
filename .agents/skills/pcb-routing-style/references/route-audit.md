# 绕行检测器和过孔必要性分析器

[route_audit.py](../scripts/route_audit.py) 读取已保存的 PCB 1.8 导出，按实际铜线生成独立候选。只读本地文件，结果写到标准输出。文件哈希和包内 PCB 路径用于区分版本。没有连接 EDA、重铺铜或执行 DRC。

## 快速复核

使用 Python 3.10 以上版本。几何计算用 Shapely 2.1.2，原有 [trace_style.py](../scripts/trace_style.py) 保持标准库可用。在 Python 虚拟环境中安装依赖。

```sh
python3 -m pip install shapely==2.1.2
```

从 ChatElectra 根目录运行。其他工程通过本地安装的 Skill 入口调用时，脚本和板文件使用各自的绝对路径。

```sh
audit=.agents/skills/pcb-routing-style/scripts/route_audit.py
pcb=evaluation/AgenticPCBDesignBenchmark/Results/L2A-CP2102-Run03/L2A-CP2102-Run03-PCB.epro

# 整板清点。只搜索经确认的普通信号，其他网仍是障碍。
python3 "$audit" "$pcb" --signal-net RXD --signal-net TXD \
  --signal-net RX_L --signal-net TX_L --special-net USB_P --special-net USB_N --format markdown

# 限定 RX_L，让指定邻网的一条支路参与重排。另试 LED3 原地转 180°。
python3 "$audit" "$pcb" --net RX_L --signal-net RX_L \
  --neighbor-net RXD --neighbor-net '$1N41' --try-pose LED3,0,0,180 --format markdown

# 只看 RXD。对照固定层和额外打两孔的走法，输出完整 JSON。
python3 "$audit" "$pcb" --net RXD --signal-net RXD --bridge-mil 12,20
```

## 输入和边界

- **文件。** 优先用带 `FOOTPRINT/*.efoo` 的 `.epro`。多板时用 `--pcb PCB/xxx.epcb`。裸 `.epcb` 可读独立 PAD，引用外部封装但缺库时不试算。导出的 PCB 与原理图、工程 UUID 和用户指定版本须另外核对。
- **用途。** `--net` 只筛报告，可重复。先核对原理图、引脚作用与网络约束，再用 `--signal-net` 明确普通信号。未确认的网仅列长度、支路和孔，不推荐改动。显式标注 `--special-net`，尤其是时钟、等长、阻抗、RF、敏感模拟、保护器件顺序固定的网络。网名保护只兜底一部分常见命名，不能代替用途判断。命中保护、本网有铺铜、显式铜断连或少于两个焊盘时不自动找路。
- **几何。** 支持双外层直线、普通通孔、顶面与底面器件、矩形、椭圆长圆焊盘、圆焊盘、直线多边形焊盘和闭合直线板框。嘉立创 1.8 底面封装先反转局部 Y，再按板上角度旋转、平移，交换上下焊盘层，通孔保留贯通。对照不对称封装的原生焊盘回读，不能再对整板坐标做一次镜像。局部双脚试移和顶层去耦投影仍只接受顶面器件。遇到不支持的铜层圆弧、复杂板框、未知放置层、盲埋孔、缺封装等情况，检查 `board.unmodeled`。模型不完整会给出部分清单并以状态码 2 退出。参数或文件错误也以 2 退出。零候选不能代替检查覆盖率。
- **规则。** 保留原支路线宽。已识别的 PCB 1.8 默认间距矩阵采用导出数值的 mil 口径，线对线取活动表首格，对焊盘、孔等用至少 6 mil 的保守筛查下限，板边取首列最大值。可用 `--clearance-mil` 和 `--edge-mil` 收紧。无已识别矩阵时两项均需显式提供，依据写入 `board.rulesMil`。检查实际 `inspectNetRules`、层别、网类、对端规则和局部例外，不能把筛查值当成厂家参数。
- **预算。** `--grid-mil 5`、`--margin-mil 80`、`--max-states 12000` 分别控制八方向步长、支路包围框向外扩展和每次搜索预算。`--max-attachments 8` 限制每支路尝试的接入组合数，设为 1 可固定原端点。`--min-saving-mm 0.5` 控制绕行提示，`--long-mm 2` 用于标出长斜线。以上都是复查参数。缩小网格时同步留意预算。实际改线仍须落在用户允许的区域内。

## 端点被包络挡住

仅在允许自动寻路时用 [route_probe.py](../scripts/route_probe.py) 只读复查一对普通焊盘。核对精确网名、同层两盘 ID、文件 SHA-256、线宽与间距依据、板边余量及窗口左下右上坐标。按当前板取值，不照搬[命令示例](../../../../evaluation/PCB-BENCH.md#受阻后按真实铜形复查)。只支持上述几何范围，默认目标网无已有铜。模拟重走时用多次 `--lift` 列全本网络假设移除的线孔 ID，仅在内存试算。

核 `straightBlockers`、`status`、`candidate` 和 `unverified`。直连受阻仍可能绕开。无候选时保留原障碍、网格和搜索预算，不能判定物理无解。有候选也只证明建模范围内单层几何可行，须另核局部规则、实填铜、回流及宿主 DRC。写入必须重新按适用的[指定网预览](../../route-selected-nets/SKILL.md)或 [ECO](../../replace-eco-traces/SKILL.md)核实际版本和授权范围。

## 怎样读绕行结果

按 `networks[].branches[]` 看单条支路。线段在焊盘、过孔和分叉处断开统计。线长按中心线计算，不包含孔壁、铜皮和焊盘内修正。坐标和线宽用 mil，长度用 mm。

1. `ids`、`anchors`、`pointsMil`、`lengthMm` 标出原路。`ratio` 是相对同端点无障碍八方向长度 `octileMm` 的比值，`chordMm` 是直线距离。比值大只是一条线索。
2. 在内存移开目标支路，核对剩余两侧铜岛和焊盘，再试原端点或其他同层接入点。先比较直出和斜出，再用有界 A* 查绕障路径。整段扫过的铜宽参与净距检查。每个新方案重新核对整网显式铜连通。无法可靠切分的 T 接、跨中间焊盘、混合线宽、锁线等单列。
3. `trials[].straightBlockers` 是端点直连的障碍，直连可能不是允许的走线角度。`candidate` 列出通过局部检查的几何、`savedMm`、`netAfterMm` 和是否改接 `other-tap`。若有 `shortCorners`，比较短转角的代价。判断改接时再核对信号方向、串接次序、支路负载和保护器件是否被旁路。
4. 仅在已确认可以换层、孔径和外径有依据时，传 `--bridge-mil 孔径,外径`。脚本在两端的局部网格检查可落孔位置、扇出及另一层的直线或短折线。结果单列在 `bridge`，仅保留比已发现的同层主候选更短的捷径。核对 `viaCentersMil`、`bottomDeltaMm`、`routes` 和搜索截断标记 `trials[].clipped`。新孔单独复核孔环、孔距、阻焊、参考面及回流。默认不增加过孔。

## 怎样读过孔结果

- `vias` 按孔列出网络内图元 ID、中心、孔径、外径、接触图元和状态。优先保护电源、地、回流、散热、去耦、差分与锁定对象。单孔、分叉或连续多次换层仅清点。
- `viaPairs` 只处理两端回到同一层的简单换层。先看 `projection.blockers`，这是把中间铜搬回原层、删除两孔后的原位冲突。即使这里被挡，也要看两端外侧锚点间整段重走的结果。`single-layer-candidate` 表示找到几何可比的同层走法。若导线变长，看 `deltaMm` 是否值得。
- `--neighbor-net` 显式指定允许试算的普通邻网，每次释放一条未锁支路，分别按两种顺序求解。可配合 `--try-pose 位号,dx,dy,角度` 试算连接这两网的顶层双焊盘器件。位移按 mil，旋转相对原方向逆时针增加 0、90、180 或 270 度。只对两端均为独立端点的器件试算。检查器件外形、极性、丝印、庭院和装配须另做。
- `conditional-candidate` 表示只有联动改动才找到方案。看 `localTrials` 的顺序与失败原因，逐项审查 `alternatives[].changes`、`removeIds`、`viaDelta`、`deltaMm` 和 `bottomDeltaMm`。变化量为候选减原版，负数表示减少。
- `no-single-layer-found`、`no-shorter-found` 和 `budget-exhausted` 都不能证明原方案最优或过孔必需。换网格、窗口或布局再复查。不同候选可能争用同一通道，不能直接相加或批量应用。

## 交付

同时保留原文件哈希、参数和未判定范围。在线落板另走获准的副本流程，重建地铜并复查回流、DRC、飞线、保护对象和保存重开后的实际几何。涉及换层、布局变化或多网改接时，不能把本报告直接传给仅支持同层双端网的写入工具。
