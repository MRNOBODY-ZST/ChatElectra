# BMP280 的 CS 底层直连窗口

这次只读复现使用 LCEDA Pro 4.1.128，将公开 EAGLE 文件遮盖后导入独立临时工程。主程序恢复有来源的规则、保存并重开，在已绑定的 PCB 上记录 R1 规划器实际调用的每一页。预览用时 23.110 秒，结果为 `unsupported / unmodeled-region-geometry`，创建的布线副本数为零。本目录独立于冻结的六板评分。

| 实测 | 结果 |
| --- | --- |
| 源 PCB / 网络 / 层 | `52caa9452ee66dee` / CS / 2 |
| 真实飞线 | `ie171` (900,225) 至 `ie169` (900,465)，长 240 mil，目标网共 1 根飞线，基线全板 DRC 20 项 |
| 锚线与层规则 | 两端铜线均为 10 mil，目标层允许 8 至 100 mil。Track 与 Track、Pad、Via 的标称间距为 8 mil |
| 用户侧搜索范围 | [850,175] 至 [950,515] mil |
| 锚线读取 | x = 900 ± 0.0001，y = 224.9999 至 465.0001 mil，单页 23 项 |
| 最终编译窗口 | [887,212] 至 [913,478] mil。每侧扩 13 mil，等于半线宽 5 加间距 8。四页各 50、50、50、47 项，末页 `hasMore=false` |
| 唯一拦截对象 | `ie1`，原生 `POUR`，GND，层 2，未锁，`solid`，优先级 1，边线宽度 0.2 mil，`keepIsland=false` |
| 铺铜边界 | 原生路径从 (0,700) 经 (1000,700)、(1000,0)、(0,0) 回到 (0,700)。边框包含 CS 整个候选与查询窗口。含边线的查询包围盒为 [-0.1,-0.1] 至 [1000.1,700.1] mil |
| 实铜与局部规则 | `getCopperRegion()=undefined` 在回执规范化为 null，全板 `pcb_PrimitivePoured.getAll()=[]`。原生 Region 列表与网对间距规则均为空。CS 的默认 Safe Spacing 表 `1` 的「Copper/Plane Zone 对 Track」单元为 0.2032 mm，即 8 mil |

没有宿主填充轮廓，CS 至 GND 实铜的边距保持未知。`diagnoseConnection` 返回的首个 50 项页仍有续页，它的 `no-conflict-in-checked-primitives` 只覆盖该页可量测的对象。最终规划实际读取的编译窗口为上表单独列出的四页，197 项均保存在回执中。

在仓库根目录运行下列命令，`--out` 选择尚不存在的目录。

```powershell
python evaluation/holdout.py --fetch
python evaluation/run_native.py --board bmp280 --mode R1-deterministic --trials 1 --inspect-region-only --out "$env:TEMP/bmp280-region-reproduction"
```

[完整桥接读回与本机路径记录](bmp280-R1-deterministic-1.json) · [试次 SHA-256 清单](diagnostics.json) · [导入规则与掩码说明](../README.md)

## 完整板和遮盖板的重建对照

另取同一冻结版本的完整 EAGLE 板与遮盖板，分别导入，关闭并按目录复制。只在两份复制工程内运行。两臂均在试验前从同一份遮盖板导出适配规则，保存并重开。完整板直接重建所有铺铜，遮盖板先用当时的一根 CS 飞线和两条等宽锚线创建单段底层铜，再重建。创建线段时没有向宿主传入被遮盖的原段。以下是第一组实测，执行版本为 `f975579`，宿主 4.1.128，扩展 0.5.0。

| 读回阶段 | CS / GND / 全板飞线 | 完整 DRC | 对各自基线的图元记录差异 |
| --- | --- | ---: | --- |
| 完整板基线 | 0 / 14 / 14 | 18 | — |
| 完整板重建、保存、重开 | 0 / 0 / 0 | 2 | 增加顶部和底部各 1 条 POURED |
| 遮盖板基线 | 1 / 14 / 15 | 20 | — |
| 仅补 CS，尚未重建 | 0 / 14 / 14 | 18 | 仅 1 条新 CS LINE |
| 补线后重建、保存、重开 | 0 / 0 / 0 | 2 | 1 条 CS LINE，外加顶部和底部各 1 条 POURED |

