# 命令行预览、写副本与多网排序

从 ChatElectra 仓库根目录运行。Node 参数值以短横线开始时用等号拼为单个参数，如 `--bounds=-10,1,2,3`、`--net=-5V`。输入绑定与副本写入条件见[普通网流程](../SKILL.md)。

```powershell
$routeArgs = @('--session', '<session>', '--board', '<pcb-uuid>', '--net=<网名>', '--layer', '<层ID>', '--bounds=<left>,<bottom>,<right>,<top>')
node extension/scripts/plan-selected-net.mjs @routeArgs
```

仅在已获写入授权并核准预览后执行。单网配对复制须在两步同时加 `--copy-scope board-with-schematic`。

```powershell
node extension/scripts/plan-selected-net.mjs @routeArgs --apply --baseline '<baselineId>' --request-id '<requestId>'
```

## 两到三条网共用一条通道

适用条件：这些网**各有一根待连飞线、还没有本网的铜、共用同一层和窗口**。

每条网重复传一个 `--net`。脚本在内存里预留候选铜，枚举 2 条网的 2 种或 3 条网的 6 种先后顺序，每种顺序用相同的状态预算。

```powershell
$groupArgs = @('--session','<session>', '--board','<pcb-uuid>', '--net=<网一>', '--net=<网二>', '--layer','<层ID>', '--bounds=<left>,<bottom>,<right>,<top>')
node extension/scripts/multi-net.mjs @groupArgs
```

读结果：

- `orders`：每种顺序的完成网数、总长、转角和失败网。**先比完成数，同等完成数再比长度和转角。**
- `winner.routes`：实际候选点。
- `partial`：列明哪条还没走通。

只有整组 `planned` 并返回了基线、且工程师要落铜时，才在相同输入上加 `--apply --baseline '<baselineId>' --request-id '<requestId>'`。这一步要求 `bridgeInfo.tools` 里有 `routePathsCopy`。写入后用它返回的同一个副本逐网验收。
