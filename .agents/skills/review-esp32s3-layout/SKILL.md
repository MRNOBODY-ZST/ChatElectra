---
name: review-esp32s3-layout
description: 按乐鑫《ESP Hardware Design Guidelines》固定版本，只读审查 ESP32-S3 芯片或模组的 PCB 布局。覆盖叠层、电源与去耦、外置晶振、RF 与天线、Flash/PSRAM、UART0、原生 USB、SDIO、触摸和模组摆放，逐条给出板上实测、原文出处和还缺的资料。
---

# 审查 ESP32-S3 的 PCB 布局

## 这个 Skill 做什么

把乐鑫 PCB 布局指南里对 ESP32-S3 生效的每一条建议，对照到当前板子的实际铜、器件和过孔上，输出一张“条目 → 板上实测 → 结论 → 出处”的表。全程只读，不改板。

完整的逐条检查表在 [references/esp32s3-pcb-layout.md](references/esp32s3-pcb-layout.md)。**开始审查前先读它**，本文件只讲流程。

## 什么时候不要用

| 情况 | 去哪里 |
|---|---|
| 芯片是 ESP32、ESP32-C3、ESP32-C6 等其他型号 | 数值不同，不能套用。告诉用户本库只固定了 ESP32-S3 的取值。 |
| USB 线接的是 CP2102N、CH340 等外置桥接芯片 | 查该桥接芯片自己的资料。本 Skill 的 USB 条目只管芯片原生 USB。 |
| 用户要你动手改位或重布 | 先用本 Skill 出审查结论，再转到 [place-interface-group](../place-interface-group/SKILL.md) 或 [route-selected-nets](../route-selected-nets/SKILL.md)。 |
| 要查启动模式、Strapping 引脚、上电时序 | 那是原理图检查表，不在本 Skill 范围内。 |

## 第 1 步：确认审的是什么

在读板之前先弄清四件事，缺哪件就问用户，不要猜。

1. **器件身份**：完整料号和封装。是裸芯片（如 ESP32-S3R8）还是模组（如 ESP32-S3-WROOM-1）。
2. **审哪些主题**：用户点名的主题，或“全部”。主题对应检查表的 A–K 节。
3. **网络对应**：哪个网是 USB D+/D−、XTAL_P/XTAL_N、U0TXD/U0RXD、SDIO_CLK 等。从原理图的引脚号确认，不要只凭网名。
4. **板版本**：审的是哪个 session 的哪块 PCB。

模组内部的晶振、RF 匹配、Flash 走线已经由乐鑫做好，这些条目对用模组的底板标“不适用”。底板要审的是 J 节（模组摆放）、B 节的供电入口，以及 F、G、H、I 节的外部接口。

## 第 2 步：读板

按项目约定先绑定 session 和 PCB UUID，后面每次调用都传回这个 UUID。

| 要回答的问题 | 调用 | 看返回里的什么 |
|---|---|---|
| 这块板有几层、器件在哪 | `inspectBoard` | 铜层清单；器件的 ID、位号、坐标、所在层 |
| 某个网走了哪些层、多宽、有没有过孔 | `inspectNet({boardId, net})` | 每段线的层、线宽、端点；过孔列表。沿 `cursor` 取完 |
| 某块区域里各层有什么 | `inspectRegion({boardId, bbox, layers?, includePourState:true})` | 区域内图元的网络、层、包围盒；铺铜边框与填充状态。沿 `cursor` 取完 |
| 这个网的规则线宽和间距 | `inspectNetRules({boardId, net})` | 标称线宽、间距、所属差分对 |
| 想看一眼画面 | 工作台 `capture_board_view({session, boardId})` | 当前画布图像，只作辅助，结论以图元为准 |

坐标单位是 mil。原文用 mm 的地方先换算（1 mm = 39.37 mil）。

走线长度 = 该网所有线段长度之和。距离要写清两端的基准，例如“晶振 Y1 焊盘 1 中心到 U1 第 28 脚焊盘中心”。

## 第 3 步：逐条对照

对用户要审的每一节，打开检查表里对应的表格，一行一行过。每一行给出四种结论之一：

| 结论 | 含义 |
|---|---|
| **满足** | 板上实测符合原文要求，并且你能指出具体图元。 |
| **不满足** | 板上实测与原文要求相反，并且你能指出具体图元。 |
| **证据不足** | 判断需要的资料读不到。写明缺什么，例如叠层介质厚度、实际回填铜形、场求解报告。 |
| **不适用** | 这一条的前提在本板不成立，例如没有外置晶振、没有用 SDIO。 |

三条容易出错的规则：

- **原文没给数值的，不要自己补一个阈值。** “尽量短”“充足”“远离”只能写定性描述加实测数字，结论写“原文未给阈值”。
- **阻抗不是量线宽能判断的。** 50 Ω、90 Ω、100 Ω 三处都需要叠层参数和场求解结果。只有线宽时写“证据不足”。已有求解报告时，USB 的 90 Ω ± 10% 可以用知识服务的 `kb_check_impedance({observation})` 对照。
- **地平面要看实际回填。** 层名叫 GND 不等于那一块有铜。用 `inspectRegion` 加 `includePourState:true` 看铺铜；只读到铺铜边框、没有填充状态时写“证据不足”。

需要引用原文句子时，用知识库取带行号和哈希的出处：

```powershell
python knowledge/kb.py search "U0TXD 的串联电阻靠哪一端" --scope esp32s3-uart --limit 1
python knowledge/kb.py search "EPAD 至少几个地过孔" --scope esp32s3-layout --limit 1
```

主题与知识库范围的对应关系写在检查表开头的目录里。在 Harness 里对应 `kb_search({query, scope})` 和 `kb_show({id})`。

## 第 4 步：回报

按下面的格式交付。一行一条，不要合并。表中的位号、图元 ID 和数字仅示意格式。

| 条目 | 原文要求 | 板上实测（含图元 ID 与测量基准） | 结论 | 出处 |
|---|---|---|---|---|
| C2 | 晶振到时钟引脚 ≥ 2.0 mm | Y1 焊盘 1 中心到 U1.28 焊盘中心 112 mil（2.84 mm） | 满足 | L85、L130 |
| C3 | 时钟线不能有过孔 | XTAL_P 有 1 个过孔，ID `e1234` | 不满足 | L131 |
| G2 | 差分阻抗 90 Ω ± 10% | 线宽 6 mil、间距 6 mil，无叠层与求解报告 | 证据不足：缺介质厚度、Dk、铜厚 | L402 |

表格之后再写三段：

1. **不满足项**：每项指出涉及的图元和大致位置，方便用户定位。
2. **还缺的资料**：把所有“证据不足”需要的东西合并成一张清单。
3. **审查范围**：器件料号、PCB UUID、审了哪几节、哪几节标了不适用及原因。

用户接着要改板时，先和用户确定允许改动的器件或铜、参考层和验证方法，再进入对应的写入 Skill。

## 出处与许可

原文版权归 Espressif Systems，按 CC BY-SA 4.0 发布。检查表是其改编，同样按 CC BY-SA 4.0 提供。[固定版本原文](https://github.com/espressif/esp-hardware-design-guidelines/blob/170d5a258999e94495d0f8eb1a2e41196adc8d5c/docs/en/pcb-layout-design.rst) · [知识库命令](../../../knowledge/README.md)
