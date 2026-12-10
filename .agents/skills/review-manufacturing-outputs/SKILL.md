---
name: review-manufacturing-outputs
description: 对照嘉立创专业版两层板的 BOM、贴片表、Gerber 与钻孔输出，逐位核对料号、封装、贴片面、转角与参考点，逐孔核对非金属化圆孔。用于已有制造导出和装配清单的交付复核。
---

# 核对两层板的制造交付

确认要交付的工程、最终 PCB UUID、装配变体和导出单位。以同一装配版本已确认的独立 BOM 为基准，保留输入来源。该检查器适配 LCEDA Pro 4.1.128 的双层、公制导出和绝对坐标圆孔钻带。源文件包含 DNP、槽孔、镜像原点、板厂专用旋转规则或另一种钻带格式时，将相应项转交对应的装配或 CAM 核查流程。

1. 在指定 session 中调用 `bridgeInfo`、`inspectBoard`，确认正在查看最终保存重开的 PCB。在该标签页执行下方第一条命令，采集各器件原生参考位置、面、角度和非金属化圆孔。快照前后应为同一设计修订。
2. 从同一版 PCB 导出 Gerber ZIP、公制贴片表和 BOM，分别放在同一目录的 `gerber.zip`、`pick-and-place.csv` 和 `eda-bom.csv`。独立批准清单的列为 `Designator,Manufacturer part,Footprint`，每个位号一行。运行第二条命令。
3. 逐位核对组装 BOM 行数量、精确位号集合、料号和封装。贴片表用 Ref X/Y 与 PCB 原生参考点比较，记录面、转角以及 0.001 mm 的导出舍入容差。钻孔对照在相同坐标系核对孔心和直径。若失败，列出不一致的位号或文件，重新核对原点、变体和导出版本。
4. 回报板号、文件哈希、顶底铜和板框检查、核对的器件与非金属化孔数；说明还需要板厂核验的最小孔径、叠层、阻焊及实物旋转。钻带中 PTH 的记录数可能包含独立过孔钻文件；总数不作为唯一孔位计数。需要查工具和已测案例出处时使用[本地知识库](../lookup-pcb-knowledge/SKILL.md)。

```powershell
node extension/scripts/assembly-snapshot.mjs --session <session> --board <pcb-uuid> --out ./assembly-board.json
python companion/manufacturing.py ./exports --bom ./approved-bom.csv --board ./assembly-board.json
```
