# TinyFPGA-BX 的 LED 断口与原理图配对副本

在 LCEDA Pro 4.1.128、ChatElectra 扩展 0.6.0 上，通过工作台 `preview_routes` 预览，随后用同一 `baselineId` 和 `copyScope=board-with-schematic` 调用 `apply_route_copy`。输入为固定版本的 KiCad PCB。未遮盖板在独立工程中导入作对照，路由器只收到遮盖板的现场飞线、规则和窗口。验收时才使用预先冻结的被删铜段坐标。[输入与遮盖铜段](../../holdout-native-import.json) · [工作台试验原始回执](trial-3.json)

| 独立读取阶段 | PCB 设计记录 | LED 飞线 | 全板飞线 | 全板 DRC | 其中 Import Changes |
| --- | ---: | ---: | ---: | ---: | ---: |
| 未遮盖对照 | 1721 | 0 | 2 | 19 | 1 |
| 遮盖后、写入前 | 1720 | 1 | 3 | 21 | 1 |
| 保存后重开源板 | 1720 | 1 | 3 | 21 | 1 |
| 保存后重开配对副本 | 1721 | 0 | 2 | 19 | 1 |

源 PCB `52caa9452ee66dee` 的 1720 条记录摘要逐条一致，副本 `4c040e822617d59d` 只增加顶层 LED 铜段 `cff318fba4060fc7`，重开实测宽 3.937 mil、长 109.2926 mil。两根 +3V3 飞线在四次快照中均存在。副本少了 `ie1063`、`ie1067` 各一项 `No Connection / Common`，新增 0 项，剩余 19 项与未遮盖对照逐条相同。此前使用 `pcb-only` 的独立副本报告 18 项。保留 Board 与原理图配对后，源板原有的 `Netlist Error / Import Changes` 仍在。[独立 PCB 试次](../tinyfpga-exact-gap/tinyfpga-bx-R1-deterministic-1.json)

| Board | 原理图 UUID | 图页 P1 | 图页 P2 |
| --- | --- | --- | --- |
| 源 Board1 | `e30c3964fc78cab3` | `b0dfc633f6317122` | `7d43d929f805550a` |
| 副本 Board1_1 | `be3398cf2db649de` | `26b43ae6d897ab31` | `39a8ee6a7f3ccf15` |

逐页回读得到每页 34 条图形记录。源与副本的同名页图形摘要一致，四份页网表的电气器件和引脚数均为零。本次只导入了 `board/TinyFPGA-BX.kicad_pcb`，上游工程配套的原理图与网表未导入。已有页证明宿主创建并复制了模板页；上游逐脚电气一致性、网名大小写、叠层与完整规则的导入保真仍未通过验证。此定向试次不改动六板冻结对照成绩。[固定版本上游工程](https://github.com/tinyfpga/TinyFPGA-BX/tree/27c97a36958cb65ee7529a5410650d07b9a1a3d2/board)

## 复算与复现

在仓库根目录执行下列第一条命令可离线检查原始回执，包括板树、页、铜段、飞线和逐条 DRC。安装了 LCEDA CLI、官方 MCP 与 0.6.0 扩展后，第二条命令下载固定输入，第三条在临时工程重新运行现场试验，输出路径须尚不存在。原始试次中 `route_copy_receipt` 在新工作台进程内查询，与写入回执比较得到 `persistentReceiptMatches=true`。试次 3 记录了比较结果；当前脚本另外保存两份回执和完整写入参数供复核。

```powershell
python evaluation/tinyfpga_pair_acceptance.py evaluation/rule-regression/tinyfpga-paired-workbench/trial-3.json
python evaluation/holdout.py --fetch
python evaluation/probe_tinyfpga_paired_workbench.py ./tinyfpga-paired-new.json
```

第一次只读预检把“目标网一条飞线”误作“全板一条飞线”，在写入前停止。第二次到达离线复核时校验模块尚未落地，没有留存完整回执。表中数据均来自第三次的完整回读。[首次预检原始 JSON 压缩包](trial-1.json.gz)
