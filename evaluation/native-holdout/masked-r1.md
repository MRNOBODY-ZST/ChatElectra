# Key-Gle 第一项原生遮盖修复

在固定的原生遮盖归档上，预登记的唯一正式 R1 试次耗时 8.230 秒，返回 `unsupported-board-outline`。所选信号为底层 KEY1，规划器读取到实际锚线 `e276`、`e271` 之间 73.9815 mil 的水平飞线，并由此取 [15,10] 至 [188.9815,110] mil 窗口。120 秒预算内返回零候选，未创建或保存布线副本。本试验单列为 0/1 完整通过。[正式试次与全量原生读回](masked-r1-2.json) · [独立遮盖证据](mask-preflight.json)

第一次在另一全新临时工程尝试官方归档转换，宿主在 64.750 秒后返回 `REQUEST_TIMEOUT`，当时尚未开始求解。评测器销毁该隐藏会话、保留失败记录。用同一 SHA-256 的遮盖包在新的临时工程再次转换成功，随后才执行上面的正式试次。[第一次转换回执](masked-r1-1.json)

| 入组核对 | 宿主读回 |
| --- | --- |
| 输入身份 | 遮盖包 `dcb4061aa1f0d654652d8a4c16e1badc311026fcdb2d55a55a9cd83963400ac2`，PCB UUID 与完整归档一致，宿主 4.1.128，扩展 0.5.1 |
| 规则与记录 | 完整板与遮盖板的规则哈希一致。660 条规范化设计记录只减少 `e279 / LINE`；没有新增或修改原记录 |
| 遮盖后的几何 | 196/196 条直线的 ID、网络、层、端点、宽和锁定标记与遮盖归档相符。80 条已连接焊盘归属与 21 个命名网同样匹配 |
| 真实断口 | 完整板 0 条飞线，遮盖板全板恰有 1 条飞线，来自所选 KEY1 两个不同的同层、等宽直线端点。实际飞线为 (65,60) 至 (138.9815,60) mil |
| 完整 DRC | 完整板 12 项，遮盖板 14 项，其中 2 项是断口引起的 `Common / No Connection` |

对该轮次，原生 `.epcb` 的板框使用单一 `R` 指令表示无旋转的圆角矩形，圆角字段为 78.7402 mil。该版本规划器的 `R` 分支仅接受旋转和圆角字段都为零，实际产品回执停在板框检查。没有工程上的证据表明目标飞线本身无法连接。求解进程的参数仅有 PCB 身份、会话、网、层与请求 ID，查询窗口由遮盖板当前飞线产生。参考铜由独立验收阶段持有。[当次宿主适配器](../keygle-route.mjs) · [冻结板框分支](https://github.com/MRNOBODY-ZST/ChatElectra/blob/db8a465db2db1adfe65686765042807ac68cc811/extension/scripts/board-outline.mjs#L94)

复验时从该冻结遮盖包读取 solver/input.json，传对应 SHA-256、网名和层，结果写入新文件。原始归档和回执中工程数据的来源与 CC BY-SA 4.0 许可见[完整原板预检](original-host.md)。

```powershell
$fixture = Join-Path $env:LOCALAPPDATA 'ChatElectra/native-trials/key-gle/a84da78-v1/solver'
$inputData = Get-Content -Raw (Join-Path $fixture 'input.json') | ConvertFrom-Json
python evaluation/run_keygle_mask.py --masked (Join-Path $fixture $inputData.file) --sha256 $inputData.sha256 --net $inputData.net --layer $inputData.layer --report "$env:TEMP/keygle-r1-new.json"
```
