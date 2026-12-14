---
name: replace-eco-traces
description: 在嘉立创 EDA Pro 布局改位后，为已有明确旧线的普通双焊盘网做可追踪的局部铜线替换。适合已知需要替换的旧图元、层和新路径，希望保留其余工程记录的增量改版。
---

# 按旧线清单替换普通网的已有铜

## 这个 Skill 做什么

器件挪了位置，原来的走线不再对得上焊盘。这个 Skill 把**指名的旧线段**删掉，换成**你给出的新路径**，写在一份副本上。

和普通布线的区别：这里路径由你给，工具不自动找路；并且必须明确列出要删的旧线 ID。

## 什么时候不要用

| 情况 | 去哪里 |
|---|---|
| 网上还没有铜 | [route-selected-nets](../route-selected-nets/SKILL.md) |
| 只想知道为什么断了 | [diagnose-ratline](../diagnose-ratline/SKILL.md) |
| 旧铜里有锁线、过孔、非直线、复杂分支 | 不支持。回报对象和需要扩展的能力 |
| 差分、等长、多于两个焊盘的网 | 不支持，需要单独建模 |

## 支持范围

- 单次 1 到 8 条普通网。
- 每条网两个焊盘，都能在选定层接触到。
- 新路径是连续的八向线段（水平、垂直、45°）。
- 要替换的旧铜是该层上**同层、未锁的直线**。

先按[通用布线风格](../pcb-routing-style/SKILL.md)比较旧线与候选的方向、转角和通道占用。只替换已授权的图元，回读时使用相同网络范围复查。

## 第 1 步：确认能力和身份

1. 读 `bridgeInfo` 的方法表，确认有 `previewEcoRoute` 和 `applyEcoRouteCopy`。
2. 绑定**当前布局副本**的 PCB UUID（器件已经移过位的那一份）。
3. 记录每条网的两个端点，以及要保留的对象。

## 第 2 步：读现状

| 调用 | 读什么 |
|---|---|
| `inspectNet` | 该网所有现存铜的 ID、层、线宽，真实端点（移位后的焊盘中心） |
| `inspectNetRules` | 网类、线宽、间距规则 |
| `inspectRegion` | 新路径附近的异网铜、局部间距、保护参考面 |

工程师已经授权重布这些普通网时，在授权范围内拟定新路径。

## 第 3 步：写出每条路径

```text
{ net, layer, widthMil, points, removeIds }
```

| 字段 | 填什么 |
|---|---|
| `net` | 精确网名 |
| `layer` | 层 ID |
| `widthMil` | 线宽 |
| `points` | 新路径的拐点。首尾用**实际焊盘中心** |
| `removeIds` | 该层上这版允许替换的**完整**旧直线 ID 清单 |

`removeIds` 必须与实际可置换的集合一致。只登记目标网名不能代替旧铜清单。

## 第 4 步：预览

```text
previewEcoRoute({boardId, paths})
```

检查返回的网名、要移除的旧铜数量和新增线段数量。用户只要预览时到此为止。

## 第 5 步：写副本

```text
applyEcoRouteCopy({boardId, previewId, requestId})
```

`requestId` 自己生成，重试时复用同一个。

回执为 `partial` 时：先记录副本 ID 和已确认删除的 ID，查明已经落下的铜，再决定下一步。不要直接重发。

## 第 6 步：在新副本上验收

在返回的 **copyId** 上重开，逐网复核：

1. 两个端点。
2. 实际新铜。
3. 旧线的删除范围是否正好是 `removeIds`。
4. 飞线。
5. DRC。

另外核对没被本次改动涉及的对象：板框、安装孔和位号、锁定的参考铜、手工布的差分铜。

完整验收方法见 [review-route-copy](../review-route-copy/SKILL.md)。[四层接口用例](../../../tests/cases/eco-4l/README.md)
