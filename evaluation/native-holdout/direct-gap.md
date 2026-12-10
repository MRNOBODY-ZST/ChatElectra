# Key-Gle 独立直连研究

冻结的 Key-Gle 遮盖板在官方扩展的 `routePathCopy` 上完成一次修复。求解端只获得隐藏会话、PCB、目标网、层、实验模式与请求 ID。它从当前飞线取得端点，通过规则和两侧锚段核定 5 mil 线宽。实验选择一条直连候选，正式规划器对该窗口的 `unmodeled-region-geometry` 判断保存在相同回执。这个样本独立计入 `R&D-direct-gap-copy`。[首轮现场完整记录](direct-gap-1.json) · [正式规划器分项数据](masked-r1.md)

| 观测 | 首轮结果 |
| --- | --- |
| 物理写入 | `KEY1`，底层，(65,60) 至 (138.9815,60) mil，新增图元 `d017a30030d6a752` |
| 独立源 / 已保存副本 | `b1a12ccb16cd4299832d2f7785461795` / `50c00314ecdac6dd` |
| 新会话核对 | 副本 0 条飞线，规则哈希相同，659 条原有规范化记录逐键不变，只多 1 条目标直线 |
| 全板 DRC | 遮盖板 14 项，修复副本 11 项。与遮盖板逐项、多重集比较无新增；回读源板仍有原 14 项及 1 条飞线 |
| 预算 | 1 个候选，0 次重规划，求解、写入及重新打开核对共 35.792 秒；转换与额外制造导出另计 |
| 铺铜间距 | 此次单网 GND 查询因底层同时存在 GND 及 VUSB 铺铜，返回 `unknown`，没有输出距离 |

固定原始归档来自 @clomads / vdbx.io，工程数据及其派生物按 CC BY-SA 4.0 发布。原包中 GND 母区 `e58` 的派生记录包含 `e1166`。窗口中的 `e2e28` 对应 USB1 封装局部填充 `e28`，49 层；`e42e2`、`e42e20` 分别对应 SW2 封装的 48 层轮廓 `e2` 与 50 层填充 `e20`。关联依据是固定归档中 PCB 的 Footprint 属性、封装内图元 ID 及层号，与宿主组合 ID 一致。[固定原包及归属](original-host.md) · [原工程](https://github.com/vdbxio/key-gle/tree/a84da78465f0fc2ee06b5334a71222cd4f0e09b6/hardware)

## 再次独立修复、底层制造图与工程绑定

重新导入同一冻结遮盖包，产生另一个临时工程。37.037 秒内在副本 `4da9a27cf3c618d5` 上补回唯一的底层 KEY1 直线 `bd944c15aa589c90`，全板 0 飞线，原 659 条规范化记录原样保留，源遮盖工程目录前后哈希相同。源 PCB 和已保存副本分别重开核对；再启动第三个独立会话，核对副本设计签名及绑定后，导出底层全对象及仅铺铜的两张制造图。[完整宿主回执](direct-gap-2.json) · [导出清单和走线配准](direct-gap-capture-2/native.json) · [全对象 GBL](direct-gap-capture-2/bottom-full.gbl) · [仅铺铜 GBL](direct-gap-capture-2/bottom-copperfilled.gbl)

底层两个 GND 母区 `e29`、`e58` 分别关联 12、8 个填充，VUSB 母区 `e814` 关联 6 个填充。全局清单与每一母区的派生清单按 ID、所属网及轮廓对账。完整光绘的 KEY1 铜线直径为 127000 nm，中心线从 (1651000,1524000) 到 (3530130,1524000) nm。到实铺 GND 和 VUSB 图形并集的最近铜边距为 **202519 至 202539 nm，即 7.973188976 至 7.973976378 mil**。测量包括 4 个实心区域、68 个圆笔直线和 50 个圆弧，不支持从这个并集结果分别推断每个网的最近距离。[投影与数值边界](direct-gap-2.json)

用 Gerbonara 1.5.0 和 Shapely 2.1.2/GEOS 3.13.1 对同一两份 GBL 做独立数值复算。请求圆弧弦化误差 0.0001 mm 时，近似值 7.973009295 mil 低于前述下界。将弦化误差收紧到 0.00001 mm，近似值 7.973877233 mil 落在上述上下界之间。两次弦化分别产生一个点估值，工艺阈值判断仍使用制造图算法给出的 202519 至 202539 nm 边界。在装有这两个依赖的 Python 环境中可以重算。[独立复算回执](direct-gap-gerbonara.json)

原生规则中，KEY1、GND、VUSB 的 `Copper Safe Spacing` 均绑定 `Copper_copperRegion`；普通 `Safe Spacing` 命中默认 `copperThickness1oz`。两套规则的表 `1` 均启用，`Copper/Plane Zone` 对 `Track` 的单元 [7,0] 同为 0.1999996 mm，约 7.874 mil，网对间距覆盖表为空。光绘边距的下界高出该标称值约 0.0992 mil。原生轮廓的包围盒与求解器的一般障碍间距都不能替代这次铜边测量。[规则与实际分配](direct-gap-2.json)

原板 DRC 的 12 项包含一项 `Import Changes / Netlist Error`。遮盖板另外增加两项 `Common / No Connection`，共 14 项。副本恢复导通后实测 11 项。项目树表明源 PCB 的 `parentBoardName` 为 `Key Gle`，配对原理图为 `3d76f23d83d04c048bddee9c2be78cc7`；副本位于同一个工程且 `parentBoardName=null`，该工程唯一的板级关系仍指向源 PCB。这一变化限制了副本 DRC 与原板间的比较。两项断连的消失可与修复对应，第三项网表 DRC 的消失不计为布线收益。此样本的铜与制造图证据不能证明已得到配对的原理图＋PCB 工程副本。[板、原理图和图页对应关系](direct-gap-2.json)

用下列命令离线复算已导出的底层铜，或对新导入的工程另存一份研究回执。

```powershell
python evaluation/review_pour_distance.py evaluation/native-holdout/direct-gap-capture-2 --trace-id bd944c15aa589c90 --trace-net KEY1 --pour-net GND --additional-pour-net VUSB
$fixture = Join-Path $env:LOCALAPPDATA 'ChatElectra/native-trials/key-gle/a84da78-v1/solver'
$inputData = Get-Content -Raw (Join-Path $fixture 'input.json') | ConvertFrom-Json
python evaluation/run_keygle_mask.py --masked (Join-Path $fixture $inputData.file) --sha256 $inputData.sha256 --net $inputData.net --layer $inputData.layer --report "$env:TEMP/keygle-direct-new.json" --direct-gap-capture "$env:TEMP/keygle-new-plots"
```
