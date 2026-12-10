# 六板工程回归 · 第二轮

本批复用首轮暴露缺陷的六个板族、六个遮盖文件和原始验收条件，用于衡量修复效果。每块板在每种模式下重复三次。首轮与本轮分别统计，新增板族的泛化能力需要新的独立留出输入。[冻结输入与预算](../holdout-v1.json) · [首轮记录](../holdout-runs-v1.json)

## 原生 R0 保存与保护对象

18 次 R0 中，4 次取得已保存并重开的副本，5 次收到作业号后到达 120 秒预算并收到取消回执，9 次宿主调用超时且未保留具体阶段记录。4 个已重开的结果都未通过指定掩码几何与非目标记录保护。Qwiic 第 2、3 次各将 ENCODER_A 的一根飞线降为零，完整 DRC 总数 43 → 21，但均新增 1 项 No Connection、改变 84 个原有 LINE 记录。目标铜读回宽 5.98 mil，冻结参考宽 6 mil。[Qwiic 第 2 次原生回执](qwiic-twist-r0/qwiic-twist-R0-native-2.json)

MOSFET 第 1 次和 Si5351 第 3 次分别有 1、44 个原有 LINE 记录变更。二者起始目标网已无飞线，保存重开后的 DRC 总数分别从 2 降至 1、从 28 降至 15，均无新增项。两张板的原始焊盘接触复算见下文。[MOSFET 回执](mosfet-translator-r0/mosfet-translator-R0-native-1.json) · [Si5351 回执](si5351-r0/si5351-R0-native-3.json)

## 四块 EAGLE 导入板的规则

在 Qwiic 和 MOSFET 的独立 PCB 副本，源板和副本几何一致，读回的活动文档 UUID 正确，飞线计算状态为 active。常规引擎没有交回 jobId，编辑器错误日志给出了具体原因：`Found incorrect via size of Design Rule`。MOSFET 默认孔外径为 0 mm，默认内径约为 0.6096 mm。只恢复孔环以后，下一次启动又记录 `Found incorrect track width of Design Rule`。BMP280 的具名网类还有一个不同的导入结果，原 EAGLE class drill 为 0.4826 mm，导入器将该值写进孔外径，而默认内径仍约为 0.6096 mm。[实机诊断节选](import-diagnostics.json)

适配器从每次试验的**遮盖后** EAGLE 文件读取设计规则与网类，并通过官方 API 修复临时导入工程。每种模式使用相同的适配器与规则来源。仅修改失效的导入规则，保留每处改写前后的值与单位，保存重开后复核。

