# 固定样板与逐项复算

## 逐孔核对

| 命令 | 内容 |
|---|---|
| `python evaluation/esp32_drill_review.py --detail` | ESP32-PoE Rev D 固定实测与重复钻孔复算。知识卡 `python knowledge/kb.py show holdout.esp32-poe-drills`。[说明](../../../../evaluation/esp32-poe-drills/README.md) |
| `python evaluation/qwiic_drill_review.py --detail` | Qwiic 两个单板工程逐孔追溯。知识卡 `kb_show({id:"holdout.qwiic-twist-drills"})`。[说明](../../../../evaluation/qwiic-twist-drills/README.md) |

## A 板与 Qwiic 的铜形

### 样板 A 的整板连通

在冻结运行目录上执行：

```powershell
python evaluation/mcu_plot_connectivity.py <运行目录>
```

看 `actualGroups`、`orphanCopperComponents`、`probeAliases`，逐组区分：已归网的端子、未用的单脚、飞针表自动生成的网名。

这个入口需要随档的 A 板引脚规格、源板焊盘快照、移动回执和终板贴装位姿。[两份终板复算与故障注入](../../../../tests/cases/mcu-2l/README.md#从终板制造图复算全部网络)

### 某个镀孔的顶底层焊环（Qwiic）

```powershell
python evaluation/qwiic_land_review.py --detail
```

用主钻带和完整层图查对应孔盘。

**圆盘最窄环宽 = 外半径 − 刀半径 − 圆心偏移。**

遇到局部负极性清铜或邻孔相交时，先核实图像覆盖。结果采用绘图和钻刀的**标称**几何。[Qwiic 四份层图与三个地脚的复算](../../../../evaluation/qwiic-twist-drills/annular-rings.md)

## 镜像开窗

Qwiic Twist 冻结样板：`python evaluation/qwiic_mask_review.py --detail` 复算 J7、镜像编码器 SW1 和四个支柱孔的两面结果。离线查询 `kb_show({id:"holdout.qwiic-mask-openings"})`。[原厂拼板、单孔测区与独立 KiCad 对照](../../../../evaluation/qwiic-twist-drills/mask-review/README.md)
