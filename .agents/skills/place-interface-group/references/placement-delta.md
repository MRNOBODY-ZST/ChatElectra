# 双面布局的原生记录复核

在 LCEDA Pro 4.1.128 上，翻到底面的器件旋转 90° 或 270° 后，属性锚点按板坐标旋转，底丝印文字角度增量却取反。实机一次移动 89 件，包含 21 件底面器件，其中 7 件的 21 条属性因此被旧桥报告为 `PROTECTED_RECORD_CHANGED`。不能仅凭这个错误码推断是误报。

## 何时使用

只读[检查器](../scripts/check_placement_delta.py)用于解释布局副本差异。支持顶底器件、未镜像且未锁定的同面丝印属性、隐藏且无坐标的属性，坐标用 mil，角度用度。只适用于上述已观察到的格式。它不改变插件回执，也不授权保存、发布或修改保护范围。

在各自已绑定的活动 PCB 上调用官方 `eda.sys_FileManager.getDocumentSource()`，将单一 PCB 的完整原生画布分别留在私有目录。获取源画布时记录原始文件 SHA-256，另存 `previewPlacement` 直接返回的对象，只含 `boardId`、`previewId` 和 `moves`。写之前核授权范围、请求及锁定对象。保留请求和写入回执，用相同 session 核对源板、副本、请求 ID、预览 ID、完整移动清单、确认 ID、状态和保存结果。没有完整独立基线时说明缺口。

```sh
python .agents/skills/place-interface-group/scripts/check_placement_delta.py \
  source.txt copy.txt preview.json --copy-id "$COPY_ID" --source-sha256 "$SOURCE_SHA256"
python -B tests/test_placement_delta.py
```

- 返回 0 且 `status=pose_only` 表示这两份快照中只观察到预览指定的位姿及附属属性变换。核对全部原生记录身份、移动前后坐标与锁、标签层及锚点，其他属性、线孔、网络、规则等保持一致。坐标允差 0.002 mil，文字和器件角度允差 0.001°，仅为导出舍入留量。记录的 ticket 和文档头中的 client、版本及时间可变。文档头的 UUID 须分别与源板和副本匹配。
- `top_labels` 与 `bottom_labels` 是被移动器件的全部检查属性数，`changed_labels` 是发生变化的数量。隐藏标签仍核角度和可见性。遇到缺字段、无可观测移动、其他格式或意外变化，返回非零，保留现场并核查。对内容相同但数值序列化不同的记录可能保守拒绝。
- 快照无法证明其采集者、获取时间或来源。哈希只校验采集后字节，不能发现采集前已经缺失的记录。另核活跃工程、全分页清单、逐脚网与位姿、锁定件、原板文件及副本冷重开状态。保护检查失败保留原回执，未查明的差异不得据此放行。布局检查不涵盖走线可用性、DRC 或装配。
