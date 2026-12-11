# 在配对副本上实测 In2.Cu 重新铺铜

**三处时间戳修正可以恢复初次导入的填充，但其 +3V3 可编辑母区仍缺少外轮廓。在本板重新铺 In2.Cu 会引入电源断连。** 将已验证的配对 ZIP 解压到独立临时目录，用官方 stdio MCP 打开专用可见窗口。在全板飞线为 0、DRC 为 16 的状态下，只调用 `pcb_PrimitivePour.rebuildCopperRegionsByLayer(16)` 并保存。另开新的可见 session 冷读同一副本后，U1.C6–U1.C8 之间出现一条 +3V3 飞线，完整 PCB DRC 为 18。冻结的未重铺原包可以单独下载。[实机完整回执](visible.json.gz) · [未重铺的配对工程 ZIP](../zone-paired/TinyFPGA-BX-zone-pair.zip) · [源板与母区轮廓差异](../zone-import/README.md)

| 网，物理层 | 保存前的填充图形面积（mm²） | 强制重铺、保存并冷重开（mm²） | 变化 |
| --- | ---: | ---: | --- |
| +3V3，In2.Cu (16) | 389.431922 | 6.128418 | 填充缩小约 383.303503 mm²，冷读出现 C6–C8 飞线 |
| +1V2，In2.Cu (16) | 35.752948 | 40.816622 | 重铺后有一个外轮廓和两个反向圆孔轮廓 |
| GND，In1.Cu (15) | 451.662651 | 451.662651 | 保存前后该网的整份填充载荷相同 |

三个母区的原生 POUR 载荷全部保持。+3V3 的母区只有原板第二条 12 顶点内轮廓，原板第一条 5 顶点外轮廓在导入时未进入原生母区。初次导入的 POURED 中却保留了源板已计算的外部铜区。重铺后两个 In2.Cu 填充载荷均改变。表中面积来自原生无描边实心图形，将 10 mil 绘图单位换算为毫米，对直边用有向多边形面积，对 ARC 加入带方向的圆弓形面积，按绕向扣除孔。该面积度量仅含 POURED 记录所描述的区域；未合并走线与焊盘，也未扣除另外输出的钻带。

三次读取均以同一 PCB `4c0da7f255d54216` 与配对 Board 为目标。宿主 LCEDA Pro 4.1.128，已安装 ChatElectra 0.6.1。开始时和冷重开均读到 45 个封装、70 个网、4 个铜层、803 条走线和 77 个过孔。新增的两条顶层 No Connection 分别指向 C6 的 `ie0ie33` 和 C8 的 `ie0ie35`。原有 16 条 DRC 全部保留。原版丢失整个内层电源面时，H8–C8 也有一条飞线；在这份重铺副本里实际只观察到 C6–C8 一条。[原版两根飞线的几何核对](../power-plane/README.md)

第一次关闭时保存的原生 PCB 和第二次冷重开的磁盘 PCB SHA-256 均为 `3695426b2e8c3c9a9f8d97bdc2082cc3b6ff6b1b7d9bcd192b309a3079f0297a`。冷读的全部飞线、母区、关联子区域数量、完整 DRC 叶子，与保存后的同会话读取一致。尚未验证用于反复编辑和重铺的源轮廓转换、制造输出或实物供电。本例可用于演示导入与定位故障，后续 PCB 改版须先恢复可编辑母区再验收重铺结果。

## 重放

在仓库根目录运行。离线检查器会复核归档来源、起始 PCB 原文、重铺后原生轮廓、逐叶 DRC 差异和独立冷读。最后一条命令会创建另外一份临时解压工程，再生成新的实机回执。

```powershell
python evaluation/review_tinyfpga_zone_refill.py
python -m unittest discover -s evaluation -p test_tinyfpga_zone_refill.py
$paired = 'evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/zone-paired'
node evaluation/probe-tinyfpga-zone-refill.mjs $paired ./zone-refill-new.json.gz
```
