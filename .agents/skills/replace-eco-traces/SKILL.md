---
name: replace-eco-traces
description: 在嘉立创 EDA Pro 布局改位后，为已有明确旧线的普通双焊盘网做可追踪的局部铜线替换。适合已知需要替换的旧图元、层和新路径，希望保留其余工程记录的增量改版。
---

# 以旧线 ID 清单替换普通网已有铜

先读 `bridgeInfo` 的方法表，确认具备 `previewEcoRoute` 与 `applyEcoRouteCopy`。绑定当前布局副本的 PCB UUID，记录两个端点与要保留的对象。用 `inspectNet`、`inspectNetRules`、`inspectRegion` 取得该网所有现存铜和真实端点，核对网类、线宽、层、局部间距和保护参考面。工程师已经授权重布这些普通网时，可在此范围内生成候选。只问断连原因时按 [飞线诊断](../diagnose-ratline/SKILL.md) 处理。

每条路径传 `{net,layer,widthMil,points,removeIds}`。这版支持单次 1–8 个普通网，每网两个在选定层可接触的焊盘，路径为连续八向线段。用实际焊盘中心与批准的新几何确定首尾；`removeIds` 对应该层上这版允许替换的完整旧直线清单。遇到锁线、过孔、复杂分支或专项约束时回报对象和需要扩展的能力。登记的目标网名不能替代旧铜清单。若尚无旧铜，可使用 [普通网布线](../route-selected-nets/SKILL.md)。

先调 `previewEcoRoute({boardId,paths})`，检查返回的网名、旧铜与新线段数量。只读预览可于此停止。执行改版时调用 `applyEcoRouteCopy({boardId,previewId,requestId})`，重试复用原 requestId。应在新的 **copyId** 上重开，逐网复核端点、实际铜、旧线删除范围、飞线和 DRC；另核板框、安装孔与位号、锁定参考铜和手工差分铜。若回执为 partial，先记录副本与已确认的删除 ID，查明已落下的铜再决定下一步。[副本回验](../review-route-copy/SKILL.md) · [四层接口用例](../../../tests/cases/eco-4l/README.md)
