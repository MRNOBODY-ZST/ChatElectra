# BMP280 底层 CS 和 GND 实铜的原始测量输入

在另一份独立遮盖板工程中，由读取到的 CS 飞线创建 10 mil 底层线、重建铺铜、保存、关闭，再由新的隐藏会话打开。返回的 CS 图元 `067769d497069d4a` 位于 (900,225) 至 (900,465) mil。两次读到的设计记录签名一致，11 项重开快照字段全部通过。程序在同一活动 PCB 上采集 SDK 图元并分别调用两次 Gerber 导出，结束后重新读全板记录、核对导出期间签名。`native.json` 中的签名与本目录对照回执属于同一次实测。[原始 SDK 几何、导出参数和哈希](native.json) · [本次重开与源目录回执](control-1.json)

| 原始输入 | 实测内容 |
| --- | --- |
| PCB、宿主与扩展 | `52caa9452ee66dee`、LCEDA Pro 4.1.128、ChatElectra 0.5.1 |
| 底层铺铜 | 3 个框。只有 `ie1` 是 GND 并返回链接区域。全局底层也仅有这一个 Poured，含 5 个 fill。其余两个框网名为空、无链接区域 |
| SDK 内容 | 1 个填充面（线宽 0、5 条子路径），4 个非实心描边（线宽 1 mil、各 1 条子路径），保留全部原生路径 token 和顺序。另附 8 条原生板框记录与 CS 实际端点 |
| 底层全对象 GBL | 21,083 字节，SHA-256 `b52c9f8d6eeca9ccc0f9f329d437b75f2d027e9d6e2babdd94511e94d7717a3e` |
| 仅 CopperFilled 的 GBL | 18,733 字节，SHA-256 `af0a87c5bd1343bd23a5da60b949138d072dc23de539c3932c7d8f4d7c60e712` |

两份 GBL 原样从官方 API 返回的 ZIP 中读取，均限定物理层 2，`isMirror=false`，单位 mm，数字格式 4:5。全对象导出沿用宿主默认对象集合；纯铺铜导出的对象数组只含 `CopperFilled`。两份输出各自的原生文件头都明确记录底层、不反射、相应对象过滤器以及 5 个 Copper Areas。接口按对象类型导出，此处 GND 归属由同一工程实读的全局底层 Poured 清单核对。[底层全对象原始 GBL](bottom-full.gbl) · [底层仅铺铜原始 GBL](bottom-copperfilled.gbl)

复现前在仓库根目录运行 `python evaluation/holdout.py --fetch`，以下目录须尚不存在。程序会创建独立的工程副本、写入研究用的一根 CS 线并重建该副本，然后在新的隐藏会话只读采集。两组对照与正式产品预览见[底层铺铜实测](../bmp280-region/README.md)。

```powershell
$capture = Join-Path $env:TEMP 'bmp280-copper-reproduction'
python evaluation/probe_bmp280_rebuild.py (Join-Path $capture 'control-1.json') --capture-only-directory $capture
```

图元路径和两份 Gerber 均由 Adafruit 的 `Adafruit BMP280 STEMMA QT.brd` 固定版本衍生，遵循 CC BY-SA 3.0。改动包括遮盖、导入、补单根 CS、重建铺铜及按底层导出。[上游设计](https://github.com/adafruit/Adafruit-BMP280-Breakout-PCB/tree/1ba329baf692f9e681e0deb891c98ce6579a5c26) · [设计许可](https://github.com/adafruit/Adafruit-BMP280-Breakout-PCB/blob/1ba329baf692f9e681e0deb891c98ce6579a5c26/license.txt)
