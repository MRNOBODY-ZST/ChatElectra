# 副本回执与案例复算

## 单网原生作业因新增异网直线被拒时定位目标线

复用同一个 `review_native_route_copy` 查询，加 `inspectTargetLine:true`。

| 字段 | 内容 |
|---|---|
| `targetLine.line` | 唯一新增目标直线的 SDK 端点和线宽 |
| `sourceAnchors`、`anchorTips` | 原板实际的锚线 |
| `endpointOffsetsMil`、`widthDeltaMil` | 逐端偏移和宽度差 |

结论：`same-anchor-geometry`（与原板端点匹配）、`different-anchor-geometry`（有差异）、`unknown`（取证不完整）。

原副本仍受整板写集判定约束。要重新规划时回到源板，显式核对规则和异网铜，通过现有规划入口建立独立的候选和基线。

## 单网原生试次

**离线审查原生试次**：收到 `run_native.py` 新版生成的单网试次目录时运行 `python evaluation/review_native_route_delta.py <试次JSON>`。它校验同目录 `runs.json` 的文件摘要，把副本里的新增目标线、其他新增、已有记录修改、删除分开计数，并把新增的 Track DRC 关联到本次实际线段。老回执只有 `changedOtherTypes` 时只能报告差异类型，要归到某个网需要那一次源板和副本的原生记录。[逐段定位额外顶层 GND 与新增 DRC](../../../../evaluation/rule-regression/qwiic-native-scope/README.md)

## 共享地铜

四层接口案例 B 的三个重开 PCB 可以用 `evaluation/check_bank_ground.py` 复核 J23、J24 的四条地回路；检查器支持的实心矩形和封装范围列在案例里。[B 的可重放命令与逐脚证据](../../../../tests/cases/eco-4l/bank/README.md#从发布包逐脚复核-gnd)

## 原理图与 PCB 交叉核验

### 用了 `copyScope=board-with-schematic` 之后

对照回执和独立重开的工程树，逐页核对各自的父原理图、页 UUID、图形记录和网表。

导入单个 PCB 时宿主可能生成一张带图框的模板页。页网表的 `components` 为空时，写明模板页归属、零电气器件和上游原理图的导入情况。没拿到上游原理图时，原理图电气保真度标为未知。DRC 里的 `Import Changes` 按实际增减单列。

### 逐脚核对网表一致

从**同一源工程**分别读原理图和源 PCB 的 JLCEDA 网表，按器件 Unique ID、位号、料号、封装、脚号和网络比对。

- 4.1.128 里要遍历 `components[uniqueId].pinInfoMap[pinNumber]`。
- 打开多个 PCB 后官方接口有时返回多份结果，先核对每份结果对应的签名。最终仍要绑定活动 PCB UUID，直接从每个封装的物理焊盘读网。
- 保存重开后的独立副本可能没有同板原理图。只看到副本 DRC 里 `Import Changes` 消失时，报告源板的原始违规和独立逐脚核对的结果。
- 有配套原理图时，另收集 `sch_Drc.check(true,false,true)` 的全部错误和警告。

[44 器件、88 端点的实机案例](../../../../tests/cases/eco-4l/bank/README.md)

### 另有上游原理图、符号库和 PCB 时

先固定同一修订。按端子集合比较源网表和焊盘归网，同一逻辑脚映射到多个物理焊盘的逐项保留。

回到宿主时，身份、脚号和归网分别取证。不同器件可能有完全相同的物理焊盘编号组合，单凭组合不能唯一确定位号。报出已定位和仍有歧义的数量，并注明原理图是否真的导入了当前工程。[TinyFPGA 同版源文件与宿主记录](../../../../evaluation/rule-regression/tinyfpga-electrical/README.md)

### 已有真实配对工程回执时

同时复核 PCB 和原理图两端的 JLCEDA 逐脚网表、原生焊盘和两侧 DRC。

- 跨副本比较原理图 DRC：先核实每条诊断所属的真实页 UUID（复制后的页有新 UUID），再比较规则、引脚、图元和其他属性。
- 对照冻结的原版铜：记录冷重开的坐标、线宽精度和实测偏差。

TinyFPGA 的 LED 夹具有 44 个共同 UID、224 个逻辑脚、231 个物理焊盘，运行 `python -B evaluation/review_tinyfpga_electrical_route.py` 可重放。[真实原理图随 Board 复制的 LED 断口](../../../../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/led-route/README.md)

## 可见窗口例证

已有的实测记录：

- 已装 0.6.1 的 TinyFPGA 可见工程：重开副本 PCB 标签后新增 1 段 LED 铜，飞线 1 变 0，全板 DRC 21 变 19。`python docs/evidence/visible-led/verify.py` 可离线重放。知识卡 `holdout.tinyfpga-visible-led`。[可见配对补线与前后截图](../../../../docs/evidence/visible-led/README.md)
- 真实锁线夹具的导航回执来自临时私有命名空间的 0.7.0 包，机器当时装的是 0.6.1。那次只检查了导航和画布，设计摘要相同。知识卡 `locked-guard.visible-navigation`。[可见导航回执](../../../../docs/evidence/visible-navigation-070.json)
