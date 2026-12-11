---
name: review-avr-decoupling
description: 按 AVR 封装引脚与指定电容检查供电、地返回和 AREF 支路，定位同层直线的共同端点或有限宽近端接触。用于核对去耦走线的实际段长、绕路与缺失证据。
---

# 沿实际铜线检查 AVR 去耦支路

## 这个 Skill 做什么

回答一个具体问题：**这只去耦电容到它负责的 MCU 电源引脚、地引脚，板上实际走了多长、经过哪些铜线。**

你提供“哪只电容的哪个焊盘对应 MCU 的哪个引脚”，工具 `companion/decoupling.py` 在板子的区域快照里找出连接两者的同层铜线序列，返回每条支路的线段 ID 和中心线长度。全程只读。

规则依据是 Microchip AN2519 第 5–6 页：去耦电容要靠近 MCU，每一对电源、地引脚都要有电容，AVCC 和 AREF 要单独去耦。要审 AN2519 的其他内容（RESET、编程接口、晶体），用 [review-avr-hardware](../review-avr-hardware/SKILL.md)。

## 工具能证明什么，不能证明什么

| 能证明 | 不能证明 |
|---|---|
| 两个焊盘之间存在一条**同层、首尾相接**的铜线序列 | 跨层过孔、铺铜、T 形接入形成的连接 |
| 这条序列的中心线长度（不含焊盘内部） | 回路电感、阻抗、噪声、电源纹波 |
| 经过哪些线段 ID，可以在画布上定位 | 这个长度“合不合格”。AN2519 没有给长度阈值，工具也没有 |

返回 `unknown` 的意思是“这种方法没找到”，不是“没有连通”。

## 第 1 步：确定器件和引脚对应

1. 确认 MCU 的完整料号、封装，以及本板的参考电压配置（AREF 是否外接）。
2. 从**器件数据手册**查出该封装的每个 VCC、AVCC、GND、AREF 引脚号。
3. 对照 BOM 和原理图，写出每只电容对应哪一对引脚、电容的哪个焊盘接哪个网。

注意：AVCC 和 VCC 可能在同一个网上，仍要按物理引脚逐个核对。没有明确对应关系的地引脚不要硬配，留为未指定。

需要引用 AN2519 原文时，通过 `chatelectra_knowledge` 的 `kb_search` 在 `avr-decoupling` 范围查询。

## 第 2 步：写引脚对应表

一个 JSON 文件，格式如下。`supply` 是供电或 AREF 支路，`return` 是地返回支路，`return` 可以省略。

```json
{
  "ic": "U1",
  "capacitors": [
    {"ref": "C1",
     "supply": {"icPin": "4", "capacitorPin": "1", "net": "VCC"},
     "return": {"icPin": "3", "capacitorPin": "2", "net": "GND"}},
    {"ref": "C3",
     "supply": {"icPin": "18", "capacitorPin": "1", "net": "VCC"}}
  ]
}
```

[完整示例](../../../tests/cases/mcu-2l/decoupling-pins.json)

## 第 3 步：取板子快照

1. 在指定 session 用 `bridgeInfo` 和 `inspectBoard` 确认当前 PCB，记下 PCB UUID。
2. 用快照脚本取 MCU 和这些电容所在区域的原生对象。`--bounds` 是 mil 矩形，要把 MCU 和所有相关电容都框进去。`--out` 必须是新文件。

```powershell
node extension/scripts/board-snapshot.mjs --session <session> --board <PCB-UUID> --bounds <left,bottom,right,top> --out ./region.json
```

脚本打印的 JSON 里有 `boardId` 和 `revision`，下一步要用。

## 第 4 步：运行追踪

从仓库根目录运行：

```powershell
python companion/decoupling.py region.json pins.json --board <PCB-UUID> --revision <revision>
```

## 第 5 步：读结果

每只电容的每条支路有一个 `status`：

| `status` | 含义 | 你该做什么 |
|---|---|---|
| `observed` | 找到了同层铜线序列 | 报告 `sourcePadId`、`capacitorPadId`、`layer`、`lineIds` 和 `traceCenterlineMil` |
| `unknown` | 没找到，原因在 `reason` | 按下面的排查顺序继续查，不要直接下结论 |

每条支路还有 `centerDistanceMil`，是两个焊盘中心的直线距离。把它和 `traceCenterlineMil` 放在一起看：走线长度明显大于直线距离，说明这条支路绕了路，值得在画布上复核。

### `unknown` 时按这个顺序排查

1. **快照范围**：`--bounds` 有没有把整条路径框进去。
2. **近端接触**：两段同网同层直线的端点很近但不重合。在命令后追加 `--endpoint-copper` 重跑，工具会检查一条有限宽线是否包含另一条线的线端。结果里看 `steps`，分别报告 `traceCenterlineMil` 和 `contactDistanceNm`。
3. **T 形接入、过孔、铺铜**：这些不在工具的覆盖范围内。用 `inspectNet` 读该网的全部几何，用 `locateObject` 定位到原板查看。检查过孔时核对网名、中心、孔径和类型。
4. **焊盘形状**：工具只用矩形、椭圆、长圆形 SMD 焊盘的内切圆来证明线端接入。其他形状或通孔焊盘会返回 `unknown`。

两个坐标挨得近，或不同层的图形在平面投影上重合，都**不能**当作连接的证据。

有同版本的制造输出时，可以用 Gerber 笔画和钻孔独立复核。

## 第 6 步：回报

按电容逐只列出：

| 电容 | 支路 | MCU 引脚 → 电容焊盘 | 状态 | 走线中心线 | 焊盘中心直线距离 | 线段 ID |
|---|---|---|---|---|---|---|
| C1 | 供电 | U1.4 → C1.1 | observed | 118.55 mil | 98.06 mil | `ba72…`、`429f…` 等 |
| C2 | 供电 | U1.6 → C2.2 | unknown | — | 123.65 mil | 原因：未找到首尾相接的同层线段序列 |

再写明三点：

1. 哪些支路绕路明显，给出比值和位置。
2. 哪些是 `unknown`，已经排查到第几步，还可能是什么连接方式。
3. 结论的边界：这是同层铜路径的几何核对，不是去耦效果的验证；原文和工具都没有合格长度阈值。

[可独立重放的 MCU 案例](../../../tests/cases/mcu-2l/decoupling/README.md) · [C2 支路的近端接触实测与制造复算](../../../tests/cases/mcu-2l/decoupling/A2.md) · [知识库与厂商出处](../../../knowledge/README.md)
