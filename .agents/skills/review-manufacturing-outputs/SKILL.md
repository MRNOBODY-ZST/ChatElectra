---
name: review-manufacturing-outputs
description: 复核嘉立创专业版两层板的 BOM、贴片表、Gerber 和主钻带。适用于逐位检查料号与装配位姿，逐孔核对 EAGLE 或 KiCad 导入的孔心、孔径、槽孔、重复过孔和 SDK 读数，以及检查镜像焊盘或支柱孔的顶底阻焊开窗。
---

# 核对两层板的制造交付

### 核对装配清单

确认要交付的工程、最终 PCB UUID、装配变体和导出单位。以同一装配版本已确认的独立 BOM 为基准，保留输入来源。装配检查器适配 LCEDA Pro 4.1.128 的双层、公制导出和绝对坐标圆孔钻带。含 DNP、镜像原点或板厂专用旋转规则的装配项需要补充相应输入；连接器槽孔可用下面的逐孔流程复核。

1. 在指定 session 中调用 `bridgeInfo`、`inspectBoard`，确认正在查看最终保存重开的 PCB。在该标签页执行下方第一条命令，采集各器件原生参考位置、面、角度和非金属化圆孔。快照前后应为同一设计修订。
2. 从同一版 PCB 导出 Gerber ZIP、公制贴片表和 BOM，分别放在同一目录的 `gerber.zip`、`pick-and-place.csv` 和 `eda-bom.csv`。独立批准清单的列为 `Designator,Manufacturer part,Footprint`，每个位号一行。运行第二条命令。
3. 逐位核对组装 BOM 行数量、精确位号集合、料号和封装。贴片表用 Ref X/Y 与 PCB 原生参考点比较，记录面、转角以及 0.001 mm 的导出舍入容差。钻孔对照在相同坐标系核对孔心和直径。若失败，列出不一致的位号或文件，重新核对原点、变体和导出版本。
4. 回报板号、文件哈希、顶底铜和板框检查、核对的器件与非金属化孔数；说明还需要板厂核验的最小孔径、叠层、阻焊及实物旋转。钻带中 PTH 的记录数可能包含独立过孔钻文件；总数不作为唯一孔位计数。需要查工具和已测案例出处时使用[本地知识库](../lookup-pcb-knowledge/SKILL.md)。

```powershell
node extension/scripts/assembly-snapshot.mjs --session <session> --board <pcb-uuid> --out ./assembly-board.json
python companion/manufacturing.py ./exports --bom ./approved-bom.csv --board ./assembly-board.json
```

### 逐孔核对制造钻带

拿到同一修订的 KiCad 板和制造导出后，选主 PTH 与主 NPTH 两份文件。按导出设置指定板原点或辅助原点，按钻带末位精度选择每轴和刀径的数值容差。旧版 KiCad PCB（版本 4 或 20171130）的通孔、圆焊盘孔、直槽，可与 KiCad 十进制英寸或 LCEDA 十进制公制钻带对照。圆孔看刀心和直径，直槽看两个刀心端点、刀宽和镀层。输出中的未建模、重复、歧义及缺失项都保留双方 ID 供查证。

```powershell
python evaluation/check_kicad_drills.py board.kicad_pcb board-PTH.drl board-NPTH.drl --origin board --tolerance-mm 0.00127
python evaluation/esp32_drill_review.py --detail
python knowledge/kb.py show holdout.esp32-poe-drills
```

第一条示例的 0.00127 mm 对应英寸四位小数的半末位。LCEDA 的过孔专用清单可能与主 PTH 重叠，要逐孔证明相同位置与刀径，再汇报物理孔数。遇到 SDK 与钻带不一致时，沿同一图元 ID 核对原生 VIA 记录与制造刀号；同时保留 SDK 回读和实际 DRL 的结论。[ESP32-PoE Rev D 固定实测与重复钻孔复算](../../../evaluation/esp32-poe-drills/README.md)

EAGLE 双层 XML 单板可使用同一个命令，把输入换为 `board.brd`，选择 `--origin board`，并确认制造导出使用同向 XY 和零偏移。焊盘孔按封装局部坐标、旋转及镜像放置配准；封装的 `hole` 也要计入。若来料是拼板钻带，先取得与单板对应的导出或已知拼板变换。运行 `python evaluation/qwiic_drill_review.py --detail` 可逐孔追溯 Qwiic 两个单板工程，查表时用 `kb_show({id:"holdout.qwiic-twist-drills"})`。[Qwiic 单板制造与 SDK 回读](../../../evaluation/qwiic-twist-drills/README.md)

工程师要复核样板 A 的整板制造图连通时，在冻结运行目录上执行 `python evaluation/mcu_plot_connectivity.py <运行目录>`。查看 `actualGroups`、`orphanCopperComponents` 和 `probeAliases`，逐组区分已归网端子、未用单脚与飞针表自动网名。该入口需要随档的 A 板引脚规格、源板焊盘快照、移动回执和终板贴装位姿。[两份终板复算与故障注入](../../../tests/cases/mcu-2l/README.md#从终板制造图复算全部网络)

若需要回答 Qwiic 某个镀孔顶底层的焊环，运行 `python evaluation/qwiic_land_review.py --detail`，以主钻带和完整层图查对应孔盘。圆盘最窄环宽为外半径减去刀半径和圆心偏移。遇到局部负极性清铜或邻孔相交时先核实图像覆盖。该结果采用绘图与钻刀标称几何。[Qwiic 四份层图与三个地脚的复算](../../../evaluation/qwiic-twist-drills/annular-rings.md)

### 核对阻焊开窗

遇到 EAGLE 封装中的 `stop="no"`，检查位号、镜像变换和 29/30 层手绘图形。先按图层功能、文件极性、原点和钻带对准两张制造图；拼板参考需配准到同一个单元。按绘制顺序组合圆闪、圆弧和区域后，分别量取钻孔圆盘内与钻孔外的开窗。整板比较时，裁剪到同一板框，分别报告少开和多开面积。

在 Qwiic Twist 冻结样板上，`python evaluation/qwiic_mask_review.py --detail` 可复算 J7、镜像编码器 SW1 和四个支柱孔的两面结果。离线查询使用 `kb_show({id:"holdout.qwiic-mask-openings"})`。工程报告应注明所选测区半径、参考版本和显式外径处理阶段。油墨对位与实物可焊性另行取证。[原厂拼板、单孔测区与独立 KiCad 对照](../../../evaluation/qwiic-twist-drills/mask-review/README.md)
