---
name: place-interface-group
description: PCB 功能组试排、选封装和双面布局。按实际焊盘预览绝对位姿，获准后写独立布局副本。改位后的旧铜替换另用 replace-eco-traces。
---

# 元器件布局与接口试排

整板按[制造边界](../plan-pcb-fabrication/SKILL.md)和[布局流程](references/placement-workflow.md)先锁板框、安装孔、插拔面与锁定器件，再验证最密扇出。给走线留通道时读[布线风格](../pcb-routing-style/SKILL.md)。BGA、RF 与功率级按[对应资料](../lookup-pcb-knowledge/SKILL.md)确定关键几何。

试排先按[实际出口和装配干涉](references/placement-checks.md)比较两侧通道与邻件。移动负载或旁路时按[取电顺序](../design-power-supply/references/return-paths.md)同时核原脚对和新近端。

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
- 按相同焊盘对比较可行候选。相邻去耦按脚序并排，LDO 输入和输出分列。上拉先试受控端直连，按键留操作空间。收发、串阻、缓冲与灯逐段核对，串阻两侧可能不同网。敏感定时节点远离干扰源。
- 重复通道按[目标焊盘量偏移和节距](references/passive-rows.md)。比较两端实际出线和回流。小偏差若能在盘内消化，先查移位是否真能减少盘外折点。
- 检查本体、焊盘、丝印与装配边界。MCU 成束绕行时，按[脚序、角度和双面试排](../pcb-routing-style/references/layout-decisions.md)比较可换脚序、顺逆 45° 等朝向、调试口与跳帽移边、小晶体和双面贴装。核对 1 脚与镜像，按关键路径和回流收紧可调板框。距离和飞线只能预估，需试走后量实际线长、过孔与回流。

## 预览、写副本与验收

允许工具筛选且有同面 `inspect_placement_group` 回读、矩形可动区和实测避让矩形时，可按[候选位姿筛选](references/placement-candidates.md)用指定焊盘对离线枚举。候选仍要交 `previewPlacement`，不代替 DRC 或写入。

1. 位姿 `{id, x, y, rotation?}` 为绝对值，单位 mil 和度，右、上为正。确认基准板，保留固定角度。用 `previewPlacement({boardId, moves})` 预览。普通版 0.10.1、私有版 0.16.1 起核预览的 `projectId`、`boardId`、`unit` 和 `axes` 与实盘回读一致。旧版本从活动文档和 `bridgeInfo` 补核。预览未检查碰撞或 DRC。仅预览时到此停止。
2. 在同一 session 和源板核实预览的 `moves`，授权后只传 `applyPlacementCopy({boardId,previewId,requestId})`。重试保留原请求 ID，源板或目标变化须重新预览。不同候选从同一源板分别建副本。仅用支持目标面的接口换面。
3. 核 `state=completed`、`verified=true`、`confirmedIds` 与移动清单一致，绑定 `copyBoardId`。该接口没有独立 `saved` 字段，部分完成或超时先查实际副本。重开后核器件 ID、各焊盘位姿与网络，比较锁定邻件、板框、参考铜和全板 DRC。旧线不随器件移动，新盘可能把旧线切段。核定受影响铜和飞线后，另做 [ECO](../replace-eco-traces/SKILL.md) 或[指定网布线](../route-selected-nets/SKILL.md)。

[实板改位并重开的例子](../../../tests/cases/eco-4l/bank/README.md)

用[原生记录复核](references/placement-delta.md)在**重铺前**查位姿之外的变化。移位后若飞线不变但间距报错，分开核对实填铜与焊盘所在层。在获准的配对副本重铺，另存前后证据，重开复查。重铺产生的铜形变化不属于单纯移位。
