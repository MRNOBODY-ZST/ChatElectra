---
name: review-manufacturing-outputs
description: 复核嘉立创专业版两层板的 BOM、贴片表、Gerber 和主钻带。适用于逐位检查料号与装配位姿，逐孔核对 EAGLE 或 KiCad 导入的孔心、孔径、槽孔、重复过孔和 SDK 读数，以及检查镜像焊盘或支柱孔的顶底阻焊开窗。
---

# 核对两层板的制造交付文件

## 这个 Skill 做什么

发给板厂和贴片厂的文件（BOM、贴片坐标、Gerber、钻带）要和 EDA 里的设计一致。这个 Skill 用独立的检查脚本逐项核对。全程只读。

先对照[项目制造记录](../plan-pcb-fabrication/SKILL.md)核对板号、板厂、特殊工艺和订单限制。两层板可运行[过孔预检](../plan-pcb-fabrication/scripts/screen.py)，用钻带、两面铜及阻焊开窗复核命中项。没有订单证据时分开报告文件一致性、接单风险及免费资格。

按要核对的内容选一节：

| 要核对什么 | 用哪一节 |
|---|---|
| BOM 的位号、料号、封装；贴片表的坐标、面、角度 | [A 装配清单](#a-装配清单) |
| 钻带里每个孔的位置、孔径、槽孔、重复孔 | [B 钻带](#b-逐孔核对钻带) |
| 整板制造图的连通、某个孔的焊环 | [C 连通与焊环](#c-制造图连通与焊环) |
| 阻焊开窗（尤其镜像焊盘、支柱孔） | [D 阻焊开窗](#d-阻焊开窗) |
| 背面文字的方向、脚序和极性 | [E 双面丝印](#e-双面丝印) |

## 适用范围

- LCEDA Pro 4.1.128，**两层板**。
- 公制导出，绝对坐标，圆孔钻带。

下面这些需要用户补充相应输入，否则检查器覆盖不到：DNP（不贴）项、镜像原点、板厂专用的旋转规则。

## A. 装配清单

**1. 确认交付对象**

确认要交付的工程、最终 PCB UUID、装配变体和导出单位。准备一份**同一装配版本、已确认的独立 BOM** 作基准，保留它的来源。

**2. 采集板上实际位姿**

在指定 session 调 `bridgeInfo`、`inspectBoard`，确认看的是**最终保存并重开**的 PCB。在该标签页运行：

```powershell
node extension/scripts/assembly-snapshot.mjs --session <session> --board <pcb-uuid> --out ./assembly-board.json
```

它采集各器件的原生参考位置、面、角度，以及非金属化圆孔。快照前后应是同一个设计修订。

**3. 导出制造文件**

从同一版 PCB 导出，放在同一个目录，文件名固定：

| 文件 | 内容 |
|---|---|
| `gerber.zip` | Gerber 压缩包 |
| `pick-and-place.csv` | 公制贴片表 |
| `eda-bom.csv` | EDA 导出的 BOM |

独立批准的清单另存一份，列为 `Designator,Manufacturer part,Footprint`，每个位号一行。

**4. 运行检查**

```powershell
python companion/manufacturing.py ./exports --bom ./approved-bom.csv --board ./assembly-board.json
```

**5. 逐位核对**

| 项 | 核对什么 |
|---|---|
| BOM | 行数量、精确的位号集合、料号、封装 |
| 贴片表 | Ref X/Y 与 PCB 原生参考点比较；面；转角。导出舍入容差 0.001 mm |
| 钻孔 | 在同一坐标系里核对孔心和直径 |

失败时：列出不一致的位号或文件，重新核对原点、变体和导出版本。

**6. 回报**

板号、各文件哈希、顶底铜和板框的检查结果、核对的器件数和非金属化孔数。

另外写明仍需**板厂**核验的内容：最小孔径、叠层、阻焊、实物旋转。

注意：钻带里 PTH 的记录数可能包含独立的过孔钻文件，**总数不能当作唯一孔位数**。

工具和已测案例的出处可查[本地知识库](../lookup-pcb-knowledge/SKILL.md)。

## B. 逐孔核对钻带

**输入**：同一修订的源板文件，以及主 PTH、主 NPTH 两份钻带。

**两个要先定的参数**：

- **原点**：按导出设置指定板原点或辅助原点。
- **容差**：按钻带末位精度选每轴和刀径的数值容差。例：`0.00127` mm 对应英寸四位小数的半个末位。

### KiCad 板

```powershell
python evaluation/check_kicad_drills.py board.kicad_pcb board-PTH.drl board-NPTH.drl --origin board --tolerance-mm 0.00127
```

支持旧版 KiCad PCB（版本 4 或 20171130）的通孔、圆焊盘孔、直槽，可对照 KiCad 十进制英寸或 LCEDA 十进制公制的钻带。

| 孔型 | 比较什么 |
|---|---|
| 圆孔 | 刀心、直径 |
| 直槽 | 两个刀心端点、刀宽、镀层 |

输出里的未建模、重复、歧义、缺失项都保留双方的 ID 供查证。

### EAGLE 板

同一个命令，把输入换成 `board.brd`，选 `--origin board`，并确认制造导出用的是同向 XY 和零偏移。

- 焊盘孔按封装的局部坐标、旋转和镜像放置来配准。
- 封装里的 `hole` 也要计入。
- 来料是**拼板**钻带时，先取得与单板对应的导出，或已知的拼板变换。

### 两个容易错的地方

- **重复孔**：LCEDA 的过孔专用清单可能与主 PTH 重叠。要逐孔证明位置和刀径相同，再汇报物理孔数。
- **SDK 与钻带不一致**：沿同一个图元 ID 核对原生 VIA 记录和制造刀号。SDK 回读和实际 DRL 的结论**都保留**，不要只报一个。

### 可重放的案例

| 命令 | 内容 |
|---|---|
| `python evaluation/esp32_drill_review.py --detail` | ESP32-PoE Rev D 固定实测与重复钻孔复算。知识卡 `python knowledge/kb.py show holdout.esp32-poe-drills`。[说明](../../../evaluation/esp32-poe-drills/README.md) |
| `python evaluation/qwiic_drill_review.py --detail` | Qwiic 两个单板工程逐孔追溯。知识卡 `kb_show({id:"holdout.qwiic-twist-drills"})`。[说明](../../../evaluation/qwiic-twist-drills/README.md) |

## C. 制造图连通与焊环

### 样板 A 的整板连通

在冻结运行目录上执行：

```powershell
python evaluation/mcu_plot_connectivity.py <运行目录>
```

看 `actualGroups`、`orphanCopperComponents`、`probeAliases`，逐组区分：已归网的端子、未用的单脚、飞针表自动生成的网名。

这个入口需要随档的 A 板引脚规格、源板焊盘快照、移动回执和终板贴装位姿。[两份终板复算与故障注入](../../../tests/cases/mcu-2l/README.md#从终板制造图复算全部网络)

### 某个镀孔的顶底层焊环（Qwiic）

```powershell
python evaluation/qwiic_land_review.py --detail
```

用主钻带和完整层图查对应孔盘。

**圆盘最窄环宽 = 外半径 − 刀半径 − 圆心偏移。**

遇到局部负极性清铜或邻孔相交时，先核实图像覆盖。结果采用绘图和钻刀的**标称**几何。[Qwiic 四份层图与三个地脚的复算](../../../evaluation/qwiic-twist-drills/annular-rings.md)

## D. 阻焊开窗

典型问题：EAGLE 封装里的 `stop="no"`、镜像放置的焊盘、手绘在 29/30 层的阻焊图形。

步骤：

1. 检查位号、镜像变换和 29/30 层的手绘图形。
2. 按图层功能、文件极性、原点和钻带把两张制造图对准。拼板参考要配准到同一个单元。
3. 按绘制顺序组合圆闪、圆弧和区域。
4. 分别量**钻孔圆盘内**和**钻孔外**的开窗。
5. 整板比较时裁剪到同一板框，分别报告**少开**和**多开**的面积。

Qwiic Twist 冻结样板：`python evaluation/qwiic_mask_review.py --detail` 复算 J7、镜像编码器 SW1 和四个支柱孔的两面结果。离线查询 `kb_show({id:"holdout.qwiic-mask-openings"})`。[原厂拼板、单孔测区与独立 KiCad 对照](../../../evaluation/qwiic-twist-drills/mask-review/README.md)

报告里注明：所选测区半径、参考版本、显式外径的处理阶段。

**油墨对位和实物可焊性不在这个检查里**，要另行取证。

## E. 双面丝印

1. 用同一次导出的板框、钻孔、顶底丝印和对应阻焊开窗配准。从元件面看顶层，将底层整组图形沿板的竖直中线翻转一次，得到从背面看的视图。查看器已切到背面时保留它的翻转。
2. 在背面读一段非对称文字，再从方焊盘开始，逐脚对照接插件网表。重点检查电源正负极、调试脚序和跳帽两端。文字能正读、标注能对应焊盘，两项分别核对。
3. LCEDA Pro 4.1.128 的底层字符串已有图层方向处理。L3 通过 API 创建底层字符串时，额外开启 `mirror` 会使背面文字反读。以导出 GBO 的背面视图为准，跨版本先验证一处文字。
4. 量两面丝印与对应开窗的交叠面积和最小间距，区分接口伸出板框的外形线与板内标注。修改后重新导出，再核对图层、脚序和间距。

## 回报

1. 板 UUID、修订、各文件的哈希。
2. 用的原点和容差。
3. 逐项的不一致：位号、孔 ID、位置、数值。
4. 未建模、重复、歧义、缺失项。
5. 仍需板厂或实物核验的内容。
