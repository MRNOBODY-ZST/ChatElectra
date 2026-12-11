# TinyFPGA-BX 的三个 KiCad 铺铜区为什么只导入一个

LCEDA Pro 4.1.128 导入这份旧版 KiCad PCB 时，原样输入只落盘 In1.Cu 的 GND 区。将三个 `zone` 的 `tstamp` 从全零分别改为 1、2、3，其余字节完全保留，三个母区及其填充均落盘，冷重开后全板飞线从 2 条降为 0 条。保留全零时间戳，只把两个电源区移到 GND 之前，复现原样输入的结果。[磁盘清单与输入 SHA-256](report.json) · [独立可见窗口冷读](report.json.cold.json) · [逐条原生 POUR/POURED](report.json.copper.json.gz)

| 输入 | 实际变更 | 落盘母区，括号内为物理层 | 冷重开后的全部飞线 |
| --- | --- | --- | --- |
| original | 冻结源板，三区时间戳均为 0 | GND（In1.Cu） | +3V3 的 U1.C6–C8、H8–C8 |
| distinct-timestamps | 仅 3 个字节，0 基偏移 222169、258154、299098 | +1V2、+3V3（In2.Cu），GND（In1.Cu） | 0 |
| power-first | 完整区域块从 GND、+3V3、+1V2 调整为 +3V3、+1V2、GND | GND（In1.Cu） | 与 original 相同的两条 |

三臂是独立的 PCB 导入工程。采集器通过官方 MCP 在专用的新可见窗口注册临时导入扩展，用相同选项导入到三个不同目录。每臂在工程落盘后读取原生 PCB 文档，抽取全部母区及填充原文，再分别从各自的新可见会话打开。三个工程的 PCB UUID 恰好相同，因此同时按被打开的临时工程绝对路径及新 session 校验归属。三个项目 ID 各不相同。宿主中原有的 ChatElectra 0.6.1 回读到每板 45 个封装、70 网、4 个铜层、803 条线及 77 个过孔，飞线计算均为 active。

## 填充几何

修订臂有 3 对一一关联的 POUR/POURED。源板 GND、+3V3、+1V2 已缓存填充分别含 **1,269、1,438、91** 个顶点。对每个原生填充抽取实际的无描边实心路径，从原生 10 mil 绘图单位换算为 KiCad mm，反转 Y，并去掉宿主额外追加的闭合点。各填充与对应源多边形逐顶点、逐轴、逐顺序匹配，最大单轴误差均为 **1.26 nm**，小于宿主 5 位小数坐标的半个量化单位 1.27 nm。两个零时间戳对照保留的 GND 填充也通过同样检查。[几何复算](../../../../../review_tinyfpga_zone_import.py)

**重新铺铜有一项已知局限。** 逐点比较可编辑的母区轮廓，GND 的 4 个顶点、+1V2 的 12 个顶点全部保留。源 +3V3 则有 5 顶点的外轮廓与 12 顶点的内轮廓，嘉立创保存的唯一母区路径逐点等于第二条，第一条未出现在母区中。源板上这两条轮廓共同定义区域；已保存的 1,438 顶点填充包含外部铜区。冷重开可以复现 0 飞线。在配对副本上重新铺 In2.Cu 后，+3V3 填充从约 389.431922 mm² 缩至 6.128418 mm²，C6–C8 飞线重新出现，冷重开后 PCB DRC 为 18 项。[重铺的独立实机回执](../zone-refill/README.md)

此结果将这份固定设计中丢失两个电源区的诱因缩小到三处 zone 时间戳。原生转换器如何生成内部对象标识仍未知。仅用一个改变顺序的对照，尚未覆盖其他可能的顺序、重复的非零值、单独改变某一个时间戳、其他 KiCad 格式或宿主版本。此处比较的是已保存的填充与宿主电气连通，尚未比较制造光绘、压降、载流或实物。

## 复算

从仓库根目录运行以下两条离线命令。程序从固定 ZIP 独立重建各臂文件摘要，并核对原始铜记录、母子关联、顶点、冷读结果以及两条飞线在原始配对工程里的焊盘 ID。

```powershell
python evaluation/review_tinyfpga_zone_import.py
python -m unittest discover -s evaluation -p test_tinyfpga_zone_import.py
```

实机复跑使用一个新的输出文件名。缺省只采集磁盘记录；加 `--cold` 还会打开各自工程回读，对未取得的冷读保留 `unverified` 及原因。原版配对工程的焊盘、过孔及正宽度路径见同级几何研究。[实机脚本](../../../../../probe-tinyfpga-zone-import.mjs) · [原版 +3V3 铜路失因](../power-plane/README.md)

```powershell
node evaluation/probe-tinyfpga-zone-import.mjs ./zone-study-new.json --cold
```
