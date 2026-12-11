# ESP32-PoE 默认线宽校准后的工作台预览

冻结版本 `d185804` 在独立工程和 0.6.0 正式插件上运行了 R1 只读预览，用时 **23.982 秒**。工作台从三页读齐 127 个网名，逐一核对 126 个异网，没有异网采用更严的标称间距。目标线宽 6 mil 落在默认行 6–100 mil 范围内。区域专用接口列出 8 个原生区域，通用索引列出 31 个 `Region` 摘要，底层禁线区 `ie3780` 到拟布直铜的包围盒距离下界为 1243.543 mil。[冻结输入与运行回执](frozen/esp32-poe-R1-deterministic-1.json) · [线宽及区域的独立校准](../esp32-poe-r1-target/calibration.md)

经过规则检查后，完整预览返回 `unsupported / unmodeled-region-geometry`。唯一阻碍是底层 GND `Pour ie3785`，优先级 5、实心，关联 37 个 fill。它的框包含 x=3635.000039…3653.000039、y=−5079.999961…−4803.000039 mil 的查询窗口。候选数为零，未创建或保存布线副本。该结果说明这块板已能从目标层规则继续进入铺铜核验。[归档索引和 SHA-256](frozen/diagnostics.json)

工作台的铺铜复核入口要求原生区域数为零，当前板有 8 个。底层另有两个 Poured 对象 `ie3782` 与 `ie3783`，分别含 2 和 1 个 fill，因此测量整层异网铺铜时需同时核对三个框及其网归属。默认 Track 对 Copper/Plane Zone 的矩阵单元是 0.1524 mm，目标网原生 `Copper Safe Spacing` 引用为空。现有矩阵核验器分别要求每个参考网和目标网有可定位的 `Safe Spacing` 与 `Copper Safe Spacing` 引用，并对存在原生区域记录的情况保留未知。[工作台入口](../../../extension/scripts/bottom-gap-pour.mjs) · [矩阵核验器](../../gap_pour_rules.py) · [目标网原始赋值](../esp32-poe-r1-target/track-calibration.json)

开发中第一次同掩码预览用时 27.101 秒，同样识别 126 个异网和唯一 GND 铺铜阻碍。该回执的 `runnerRevision` 是当时的基础提交，执行时包含未提交的局部线宽改动。复现实验使用上方有提交号的冻结版本。[开发时的原始回执](esp32-poe-R1-deterministic-1.json) · [此前原始目标层拒绝](../esp32-poe-r1-target/README.md)

```powershell
python evaluation/run_native.py --board esp32-poe --mode R1-deterministic --trials 1 --inspect-region-only --out "$env:TEMP/esp32-calibrated-preview"
```