两个独立源目录的前后文件清单哈希一致。两臂重开后的残留项均为 `otherClearance / Other Spacing`（器件到通孔焊盘，规则 1 mil，实测 0）和 `Import Changes / Netlist Error`（原理图网表）；相对各自基线的新增 DRC 均为 0。保存后的两个 PCB 又各用一个全新隐藏会话打开，十项快照字段与先前文档重开结果逐项相同，其中包含所有飞线、DRC、规则签名和设计记录签名。两臂各自产生了实际 GND 填充，顶层 24 个 fill、底层 5 个，同一读回阶段同一层的路径序列哈希在两臂间一致；重建即刻与落盘重开之间的序列哈希不同。另有两个空网名的器件关联 Pour 始终没有返回链接填充。

第一组记录有两处取证边界。旧评测器使用去除 ticket 的 header 当作 Map 键，遇到重复键可能覆盖。旧版铺铜清单对账核对父子 ID、层与 fill 数量，尚未核对全局和链接接口返回的每个 fill 的完整路径。表中「图元记录差异」对应这一版本读到的规范化记录。这里也没有单独量测新增 CS 铜到实铜边缘的最小距离。按冻结任务只允许补一条 CS LINE 的门槛，两个新增 POURED 属于额外改动。这组研究对照没有更改正式 R1 的能力或六板成绩。[第一组完整回执](rebuild-control-1.json) · [隔离对照程序](../../probe_bmp280_rebuild.py)

```powershell
python evaluation/probe_bmp280_rebuild.py "$env:TEMP/bmp280-rebuild-control.json"
```

### 加强记录身份与填充核对后的独立复测

第二组重新从公开源导入两份工程，使用 `f119383` 中的观测器和 0.5.1 扩展包。观测器遇到重复的规范化原生 header 即中止；对每个 `getCopperRegion()` 对照全局 `pcb_PrimitivePoured.getAll()`，按子区域 ID、填充标志、宽度和完整路径的多重集双向核对，检测遗漏或孤立的全局 Poured。两个试验副本均通过，且新隐藏会话要求的 11 个字段全部与已保存的文档重开读回一致（`freshReadVerified=true`）。

完整板的规范化记录数从 781 到 783。遮盖板从 780 到 781（补线）再到 783（重建）；两者都只多出顶、底层的两个 POURED，遮盖板另加预期的底层 CS LINE。两臂没有删减或改写已有规范化设计记录，适配后的规则哈希相同。两臂保存后的飞线和 DRC 结果与第一组相同，残留 2 项 DRC，新增 0 项。两个新会话对顶层 24 个、底层 5 个 fill 的完整清单均核对通过，两臂同层落盘后路径几何签名逐层相同。读回不包含额外的 CS 至 GND 实铜间距测量，六板验收中的完整原生保真度和仅准许一条 LINE 两项仍不能标为通过。[第二组完整回执](rebuild-control-2.json) · [规范化记录规则](../../native-records.mjs) · [铺铜多重集审计与逐阶段读回](../../bmp280-fill-control.mjs)

板形与图元片段来自 Adafruit 的 Adafruit BMP280 STEMMA QT PCB，固定版本 `1ba329baf692f9e681e0deb891c98ce6579a5c26`。此处发布的是该版本经遮盖、导入和查询得到的局部衍生数据，按照上游 CC BY-SA 3.0 发布。[上游设计](https://github.com/adafruit/Adafruit-BMP280-Breakout-PCB/tree/1ba329baf692f9e681e0deb891c98ce6579a5c26) · [上游许可](https://github.com/adafruit/Adafruit-BMP280-Breakout-PCB/blob/1ba329baf692f9e681e0deb891c98ce6579a5c26/license.txt)
