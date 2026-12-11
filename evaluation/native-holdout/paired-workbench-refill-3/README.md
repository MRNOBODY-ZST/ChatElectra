# Key-Gle 通过工作台补线、整板复制与重铺铜复核

在嘉立创 EDA Pro 4.1.128 打开 Key-Gle 的隔离遮盖工程后，工作台 `inspect_active_board` 返回活动板号，`inspect_route_net` 找到 KEY1 的一根待连飞线。操作者以飞线两端向外各 50 mil 选取范围，向 `preview_routes` 提交 session、板号、网名、底层 2、窗口与 `board-with-schematic`。`apply_route_copy` 使用相同参数和预览返回的基线，实际复制 PCB 与原理图并保存。写入进程重新测量源板。相同请求重试与 SQLite 查询均返回了原回执。[原始运行参数、三份写入回执与验收结果](report.json)

规划器从现场的 `e276`、`e271` 两条等宽锚线得到 5 mil 宽、73.9815 mil 长的单段候选，端点为 (65, 60) 和 (138.9815, 60) mil。标称线宽允许范围为 5–100 mil，扫描覆盖 21 个网。底层铺铜包括 GND 和 VUSB，源板候选至两种铺铜并集的保守铜边距为 **202518–202540 nm**，当前标称矩阵门限约为 **199999.6 nm**。C3.2 是底层 45° 的 3V3 矩形贴片焊盘，制造图配准后的净距下界为 **158202 nm**，高于本次线对焊盘采用的 5.9843 mil。规划器另查了同网相接的既有直线以及封装外形、标识和引脚焊接层。[源板预览原始采集](captures/18792278e0ac49f2bbca5b0954cccec0/native.json) · [写前重测](captures/b23c35ff0f254049ae3924efa176a751/native.json) · [三类封装图形的实机对照](../footprint-roles-control-1/README.md)

| 实测状态 | PCB UUID | PCB 规范化记录 | 全板飞线 | 全板 DRC |
|---|---|---:|---:|---:|
| 遮盖源板，及结束后独立重开源板 | `b1a12ccb16cd4299832d2f7785461795` | 659 | 1 | 14 |
| 工作台配对副本，保存后重开 | `8dd89fee04088004` | 660 | 0 | 12 |
| 同一副本底层重填，保存后再次冷重开 | `8dd89fee04088004` | 660 | 0 | 11 |
| 独立导入的完整原版，执行相同底层重填后重开 | `b1a12ccb16cd4299832d2f7785461795`（另一工程） | 660 | 0 | 11 |

源工程的 659 条记录保留，保存的副本只多一条底层 KEY1 直铜 `d0fabc2648793533`。副本的 `Key Gle_1` 同时拥有原理图 `aea07be53d960db0` 和 P1 页 `69aa670485426238`。源图与副本各有 905 条图页绘图记录，包含 25 个器件、97 项引脚条目的规范化网表一致。

复核程序在独立工程中的结果板上调用宿主 `rebuildCopperRegionsByLayer(2)` 并保存。三个底层母区 `e29`、`e58`、`e814` 均返回实际派生区域，再次重开后仅这三条 `POURED` 记录改变。两项断连随补线消失。完整原版执行相同重填时同样减少一项既有间距提示，位置是 `e1167` 对 `e37e7`。两份重填板的 11 项 DRC 逐项相同，含 10 项既有间距与 1 项原理图导入变更。重开结果板后，工作台用新铜图元 ID 运行 `review_pour_clearance`，两份新制造图测得铜边距 **202519–202539 nm**。重填后的净距和 DRC 均有独立回读。[重开后原生填充与板签名](captures/9c2b2de2209147ef847135294cc3b4d0/native.json) · [实际底层全铜](captures/9c2b2de2209147ef847135294cc3b4d0/bottom-full.gbl) · [仅实际铺铜](captures/9c2b2de2209147ef847135294cc3b4d0/bottom-copperfilled.gbl)

## 耗时及复现

本次从干净的 `7f3738c9f95f78b5f5ed90e3fb49e1dfcaeff005` 独立检出，用 npm 锁文件构建 ChatElectra 0.6.0。宿主回报加载包 SHA-256 为 `2acd11c69c395eae1ad71041cfc5b6692eca040936ca32da198c5858a9038e7d`。正常 stdio 工作台预览耗时 **4.727 秒**，含写前重测、复制和保存的应用调用 **9.594 秒**，底层重新铺铜与保存 **1.787 秒**，冷重开后的工作台制造图测量 **2.504 秒**。这些是单次分项墙钟时间。导入、另开会话、单独的原版对照和模型推理均不在这四项内。

从仓库根目录执行第一条即可离线复验 17 项验收，包括源板与结果板各自的光绘。准备好冻结源和遮盖包后可运行后续命令在本机生成新的原生工程。原版对照默认取自本机 `ChatElectra/native-holdout` 缓存。[冻结归档来源](../original-host.md) · [遮盖规则与资格](../masked-r1.md)

```powershell
python evaluation/probe_keygle_paired_workbench.py evaluation/native-holdout/paired-workbench-refill-3
$trialRoot = Join-Path $env:LOCALAPPDATA 'ChatElectra/native-trials/key-gle'
$masked = Join-Path $trialRoot 'a84da78-v1/solver/key-gle-masked.epro'
$out = Join-Path $trialRoot ('workbench-' + [guid]::NewGuid().ToString('N'))
python evaluation/probe_keygle_paired_workbench.py $out --masked $masked
if ($LASTEXITCODE -ne 0) { throw '请检查本次 report.json 中的阶段和原因' }
$entry = Get-ChildItem -LiteralPath (Join-Path $out 'project') -Recurse -Filter '*.eprj3' -File
lceda-pro open --path $entry.FullName
```

工程树中的 `Key Gle` 是带飞线的遮盖板，`Key Gle_1` 是本次已重填、独立配对的修复结果。每次运行按当次报告识别结果板 UUID。仓库保存三套原始采集、完整回执和比较结果，本机运行目录另外保留整份结果工程。

本项记录在原先冻结的 R1 试次之后。早期工作台预览曾通过铺铜测量，随后在同网续段和旋转焊盘处返回 `endpoint-obstructed`。加上实际续段和光绘焊盘判定后，开发中的首次配对写入成功，验收器跨路径重开时发现宿主分配了不同的本地工程 ID，终止于重填前。修正为在原工作路径打开结果板后，下一次运行和本页独立检出的复测均完成了重填与冷重开。原先的研究专用 `routePathCopy`、游离 PCB 和旧 R1 试次均有各自记录。[早期整板复制与研究案例](../whole-board.md)

本页光绘和工程记录派生自 @clomads / vdbx.io 的 Key-Gle，按 CC BY-SA 4.0 发布。改动为 KEY1 单段遮盖、补线、整板副本、底层重填、宿主格式转换与测量。[固定版上游硬件](https://github.com/vdbxio/key-gle/tree/a84da78465f0fc2ee06b5334a71222cd4f0e09b6/hardware) · [许可证](https://github.com/vdbxio/key-gle/blob/a84da78465f0fc2ee06b5334a71222cd4f0e09b6/LICENSE) · [NOTICE](https://github.com/vdbxio/key-gle/blob/a84da78465f0fc2ee06b5334a71222cd4f0e09b6/NOTICE.md)
