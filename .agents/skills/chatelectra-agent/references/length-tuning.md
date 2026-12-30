# 分组量长、调长及回读

适用于本机 Agent 私有插件 0.15.0 起。先在 `online_sessions` 和 `bridgeInfo.tools` 确认方法、目标工程和 PCB，界面版本以插件回读为准。不能用服务端版本推断已装插件。示例坐标和参数仅用于说明调用格式，实际值须来自当前板。所有长度用 mil。

## 先找问题再决定补哪里

1. 从原理图和真实焊盘建立网络表，包括位交换、极性、支路和端接。若网名、差分对属性、物理球号不一致，先以真实引脚核实并报告疑点，不自动改组或换脚。
2. 按[逐字节与逐负载比较](../../review-highspeed-layout/references/ddr-checks.md)量实际 DQ、DM（若有）和本组 DQS 两腿，分别看对内差、每条相对 DQS 的偏差及离对段。同步地址、命令和控制信号按控制器到**每个负载**与该负载的 CK 比较，保留公共段和支路。复位与其他异步信号分列。分支线上新增公共段长度会同时影响多个负载。
3. 用同一组引脚比较两种合法出口和过孔分配，预留时钟、控制和调长空间。长线受邻网或固定孔挤压，先比较同组挪线和换层代价。检查参考面、过孔旁回流、绕行、转角和支路。只有可行的剩余欠长才交调节工具。不能直接把全组都拖到最绕的一根线上。
4. 检查依据为适用芯片、拓扑、速率和真实叠层。例见 [Zynq-7000 UG933，第 64–67 页](https://docs.amd.com/api/khub/documents/emfVNNoDnc5paYCtwGzwPg/content#page=64)。其他平台使用本平台资料。调长后回读每一条同脚路径，观察等长代价，包括连续离对、折返自耦、跨缝和邻线并行。

## 只读检查

```json
{"session":"SESSION","method":"inspectLengthGroup","args":{"projectId":"PROJECT","documentId":"PCB","nets":["DQ0","DQ1","DM0","DQS0_P","DQS0_N"],"referenceNets":["DQS0_P","DQS0_N"]}}
```

- 输出每网直线与圆弧分层中心长、孔数、端点和分组。含盘内段，未累计孔深。基准为一网或两网均长。对内差按传入顺序首网减次网。检查 `comparable` 和 `issues`。多端、疑似分支、飞线、偏心进盘或端点不明时保留总量，相关偏差返回 `null`。回到原生铜和逐端路径核查，不能拿零代替。
- `referenceOnlyBound` 以非基准的可比成员算出最长与最短线之差的一半。只改公共基准仍至少留下这个最大偏差。检查 `excluded`，即使是子集下界也可发现调整 DQS 无法解决的分散问题。该数值不能换算成通用合格线。
- 有同版资料时调用 `inspectLengthDelay`，沿用上面的参数，另传 `model`。字段 `source` 记录层叠、封装、速率和资料版本，`layerPsPerMil` 按 EDA 层号填写正传播延迟，`pinDelayPs` 按网填写两端封装的延迟之和，`viaDelayPs` 按网填实际换层总延迟。只要有孔就需显式给出其延迟。避免与已计入的器件模型重复相加。无可靠资料就只量几何；缺项返回空。输出 `delayEstimate` 仅是模型估算。若在宿主内使用[信号时间等长](https://prodocs.lceda.cn/cn/pcb/design-time-equal-length/)，另核导入的引脚延迟、层速和 ps 规则。

## 在选定直段预览

用 `inspectRegion` 取全目标区域并核实 `Line` 的图元 ID、方向、层和线宽。按本板局部规则手选直段、摆幅、折数与方向。示例为两条线各增加 20 mil。

```json
{"session":"SESSION","method":"previewLengthTune","args":{"projectId":"PROJECT","documentId":"PCB","lineIds":["P_LINE","N_LINE"],"addMil":20,"side":"left","maxHeightMil":40,"spacingMil":10,"clearanceMil":5,"lobes":1,"startMil":160,"spanMil":215}}
```

- 一条 ID 用于单线或差分对中较短的一腿。两条 ID 必须为宿主确认的同一对、同层等宽平行直段。两腿一起等量补长，原有对内偏差不会消失。参考嘉立创[等长调节](https://prodocs.lceda.cn/cn/pcb/route-equal-length-tuning/)和[差分对等长调节](https://prodocs.lceda.cn/cn/pcb/route-differential-pair-equal-length-tuning/index.html)。插件以坐标生成 45° 梯形折返，未调用交互菜单，不自动寻路。
- `side` 按第一条线的原始起点朝终点确定。可选 `startMil` 从该起点沿线量，`spanMil` 须在两线共同投影内；省略时取可用区间。保留两端直段。`lobes` 取 1 到 31。`spacingMil` 为相邻折返铜边距下限，不能低于传入的 `clearanceMil`。局部筛查按调用方净距处理线和孔，焊盘、圆弧等保守使用包围框，保留原直线上的同网分接检查。铺铜、板内外、参考面和特殊规则另核。
- 对照 `paths` 的端点、增量、摆幅、同侧空间与 `window.conflicts`。有障碍则不发预览号。只读会话可测量和预览，不发可写预览号。不要为获得可写结果降低约束。

## 授权写入与验证

```json
{"session":"SESSION","method":"applyLengthTuneCopy","args":{"projectId":"PROJECT","documentId":"PCB","previewId":"PREVIEW","requestId":"UNIQUE_ID"}}
```

此调用会在同一工程新建 **PCB 副本**，不复制原理图。仅在明确获准建副本且 `write=true` 时用。若当前任务禁止额外建板，止于预览。源板须已保存，当前会话、标签、源内容和授权范围不能变化。插件核目标网飞线，在副本替换指定段，存在铺铜时重铺，再核保护记录、DRC 增量、飞线和保存结果。局部规则与组合约束仍须独立复核。

检查 `state`、`copyId`、`geometryVerified`、`newViolations` 和 `saved`。中断、部分写入或结果不明先查原请求和工程树，不要重发。副本可能已创建。保存成功后在对应窗口关闭重开，按[副本验收](../../review-route-copy/SKILL.md)复算同一端点与参考，并留同视角普通图、高亮图。不要将新增 DRC 为零等同于全板无错误或时序通过。
