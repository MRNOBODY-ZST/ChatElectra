# BMP280 底层 CS 和 GND 实铜的原始测量输入

在另一份独立遮盖板工程中，由读取到的 CS 飞线创建 10 mil 底层线、重建铺铜、保存、关闭，再由新的隐藏会话打开。返回的 CS 图元 `067769d497069d4a` 位于 (900,225) 至 (900,465) mil。两次读到的设计记录签名一致，11 项重开快照字段全部通过。程序在同一活动 PCB 上采集 SDK 图元并分别调用两次 Gerber 导出，结束后重新读全板记录、核对导出期间签名。`native.json` 中的签名与本目录对照回执属于同一次实测。[原始 SDK 几何、导出参数和哈希](native.json) · [本次重开与源目录回执](control-1.json)

| 原始输入 | 实测内容 |
| --- | --- |
| PCB、宿主与扩展 | `52caa9452ee66dee`、LCEDA Pro 4.1.128、ChatElectra 0.5.1 |
| 底层铺铜 | 3 个框。只有 `ie1` 是 GND 并返回链接区域。全局底层也仅有这一个 Poured，含 5 个 fill。其余两个框网名为空、无链接区域 |
| SDK 内容 | 1 个填充面（原生宽度 0、5 条子路径），4 个非实心描边（原生宽度值 1、各 1 条子路径）；逐段配准到本次输出后，每个非实心描边宽 10 mil。保留全部原生路径 token 和顺序、8 条原生板框记录与 CS 实际端点 |
| 底层全对象 GBL | 21,083 字节，SHA-256 `b52c9f8d6eeca9ccc0f9f329d437b75f2d027e9d6e2babdd94511e94d7717a3e` |
| 仅 CopperFilled 的 GBL | 18,733 字节，SHA-256 `af0a87c5bd1343bd23a5da60b949138d072dc23de539c3932c7d8f4d7c60e712` |

两份 GBL 原样从官方 API 返回的 ZIP 中读取，均限定物理层 2，`isMirror=false`，单位 mm，数字格式 4:5。全对象导出沿用宿主默认对象集合；纯铺铜导出的对象数组只含 `CopperFilled`。两份输出各自的原生文件头都明确记录底层、不反射、相应对象过滤器以及 5 个 Copper Areas。接口按对象类型导出，此处 GND 归属由同一工程实读的全局底层 Poured 清单核对。[底层全对象原始 GBL](bottom-full.gbl) · [底层仅铺铜原始 GBL](bottom-copperfilled.gbl)

## 整段 CS 对底层 GND 铺铜的间距

对底层 CS 两端的圆帽和全段 10 mil 宽的铜一起测量。制造输出中的最短边到边距离落在 **205,720–205,740 nm（8.0992125984–8.1000000000 mil）**。若用 8 mil 作比较阈值，下界高出 2,520 nm。该结果覆盖这一次重建、保存并重开的设计中这一条直线与所有底层 GND 铺铜的间距。其他铜对象、制造公差和整板 DRC 需分别检验。[制造图测量回执](gerber-clearance.json)

全对象 GBL 的第 884 行以同一圆形光圈绘制了与 SDK 端点和线宽一致的 CS。两份 GBL 的铺铜区块和所用光圈定义相同。专用 GBL 中的铜包含 1 个带 4 个切入孔洞的实心区域、43 笔圆头直线和 61 笔圆弧。下界检查全段直线、区域内外和 35,161 个有向圆弧扇区包围盒，第 745 行的平行直线给出上界。复算使用 Python 标准库。[制造图测量程序](../../gerber_pour_distance.py)

SDK 的 `getSourceStrictComplex()` 给出面边界与独立笔画。在这份捕获中，3 个不共线锚点及全部 104 段配准为两轴同向、原生坐标每单位 10 mil，正扫角对应 G03、负扫角对应 G02。4 条原生描边都是直径 10 mil 的圆笔。另有一条 4.309° 的原生弧在制造图中被替为端点连线。用非零绕组解释原生面，按 0.001 mil 弦误差细分圆弧，CS 边到 SDK 面及其独立描边并集的距离为 **13.099318–13.101364 mil**。最近的实铜上界见证位于 fill `3bf3d5743440fe0e` 的第三条子路径附近。制造图另沿原生宽度为 0 的面边界绘制了直径 10 mil 的圆笔，其半径解释了两种结果约 5 mil 的差距。该坐标比例和描边来自本次导出的逐段配准。[原生面测量与配准证据](native-clearance.json)

独立数值对照用 Gerbonara 1.5.0 解析 GBL，用 Shapely 2.1.2 重建实心区并计算边距。在请求圆弧弦化误差 0.00001 mm 时得到近似值 **8.099903081770645 mil**，位于制造图的上下界内。需要复算此对照时，可在独立 Python 环境中安装这两个版本，然后运行 `python evaluation/crosscheck_bmp280_plot.py`。[第三方几何库对照回执](gerbonara-crosscheck.json) · [对照程序](../../crosscheck_bmp280_plot.py)

在仓库根目录对本目录已保存的数据运行两次离线测量：

```powershell
$capture = 'evaluation/rule-regression/bmp280-copper-capture'
python evaluation/gerber_pour_distance.py $capture
python evaluation/pour_clearance_bounds.py "$capture/native.json" "$capture/bottom-copperfilled.gbl" --net GND
```

## 重新取得实机输入

复现前在仓库根目录运行 `python evaluation/holdout.py --fetch`，以下目录须尚不存在。程序会创建独立的工程副本、写入研究用的一根 CS 线并重建该副本，然后在新的隐藏会话只读采集。两组对照与正式产品预览见[底层铺铜实测](../bmp280-region/README.md)。

```powershell
$capture = Join-Path $env:TEMP 'bmp280-copper-reproduction'
python evaluation/probe_bmp280_rebuild.py (Join-Path $capture 'control-1.json') --capture-only-directory $capture
```

图元路径和两份 Gerber 均由 Adafruit 的 `Adafruit BMP280 STEMMA QT.brd` 固定版本衍生，遵循 CC BY-SA 3.0。改动包括遮盖、导入、补单根 CS、重建铺铜及按底层导出。[上游设计](https://github.com/adafruit/Adafruit-BMP280-Breakout-PCB/tree/1ba329baf692f9e681e0deb891c98ce6579a5c26) · [设计许可](https://github.com/adafruit/Adafruit-BMP280-Breakout-PCB/blob/1ba329baf692f9e681e0deb891c98ce6579a5c26/license.txt)
