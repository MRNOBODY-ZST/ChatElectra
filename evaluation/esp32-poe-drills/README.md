# OLIMEX ESP32-PoE Rev D 钻孔保真

冻结提交 `deb38a377d50eadb04ddc7118a17a5ae58b1ee53` 的 KiCad 板含 309 个通孔，其中 299 个 PTH、10 个 NPTH。234 个是过孔，75 个属于器件焊盘。六个金属化槽分布在 LAN_CON1（2 个）和 USB-UART1（4 个）。厂商的两份钻孔文件与原始 PCB 位于同一修订的同一 Rev D 目录。[OLIMEX 源板与制造文件](https://github.com/OLIMEX/ESP32-POE/tree/deb38a377d50eadb04ddc7118a17a5ae58b1ee53/HARDWARE/ESP32-PoE-hardware-revision-D)

源板采用 KiCad 绝对 XY，Y 向下。换算至钻床坐标时仅反转 Y，英寸值乘 25.4，平移为零；板内辅助原点 (90.15, 170.15) mm 不参与本次对齐。圆孔比较中心和刀径，直槽比较两端刀具中心与刀径，并允许反向描述同一条槽。每个候选都要有唯一几何对应及相同镀层，双边同位重复会保留 ID 并判为歧义。容差是文件数值的比较条件，实物钻径、定位精度及孔壁镀层仍需板厂工艺或实物检验。

| 比较对象 | 逐孔符合 | 每轴及孔径容差 (mm) | 最大单轴差 (mm) | 最大孔径差 (mm) |
| --- | ---: | ---: | ---: | ---: |
| KiCad 源板 → OLIMEX 的 PTH/NPTH 钻带 | 309/309 | 0.00127 | 0.001244 | 0.001220 |
| KiCad 源板 → LCEDA 的主 PTH/NPTH 钻带 | 309/309 | 0.00001 | 0.000005 | 0.000001 |
| KiCad 源过孔 → 原生 PCB 文档 VIA 记录 | 234/234 | 0.00001 | 0.00000136 | 0.00000134 |
| 原生 VIA → LCEDA 的过孔专用钻带 | 234/234 | 0.00001 | 0.00000626 | 0.00000134 |
| SDK 的器件钻孔焊盘 → LCEDA 主钻带中的器件孔 | 75/75 | 0.00127 | 0.001220 | 0.00000102 |

KiCad 的英寸钻带使用四位小数，半个末位为 0.00127 mm。LCEDA 公制档采用五位小数，比较容差为一个末位 0.00001 mm。原生板通过 LCEDA Pro 4.1.128 导入未遮盖的冻结板后重开，PCB UUID 为 `52caa9452ee66dee`。两次 SDK 清单夹住了中间的实际制造导出。源板、两份厂商 DRL、原生板源码、原生 SDK 读数和导出 ZIP 一起归档，摘要可完全离线重算。[实测摘要](summary.json) · [原始证据压缩包](evidence.zip)

LCEDA 导出的三份 DRL 合计 543 次钻孔记录。过孔专用 `Drill_PTH_Through_Via.DRL` 的 234 条在主 `Drill_PTH_Through.DRL` 中逐孔以相同坐标、刀径和镀层重复出现。主 PTH 加主 NPTH 合计 309 个物理孔。两个 SDK 入口各返回 75 个有孔焊盘，均按同一图元 ID 和钻孔属性对应。

SDK 的 309 条读数有 193 条在 0.00127 mm 容差内与源板一致。按相同过孔图元 ID 核对，115 个源孔径 0.4 mm 的过孔在 SDK 返回 15.8 mil（0.40132 mm），一个 0.5 mm 的过孔返回 19.6 mil（0.49784 mm）。另外 118 个 0.6 mm 过孔返回 23.6 mil（0.59944 mm）。原生 VIA 记录和 LCEDA 主钻带均保留了 234 个过孔的源孔径，通过上表各自的阈值。该差异说明用 SDK 数值查询约束与核验实际钻带应分别记录。

从仓库根目录运行以下命令。`--detail` 列出双方的孔 ID、槽端点偏差和孔径差；`--require` 可对指定比较取退出码。本案例的 `sourceToSdk` 返回 1，`sourceToLcedaPrimaryDrl` 返回 0。

```powershell
python evaluation/esp32_drill_review.py
python evaluation/esp32_drill_review.py --detail
python evaluation/esp32_drill_review.py --require sourceToLcedaPrimaryDrl
python -m unittest discover -s evaluation -p test_esp32_drill_review.py
python -m unittest discover -s tests -p "test_drill*.py"
```

在已缓存冻结源板和许可证、安装 LCEDA Pro 与本工程依赖的 Windows 主机上，`python evaluation/capture_esp32_drills.py --out <新目录>` 可新建隔离工程重新导出。新时间戳、session 和文件哈希单独留存。这里的位级摘要绑定已归档的一次现场读回。[采集器](../capture_esp32_drills.py) · [离线比较器](../esp32_drill_review.py)

OLIMEX 发布的硬件原始文件按该修订 Apache License 2.0 分发。压缩包内的 `upstream/LICENSE` 保留其原文，`upstream/` 文件保留上游字节。包内 `native/` 是 ChatElectra 通过 LCEDA 导入或导出的衍生工件。该专项只对 Rev D 钻孔覆盖给出结论，六板 R0/R1/R2 分数、全板 DRC、叠层和实物工艺仍按各自证据验收。[上游许可说明](https://github.com/OLIMEX/ESP32-POE/blob/deb38a377d50eadb04ddc7118a17a5ae58b1ee53/README.md#license)
