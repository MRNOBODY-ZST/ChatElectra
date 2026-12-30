---
name: review-avr-decoupling
description: 只读追踪 AVR 电源、地和 AREF 到指定电容焊盘的同层铜路径，核对绕行和近端接触。
---

# 沿实际铜线检查 AVR 去耦支路

Microchip AN2519 第 5–6 页按物理电源和地引脚对检查去耦，AVCC、AREF 单独核对。完整电路见 [AVR 硬件审查](../review-avr-hardware/SKILL.md)。本工具只测同层路径，不能证明去耦效果、噪声、阻抗或回路电感。

旁路分工、换层或地岛存疑时，按[入口与局部供回程](../design-power-supply/references/return-paths.md)分开复核。

## 建立支路并取证

1. 核对 MCU 料号、封装引脚表、AREF 配置、BOM 和网表。VCC 与 AVCC 即使同网也逐脚对应。用[引脚映射示例](../../../tests/cases/mcu-2l/decoupling-pins.json)编写 `pins.json`。按 `ic`、`capacitors[].ref` 指定位号，在 `supply`（含 AREF）和 `return` 中分别填 `icPin`、`capacitorPin`、`net`。地引脚不明确时省略 `return`，列为未核。
2. 用 `bridgeInfo`、`inspectBoard` 确认 session 和 PCB UUID。矩形应覆盖整条路径，输出用新文件。首坐标为负数时保持单个参数，如 `--bounds=-10,1,2,3`。下列第二条命令用第一条回读的 `boardId` 和 `revision`，从仓库根目录运行。

```text
node extension/scripts/board-snapshot.mjs --session <session> --board <PCB-UUID> --bounds=<left,bottom,right,top> --out ./region.json
python companion/decoupling.py region.json pins.json --board <PCB-UUID> --revision <revision>
```

## 判读

- `observed` 时按电容和支路给 `sourcePadId`、`capacitorPadId`、层、`lineIds`、`traceCenterlineMil` 与 `centerDistanceMil`。前者不含焊盘内长度。线长明显超出直距时给出比值并定位复查，AN2519 未给长度阈值。
- `unknown` 仅说明此方法未找到。查 `reason` 和快照边界，再加 `--endpoint-copper` 核同层有限线宽的线端接触。按 `steps` 分列线长与 `contactDistanceNm`。仅支持矩形、椭圆、长圆形 SMD 焊盘内切圆，通孔和其他形状另查。
- T 形接入、过孔、铺铜要另用 `inspectNet` 取完整几何，`locateObject` 查实物位置、网、孔径和孔型。不能仅以坐标接近、异层投影或 `unknown` 判通断。可用同版 Gerber 和钻孔复核，并列出未核项。

[MCU 重放案例](../../../tests/cases/mcu-2l/decoupling/README.md) · [C2 近端接触与制造复算](../../../tests/cases/mcu-2l/decoupling/A2.md) · [知识库](../../../knowledge/README.md)范围 `avr-decoupling`
