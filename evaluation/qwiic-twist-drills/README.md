# Qwiic Twist 单板的逐孔制造复核

SparkFun Qwiic Twist 的冻结 EAGLE 9.4.0 源板含 22 个封装通孔焊盘、33 个贯通过孔和 4 个支柱非镀孔，共 59 个。ChatElectra 分别导入原版和只遮盖 ENCODER_A 一段铜的副本，关闭导入会话，在 LCEDA Pro 4.1.128 的独立工程中重开单板，核对 PCB 和 0.6.1 桥接包并导出钻带。两份主 PTH/NPTH 均为 **59/59** 逐孔唯一匹配。每轴及刀径容差 0.00001 mm，最大单轴偏差 0.00000125 mm，刀径偏差为零。[冻结单板](https://github.com/sparkfun/Qwiic_Twist/blob/f9bbde3fad9b549a7cbdb31b192a003f8ffae182/Hardware/Qwiic%20Twist.brd)

两份导出各含 92 条钻孔记录。过孔专用钻带的 33 条记录与主 PTH 中的对应过孔在坐标、镀层声明和刀径上完全相同。4 个 3.302 mm 的支柱孔均进入主 NPTH。22 个有孔焊盘在两个 SDK 入口的读数按同一图元 ID 对应，并与源位号、脚号及网名逐一配对。SDK 的 55 个焊盘和过孔在 0.00001 mm 容差下各有 45 个吻合；10 个偏差均出现在镜像编码器 SW1。按 0.00127 mm 比较则 55/55 对应，最大单轴差 0.001020 mm。该 SDK 清单的覆盖面由两个实读入口决定，4 个支柱孔已独立在制造钻带中查证。

| 源 GND 通孔 | 源与主 PTH 的孔心 (mm) | 主 PTH 刀径 (mm) | 备注 |
| --- | --- | ---: | --- |
| J3.1 | (8.89, 1.27) | 1.016 | T03，第 40 条 |
| J7.6 | (8.255, 19.05) | 0.508 | T02，第 39 条，器件旋转 R270 |
| SW1.C | (22.74, 12.70) | 1.100 | T04，第 47 条，镜像 MR270，SDK 孔心 (22.74062, 12.70) mm |

源孔心从封装局部坐标、元件角度和放置面换算。EAGLE 与此导出的钻床 XY 同向、同原点。逐孔匹配使用二维坐标、孔径及镀层，随后为焊盘对照 SDK 位号与脚号。两次导入恰好都生成 PCB UUID `52caa9452ee66dee`，工程 UUID、session、源文件哈希和原生记录哈希分别绑定本次输入。两份源板保留了相同的孔，原生桥接回读线路从原版的 241 条变为遮盖版的 240 条。

下面两条命令可在断网环境复算归档。第三条接受自己的两层 EAGLE XML 板与同原点的主钻带。显式钻孔/铣削绘图、其他叠层和未知钻带格式会报告未建模。槽铣、焊环、热焊盘、实物孔壁及板厂公差需各自取证。上游同修订 `Hardware/Production` 中的钻带属于拼板，本次 59 孔只使用单板制造导出。

```powershell
python evaluation/qwiic_drill_review.py --require sourceToPrimary
python evaluation/qwiic_drill_review.py --detail
python evaluation/check_kicad_drills.py board.brd Drill_PTH_Through.DRL Drill_NPTH_Through.DRL --origin board --tolerance-mm 0.00001
```

在装有 LCEDA Pro、已缓存冻结输入及许可证的 Windows 机器可重新采集。两个输出目录须分别是新路径。每个目录包含原生板源码、SDK 读数、完整 Gerber ZIP 和三个 DRL。重跑会生成新的时间戳和工程身份。[原始证据](evidence.zip) · [含分阶段身份和数值的摘要](summary.json) · [采集器](../capture_esp32_drills.py)

```powershell
python evaluation/capture_esp32_drills.py --board qwiic-twist --out ./qwiic-original-drills
python evaluation/capture_esp32_drills.py --board qwiic-twist --masked --out ./qwiic-masked-drills
```

硬件作者为 SparkFun Electronics。归档保留原版 EAGLE 单板和该修订许可证原文。ChatElectra 的变更包括协议指定的单条线遮盖、LCEDA 格式转换和制造导出，归档中的硬件及衍生工程按 CC BY-SA 4.0 分发。[上游许可](https://github.com/sparkfun/Qwiic_Twist/blob/f9bbde3fad9b549a7cbdb31b192a003f8ffae182/License.md) · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)
