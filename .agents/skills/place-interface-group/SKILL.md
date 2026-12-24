---
name: place-interface-group
description: PCB 功能组试排、紧凑选型和双面布局。在嘉立创 EDA 预览位姿、改副本并核对真实焊盘。
---

# 元器件布局与接口试排

整板按[制造边界](../plan-pcb-fabrication/SKILL.md)和[布局流程](references/placement-workflow.md)先锁板框、安装孔、插拔面与锁定器件，再验证最密扇出。给走线留通道时读[布线风格](../pcb-routing-style/SKILL.md)。BGA、RF 与功率级按[对应资料](../lookup-pcb-knowledge/SKILL.md)确定关键几何。

## 选封装与排焊盘

先查[原厂示例](../pcb-routing-style/references/example-layout.md)。适用示例的器件、尺寸、封装和外围组合优先于旧图与小型化建议。换型须在授权范围内核对配对原理图和 PCB 的脚号、网络、极性、料号与容差。

| 可调整项 | 试排及淘汰条件 |
|---|---|
| 低功耗阻容 | 按[实际占地](references/placement-workflow.md#小封装和双面试排)比较英制 0402、0201、01005，核耐压、功耗降额、脉冲和装配 |
| 晶体与调试口 | [试移 SWD、BOOT 到板边](references/clock-debug.md)，再试同频小晶体与负载电容。核谐振模式、CL、ESR、C0、驱动、起振、温漂和脚位 |
| 去耦与稳压 | 高频旁路靠供电脚，按电压、温度、容差核有效容量、ESR 与稳定性。比较去耦地端到芯片地的整段实填铜 |
| 电源、保护和插接 | 依[电源设计](../design-power-supply/SKILL.md)核通流、钳位、散热、爬电、插拔和返修。贯通孔检查两面的占道 |

## 从原理图交叉选取功能组

在配对页逐页用 `sch_SelectControl.doSelectPrimitives`，由 `getAllSelectedPrimitives_PrimitiveId` 映射位号。核对工程和 PCB UUID 后用 `pcb_SelectControl.doCrossProbeSelect(refs, [], [], true, true)`，排除漏选、重号、未导入和跨页重复单元。

- 取实际器件 ID、坐标、锁定状态、焊盘中心与网名，含固定参照件。工作台用 `inspect_placement_group({session, boardId, refs})`，每批最多 32 件。官方桥接用 `inspectBoard` 和分页 `inspectRegion`。
- 按相同焊盘对比较可行候选。相邻去耦按脚序并排，LDO 输入和输出分列。上拉先试受控端直连，按键留操作空间。收发、串阻、缓冲与灯逐段核对，串阻两侧可能不同网。遇到外部驱动释放、接收端上拉时可[分两侧核电容与输入边沿](references/pullup-release.md)。敏感定时节点远离干扰源。
- 试排成组阻容时可[按目标焊盘量行列](references/passive-rows.md)，比较受控端的顺序、节距和偏移。结合试走判断是否需要翻转或错位。
- 检查本体、焊盘、丝印与装配边界。若成组交叉，按[脚序、角度和双面试排](../pcb-routing-style/references/layout-decisions.md)比较翻排、旋转或换面，核对 1 脚与镜像。距离和飞线只能预估，需试走后量实际线长、过孔与回流。

## 预览、写副本与验收

1. 位姿 `{id, x, y, rotation?}` 为绝对值，单位 mil 和度，右、上为正。确认基准板，保留固定角度。用 `previewPlacement({boardId, moves})` 预览。仅预览时到此停止。
2. 在授权范围内用同一 session、预览参数和稳定的 `requestId` 调 `applyPlacementCopy`。不同候选从同一源板分别建副本。仅用支持目标面的接口换面。底面旋转后若报告保护记录变化，可[核验原生位姿与附属属性](references/placement-delta.md)，保留失败回执。
3. 后续绑定 `copyBoardId`。重开后核器件 ID、各焊盘位姿与网络，比较锁定邻件、板框、参考铜和全板 DRC。旧线不随器件移动，新盘可能把旧线切段。核定受影响铜和飞线后，另做 [ECO](../replace-eco-traces/SKILL.md) 或[指定网布线](../route-selected-nets/SKILL.md)。

[实板改位并重开的例子](../../../tests/cases/eco-4l/bank/README.md)
