# DRS37 检查器输入

对照[合成示例](../../../../knowledge/examples/ddr4-drs37.synthetic.json)整理 `observation`，只用同一板号和版本的原理图、BOM 与报告。示例仅供检查字段。

| 字段 | 填什么 |
|---|---|
| `boardId`、`boardRevision` | PCB UUID 和固定的板版本 |
| `bomReport` | BOM 文件的版本和器件所在行 |
| `pinMapReport` | 原理图网表或引脚映射报告的位置 |
| `controller` | `ref`、`part`、`family`（`AM64x` 或 `AM243x`） |
| `memory` | `type: "DDR4"`、`ranks: 1`、`devices` 数组，每项 `ref`、`part`、`widthBits` |
| `dataTopology` | `"point-to-point"` |
| `byte` | `0` 或 `1` |
| `dqs` | `id`、`byte`、`dramRef`，以及 `plus`、`minus` 各自的 `net`、`controllerBall`、`dramBall` |
| `dq` | 8 项，每项 `bit`、`net`、`controllerBall`、`dramRef`、`dramBall` |
| `timing` | `report`、`boardId`、`boardRevision`、`basis: "ti-stripline-equivalent-pcb"`、`unit: "ps"`、`measurement`、`direction`、`referenceId`、`referenceDefinition`、`rows` |
| `timing.rows` | 8 行，每行 `net`、`dqsPair`、`referenceId`、`sourceRow`、`skewPs` |

`skewPs` 用十进制字符串保留符号和精度，如 `"-0.875"`。`direction` 可取 `dq-minus-pair`、`pair-minus-dq`、`magnitude`。报告未给的字段保留空值或 `unknown`。检查器只用料号前缀识别家族，仍需核 BOM 和封装。

本地从仓库根目录运行合成示例。实板换用本次整理的 JSON。

```sh
python knowledge/kb.py check ti.ddr4-byte-skew --input knowledge/examples/ddr4-drs37.synthetic.json
```
