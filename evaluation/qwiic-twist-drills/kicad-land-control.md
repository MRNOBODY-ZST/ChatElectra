# 两种导入器对自动焊盘外径的制造输出

同一 SparkFun Qwiic Twist EAGLE 单板，用同一组孔心和源孔径将制造图中的 55 个镀孔逐一配准。按源板顶底规则复算外径，两层共有 110 个孔盘观测。KiCad 10.0.8 的铜图为 **110/110**，两份 LCEDA Pro 4.1.128 导出分别为 **94/110**。两份 LCEDA 主钻带的 59 个孔都匹配源板；此处的 16 个差异来自 8 个实体焊盘的两面。[源板、许可及实际钻带](README.md) · [LCEDA 逐层实测](annular-rings.md)

| 孔盘 | 孔径 mm | 源规则与 KiCad 两面外径 mm | LCEDA 两面外径 mm | LCEDA 相对源值的单边环宽差 mm |
| --- | ---: | ---: | ---: | ---: |
| J7.1–J7.6，6 个编程触点 | 0.508 | 0.8636 | 1.0160 | +0.0762 |
| SW1.M1、M2，2 个编码器安装脚 | 2.100 | 3.1160 | 2.6080 | −0.2540 |

后续在两份独立 LCEDA 冷开工程中仅显式写入八个源焊盘外径，再按同一方法验得 110/110。两面阻焊图也出现八处圆闪外径变化，详见[显式焊盘实验和离线复算](explicit-lands/README.md)。

这八个圆焊盘在 EAGLE 封装中均没有显式外径。源板顶、底面的 `rvPad` 系数都是 0.25，最小、最大单边环宽为 7 mil、20 mil。对 J7 的 0.508 mm 孔，0.25 倍孔径为 0.127 mm，夹至 0.1778 mm。对 SW1 安装孔，0.525 mm 夹至 0.508 mm。两侧分别加一次环宽得到表中外径。33 个过孔按独立的 `ViaOuter` 参数读取。显式外径直接取源封装值。这个计算与 KiCad 的 EAGLE 导入实现有独立的逐脚制造图对照。[KiCad 的圆焊盘处理](https://github.com/KiCad/kicad-source-mirror/blob/286b0611feca00727bf70bfa184ec2c28a745dc3/pcbnew/pcb_io/eagle/pcb_io_eagle.cpp#L2030-L2046) · [过孔处理](https://github.com/KiCad/kicad-source-mirror/blob/286b0611feca00727bf70bfa184ec2c28a745dc3/pcbnew/pcb_io/eagle/pcb_io_eagle.cpp#L2815-L2841)

使用 KiCad 10.0.8 的 `pcb import --format eagle` 实际生成单板，导入报告有 61 个封装、241 条走线、33 个过孔、2 个铜区，错误和警告数组均为空。第一次直接导出 Gerber 返回退出码 3，指出 `UNDEFINED` 层。为取得独立铜图，在另一个副本将 16 个封装显示圆弧、7 个尺寸对象及其 7 个文本字段、1 个板级文本的共 31 处未定义图层映射到现有非铜层 `Dwgs.User`。只替换这 31 处层名，源 PCB 与替换后副本分别绑定 SHA-256。两份 X2 层图用 `.AperFunction` 区分焊盘和过孔，并用 `.P` 逐项核对封装焊盘的位号及脚号。本对照只验圆形铜盘外径。显示层恢复、覆铜形状及成品加工属于其他验收项目。[KiCad 原生板、导入报告、制造文件和导出日志](kicad-cam.zip)

在已装 Gerbonara 1.5.0 的 Python 环境中，可从仓库根目录使用 `python evaluation/qwiic_land_crosscheck.py --detail` 复算。加 `--require-equal` 时，上表任一实际差异会返回退出码 1。要在本机重做参考导出，先从 `evidence.zip` 提取源单板为 `qwiic.brd`，在新目录运行以下命令。中间步骤调用同一位置检查器生成仅修正显示层的副本。

```powershell
kicad-cli pcb import --format eagle --report-format json --report-file import.json -o qwiic.kicad_pcb qwiic.brd
python <仓库>/evaluation/qwiic_land_crosscheck.py --map-display-layers qwiic.kicad_pcb display-layer-copy.kicad_pcb
kicad-cli pcb export gerbers -l F.Cu,B.Cu -o cam display-layer-copy.kicad_pcb
```

硬件作者为 SparkFun Electronics。附包为原硬件的 KiCad 格式转换、临时显示层映射后的两层铜图及钻文件，按 CC BY-SA 4.0 分发。用于核对的 LCEDA 输出及源文件另存于同目录的首次钻孔归档。[上游条款](https://github.com/sparkfun/Qwiic_Twist/blob/f9bbde3fad9b549a7cbdb31b192a003f8ffae182/License.md) · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)
