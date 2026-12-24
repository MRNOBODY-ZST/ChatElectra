# 按装配变体核采购和贴片

用于嘉立创专业版双层板，整板原生坐标表含全部器件，导出的 Device 与确认料号一致。铜探点设为不进 BOM 后仍可能出现在贴片文件，甚至标为 SMD。不能据前缀、DNP 字样、钢网或 SMD 单独推导装配意图。先从已批准的原理图、装配图和工艺表确定逐位清单，核对板上对象和实际导出。

用 [Skill 入口](../SKILL.md) 的 assembly-snapshot 命令保存快照，确认导出和回读期间未换板、未换版。将同一快照的 projectId、boardId、revision 绑定到独立意图文件。板上每个位号一项，含无采购的铜件。以下为合成示例。

```json
{
  "schema": "chatelectra.variant/1",
  "projectId": "p",
  "boardId": "b",
  "revision": "r",
  "parts": [
    {"designator":"U1","device":"Part","footprint":"QFP","process":"SMT"},
    {"designator":"P2","device":"Header","footprint":"PIN","process":"THT"},
    {"designator":"Z3","device":"Pad","footprint":"Dot","process":"DNP"}
  ]
}
```

- SMT 为采购并贴装，THT 为采购并另装的插件，DNP 为板上保留且不采购不贴装。原生物料表须准确覆盖前两类。不支持代料、采购备件、混装工序或导出器已筛掉部分坐标的情况。
- 在原始文件外另存仅 SMT 的副本，保留所有列及原始字段值。用标准库只读检查，初查时可以省略 `--smt`，报告中须核 `smtSubsetChecked`。退出 2 时复核原因，不能为了得到一致结果直接删原始行。

```sh
python .agents/skills/review-manufacturing-outputs/scripts/assembly_variant.py exports assembly-board.json variant.json --smt smt-review.csv
```

退出 0 仅表示已提供的集合、字段及基础板层和 NPTH 清单匹配。按 `excludeFromSMT`、`process` 和摘要复核。原生坐标表的 Ref X/Y 需显式 mm，与 mil 快照逐轴差不超过 0.001 mm，旋转按整周等价、容差 0.01°。绑定信息不能证明导出与板同版，额外核对导出前后修订、器件原点和首脚、正反面、钢网、孔位、实际料盘方向和机器规则。主钻与过孔专表的原始记录数不等于物理孔数。该报告不批准生产。
