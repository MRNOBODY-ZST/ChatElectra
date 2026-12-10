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

板形与图元片段来自 Adafruit 的 Adafruit BMP280 STEMMA QT PCB，固定版本 `1ba329baf692f9e681e0deb891c98ce6579a5c26`。此处发布的是该版本经遮盖、导入和查询得到的局部衍生数据，按照上游 CC BY-SA 3.0 发布。[上游设计](https://github.com/adafruit/Adafruit-BMP280-Breakout-PCB/tree/1ba329baf692f9e681e0deb891c98ce6579a5c26) · [上游许可](https://github.com/adafruit/Adafruit-BMP280-Breakout-PCB/blob/1ba329baf692f9e681e0deb891c98ce6579a5c26/license.txt)
