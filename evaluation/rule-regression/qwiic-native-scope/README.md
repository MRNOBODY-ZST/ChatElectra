# Qwiic Twist 单网原生布线的实际写入范围

ChatElectra 在修订 `c594f8f` 的干净检出使用 0.6.1 安装包和 LCEDA Pro 4.1.128，向宿主只提交顶层 `ENCODER_A`。求解、保存并重新打开副本后，原生记录逐项显示 **目标网新增 1 段顶层线，GND 新增 84 段顶层线，修改 0 项、删除 0 项**。每段线的 ID、网、层、端点、宽度和锁定状态都在本次回执的 `nativeDelta`。宿主作业状态为 `completed`，保存确认为真，本次完整工程判定为 `failed`。[完整回执](qwiic-twist-R0-native-1.json) · [文件摘要与试次索引](runs.json)

| 保存副本上的检查 | 实际读数 |
|---|---|
| 目标飞线 | 1 → 0。新增目标线 `9553bc2b6045a3de` 宽 5.98 mil，两端均超出遮盖参考 0.001 mil 的位置容差。按两个原端点独立核验的铜链仍未通过。 |
| 全板 DRC | 43 → 21。其中一项新增的 `Common / No Connection` 精确指向 `3e29c4e7af46186b`，属于此次新增的 84 段 GND 顶层铜。 |
| 非目标对象 | 源板和副本的归一化设计摘要不同。每个已有记录的负载均相同，没有已锁定记录被修改或删除。新增 GND 铜超出指定写入范围。 |
| 工程身份 | 源板 `52caa9452ee66dee`，副本 `6d5469f116be0da2`。试次在独立临时工程中运行，原生操作用时 63.802 秒。 |

使用标准库即可检查试次摘要、差异明细和 DRC 图元归属。下列第二条命令会在已缓存固定源输入、安装并打开 LCEDA 的本机重新建工程，结果目录须尚未存在。新的宿主求解可能产生不同结果。

```powershell
python evaluation/review_native_route_delta.py evaluation/rule-regression/qwiic-native-scope/qwiic-twist-R0-native-1.json
python evaluation/run_native.py --board qwiic-twist --mode R0-native --trials 1 --out ./qwiic-new-trial
```

同一遮盖输入的定向规划器另做了一次只读预览。它读完 22 个网并核查 21 个异网，确认顶层端点为 `ie178`、`ie181`，目标线宽和标称间距均约 6 mil。窗口内 GND 铺铜母区 `ie53` 的状态为 `no-linked-region`，缺当前填充轮廓及适用的间距证据。预览用时 25.200 秒，返回 `unsupported / unmodeled-region-geometry`，候选数为零。[只读预览和窗口对象](qwiic-twist-R1-deterministic-1.json) · [诊断索引](diagnostics.json)

两次历史正式试次只保存了 84 个 LINE 类型标记，缺少各对象的原值或新增值。上述逐项归属仅适用于这次重新采样，两个冻结轮次的成绩各为 0/54。[此前两份回执的证据边界](../../holdout-v2/qwiic-twist-r0/protection.md)

源设计为 SparkFun Qwiic Twist，固定修订 `f9bbde3fad9b549a7cbdb31b192a003f8ffae182`，按 CC BY-SA 4.0 使用。此处几何摘录衍生自遮盖一段目标线、导入嘉立创专业版并在副本运行原生布线后的设计。[原始硬件](https://github.com/sparkfun/Qwiic_Twist/tree/f9bbde3fad9b549a7cbdb31b192a003f8ffae182/Hardware) · [来源与许可记录](../../holdout-v1.json)