- 线宽下限取板级 `msWidth` 与 class width 的较大值。对于为零的名义宽度，若目标网上剩余铜宽唯一，选这一宽度作为继续走线的候选。目标网有多种宽度时，采用该类现有铜段中出现次数最多的宽度，平票取较小者，并核对导入的上下限。该选择是本次修复策略。源板的最小允许线宽和本轮选用的名义宽度分别记录。
- 通孔钻孔下限取 `msDrill` 和 class drill 的较大值。按 EAGLE 的 `rvViaOuter` 比例由孔径计算单边孔环，并按 `rlMinViaOuter`、`rlMaxViaOuter` 夹限，再计算外径。所有换算先用毫米；写入时恢复对应规则的原单位，超出宿主原有外径上限时停止。该算法可与 KiCad 9.0.0 的 EAGLE 导入器核对。[EAGLE 孔环换算实现](https://github.com/KiCad/kicad-source-mirror/blob/286b0611feca00727bf70bfa184ec2c28a745dc3/pcbnew/pcb_io/eagle/pcb_io_eagle.cpp#L2822-L2826)
- 对两块 KiCad 板和当前 PCB 上的真实用户工程，本评测不会应用上述 EAGLE 转换。每个评测槽位在临时隐藏工程中运行，全数保留超时、拒绝、失败和缺少验证的结果。

## 版本与复核

R0 使用 `31527b6`，R1 和 R2 使用 `5269daf`，均从单独的 Git 工作树构建。当时的软件为 LCEDA Pro 4.1.128，ChatElectra 0.5.0。三个模式的输入、预算、导入适配和打分程序相同。R1 与 R2 还使用新版板框识别与已有铜段断点识别。模型仅接收遮盖板的会话、目标网络、图层和源板导出的窗口；遮盖之前的铜段只由外层验证器读取。

判分要求有独立副本、保存后的目标铜与端点连接、无新 DRC、保护对象一致，并且源到原生工程的导入保真已核验。完整制造层叠、区域规则优先级、全部镀孔尺寸等尚无外部核验，回执将 `nativeFidelity` 记为 false。作业完成、铜段补回、或某个校验字段为 true 均可独立查阅。

## 遮盖后原本就连通的两个样例

用 EAGLE 的原始接脚、器件位姿和封装焊盘尺寸复算，MOSFET 的两个遮盖端点都位于 R3 的 2 号焊盘内，Si5351 的两个遮盖端点都位于 R7 的 1 号焊盘内。两例中端点都在焊盘的内切圆以内，因此即使焊盘外沿为全圆角，两端点仍可经现有铜面相连。宿主的零飞线符合实际导电几何。这两个例子可考核复原指定铜线几何，无法用于证明修复电气断路的能力。按预先登记的协议，两例仍在 54 槽分母内。四块 EAGLE 板均可用 `python evaluation/mask_contact.py` 重算。报告的 `no-shared-smd-witness` 只表示这项有限几何检查没有找到同一贴片焊盘的证据。[遮盖后端点及具体焊盘](mask-contact.json)

## 单宿主续跑与逐槽核对

两份固定工作树各自安装并构建 `extension` 后，在主仓库运行：

```powershell
python evaluation/finish_series.py --r0 <31527b6工作树> --planners <5269daf工作树> --pause-file "$env:TEMP/ce-six-board-host.pause"
python evaluation/holdout.py --results evaluation/holdout-v2/runs.json
python evaluation/trial_phases.py --summary
```

协调器先重新计算旧回执的 SHA-256，核对板、版本、模式和试次，再串行填补未执行槽位，每次完成后原子替换总索引。在临时暂停文件存在期间等待下一槽，正在执行的槽继续到结束。准备工程在派发原生子进程前失败可重新准备，最多三次；有派发记录但未产出完整回执时保留原始输出以供人工核对，同时继续其他组。协议中的 120 秒预算、原生启动方式和打分代码均来自冻结版本。

`stages/` 旁路记录只观察临时命令标记与模型绑定文件，可帮助区分首次读取 PCB 树、已交给模型、已拿到原生 jobId 等阶段。采样间隔为 250 ms，短调用可能未被捕捉。早期已完成而未采样的槽位保留阶段未知。`runs.json` 只纳入正式原生回执，准备异常、恢复用的临时 `.raw` 和阶段观察均单列。

`trial_phases.py` 先验证正式回执，再按每槽能证明的最远阶段分类。若回执本身保留了模型工具调用、规划器决定、宿主作业号或重开的副本，直接按该证据分类。仅有笼统超时且无旁路采样时归入 `stage-unknown`。省略 `--summary` 可逐次查看原因、耗时和阶段日志路径。

BMP280 的六次 R1/R2 完成都得到 `ambiguous-width-or-spacing`。冻结的 EAGLE 遮盖文件中，CS 使用默认网类，保留下来的铜段宽度一致，为 0.254 mm（10 mil），板级 `msWidth`、`mdWireWire`、`mdWirePad`、`mdWireVia` 均为 8 mil。R1 回执证明默认 Track 的第 1 行最小值和名义值已转译并重开回读。冻结回执没有保存规划器拒绝的具体字段，因此仅凭这些源板数值仍无法区分宿主的规则指派、逐层宽度和间距矩阵问题。[源板与遮盖选择](../holdout-v1.json) · [本轮 R1 原始回执](bmp280-r1/bmp280-R1-deterministic-1.json)
