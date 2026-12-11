# 在工作台上拦截原生路由的越界铜

这次实测使用工作台的 `capture_native_route_baseline`、`review_native_route_copy` 和 `save_reviewed_native_route_copy`。两块板在全新的本地临时工程和独立的官方 EDA 会话中运行，求解、状态查询及重复提交使用 0.6.1 扩展已有的 `routeCopy` 和 `routeStatus`。程序在保存前回到原源板标签比对完整原生设计摘要，再在活动副本按记录身份检查全部新增、编辑和删除。记录类型、层、网及作业均须与基线相符。[分步调用说明](../../../.agents/skills/review-route-copy/SKILL.md) · [输入、作业、核验清单和保存回执](report.json)

工具由干净检出 `2837598df67c241e495a4e1ff6f3bafe78f8129a` 运行，两块板的宿主都回报 LCEDA Pro 4.1.128、ChatElectra 0.6.1。独立构建的扩展包及双网夹具实际激活的包 SHA-256 均为 `03b283261580ba985fddd604355127c5390776698b4cd6a039d7f4d1a0f08fce`。Qwiic 在导入准备后读取当次会话已激活的扩展版本。工作台版本为 1.6.0。

| 现场工程 | 实际写集 | 保存和独立回读 |
| --- | --- | --- |
| 双网夹具，仅授权顶层 A、B | 原板 `28e7050b74fbe03a` 共 154 项。副本 `795e388e9d68e4a8` 共 156 项。A、B 各新增 1 条线 | 写集通过，工作台重验、保存并回读。冷重开设计摘要相同，全板飞线 2 → 0 |
| SparkFun Qwiic Twist，顶层 ENCODER_A | 原板 `52caa9452ee66dee` 共 923 项。求解完成时副本 `45ae1376fd8a85b5` 有 1020 项。新增目标线 1 条、异网线 96 条。既有记录修改 0、删除 0 | 保存前检查返回 `out-of-scope`，保存入口复算后返回 `refused-scope`。原生作业随后仍报告 `saved:false`。独立 SDK 读到这些新增直铜，全板活动飞线为 3 |

Qwiic 越界的 96 条线分属 11 个网。其中 GND 84 条、3.3V 与 A 各 2 条，其余 8 个网各 1 条。保存前后两个工作台调用以及独立 SDK 观测均能按图元 ID 对账。这一回合测量求解结束、尚未调用宿主保存时的活动画布；此前归档中的 84 条额外 GND 属于另一次已保存并重开的评测。

单次工作台墙钟时间如下。双网夹具的基线采集、保存前审阅、含重验与回读的保存分别为 **0.738、0.885、1.602 秒**。Qwiic 三次分别为 **0.716、1.025、0.996 秒**，其中最后一个调用完成了复查和拒绝。两块源板均由重新激活源标签后的独立 SDK 采集复核。两次保存请求的同键重试及离线 SQLite 查询均返回相同回执。

## 在被拒绝的副本中只读提取目标线

工作台 1.7.0 以 `inspectTargetLine:true` 再次运行 Qwiic，使用干净检出 `0f870da8549e772fe18ae8b4d0c132cf32692d2d` 及同一 SHA-256 的 0.6.1 EEXT。求解前，独立采集器记录源板 `52caa9452ee66dee` 的飞线及两根实际锚铜。求解后，工作台在未保存的副本 `2c9ec87cbcd90381` 定位新增的 97 条 LINE，排除 96 条异网线，按原生记录 ID 与 SDK 坐标核实顶层 ENCODER_A 直线 `06a41fabaf50d01d`。采集器在另一调用中独立读取结果铜线。[端点、宽度、写集和未保存回执](target-line.json)

| 实测项，单位 mil | 源板实际锚线 | 原生结果 | 差异 |
| --- | --- | --- | --- |
| 起点，对应 `ie178` | (760, 765.0000000000001) | (759.9980696010, 764.9980569010) | 中心线端点距离 0.0027389914 |
| 终点，对应 `ie181` | (840, 765.0000000000001) | (839.9978664012, 764.9980569010) | 中心线端点距离 0.0028858062 |
| 线宽 | 两根均为 6.000000000000001 | 5.9799848108 | 比锚铜窄 0.0200151892 |

工作台用 1.318 秒完成此次写集与端点审阅，返回 `different-anchor-geometry`。保存入口独立复核后仍拒绝，宿主作业回读 `saved:false`。该候选没有单独写入、重铺或导出制造图。端点数值比较仅描述 SDK 中心线，未测量实际铜接触或制造合格性。

对同一遮盖输入的另一项实验，从源锚直接构造 80 mil 长、6 mil 宽的直线。原导入规则下重铺后的净距为 6.099055–6.099843 mil。另一个工程为 GND 与 ENCODER_A 投影顶层 10 mil 源间距，重铺后制造图量得 10.099213–10.100000 mil。两组测量各自绑定到其实际配对副本与规则版本。[原导入规则](../qwiic-top-pour/README.md) · [按网对投影规则的修复](../qwiic-top-pair-rule/README.md)

## 复算和重新运行

```powershell
python evaluation/probe_native_route_scope.py evaluation/rule-regression/native-workbench-scope/report.json
python evaluation/probe_native_route_scope.py evaluation/rule-regression/native-workbench-scope/target-line.json

$out = Join-Path $env:LOCALAPPDATA ('ChatElectra/native-trials/native-scope-' + [guid]::NewGuid().ToString('N') + '.json')
python evaluation/probe_native_route_scope.py $out --live
```

实机重跑需要本机 LCEDA、已构建的扩展和固定的 Qwiic 输入缓存。每次运行产生新的原生图元与作业 ID。跨进程重试保存及关闭 EDA 会话后的 SQLite 回执应相同。额外的 SDK 铜线清单与原生记录摘要来自独立采集器，复算按每条线的 ID、网名和层对账。[固定输入与旧回合的保存后证据](../qwiic-native-scope/README.md)

Qwiic 几何数据派生自 SparkFun Qwiic Twist 的固定硬件修订，操作包括遮盖一条目标直铜、导入临时工程、转换导入规则、常规路由和记录测量。相关数据按 CC BY-SA 4.0 发布。[上游硬件](https://github.com/sparkfun/Qwiic_Twist/tree/f9bbde3fad9b549a7cbdb31b192a003f8ffae182/Hardware) · [板级来源与许可](../../holdout-v1.json)
