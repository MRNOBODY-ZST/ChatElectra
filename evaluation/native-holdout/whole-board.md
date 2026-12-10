# Key-Gle 的 PCB 副本与整板副本

同一份遮盖归档分别用于局部走线修复和整板复制。在 LCEDA Pro 4.1.128 中，项目树内的 Board 将一份原理图实体与一份 PCB 配成一组。图页通过 `parentSchematicUuid` 指向原理图实体。原件的组名为 `Key Gle`。仅凭两个 PCB 同处一个项目，无法确认它们各自关联的原理图。[官方 Board 对象](https://prodocs.lceda.cn/cn/api/reference/pro-api.idmt_boarditem.html) · [图页归属](https://prodocs.lceda.cn/cn/api/reference/pro-api.idmt_schematicpageitem.html)

| 实测 | `routePathCopy` 的 PCB 副本 | `dmt_Board.copyBoard` 的整板副本 |
|---|---|---|
| 输入和实际修改 | 遮盖板底层 KEY1 在副本内补一条铜线 | 同一遮盖归档，只复制整个 Board |
| 重开后的所属板 | 第二份修复回执的 PCB `4da9a27cf3c618d5` 没有 `parentBoardName`，工程内唯一 Board 指向源 PCB | 新 Board `Key Gle_1` 包含独立 PCB `01e3a8222fd5eca7`、原理图 `2fffa357b6d651a5` 和页 `5fe267f1feb7e3b4` |
| 源板 | 遮盖源板保持原 Board、原理图与页，1 条飞线、14 项 DRC | 原 Board、原理图与页、PCB 记录、实物焊盘、原理图图元与网表、DRC 均保持 |
| 副本飞线与 DRC | 0 条飞线，11 项间距 DRC。相较遮盖源，两项 `Common / No Connection` 及一项 `Import Changes / Netlist Error` 消失 | 1 条飞线，原 14 项 DRC 逐项相同，含两项断连和一项网表提示 |

完整源板原有 12 项 DRC，包括 11 项间距问题和一项 `Schematic Netlist / Import Changes`。遮盖一段铜后新增两项断连，源板变为 14 项。两份研究修复均通过 PCB 铜、连通和保护记录验收。第一份缺少工程配对快照，关联状态为 `unknown`。第二份回读明确为 `detached`。因而可以确认两项断连随修复消失；源板的网表提示仍在，副本上的消失不能用来认定原理图同步。默认写入实际调用 `copyPcb(source.uuid)`，所用官方类型包 0.4.33 说明省略 `boardName` 将生成游离 PCB。[研究修复](direct-gap.md) · [第二份修复回执](direct-gap-2.json) · [官方 copyPcb](https://prodocs.lceda.cn/cn/api/reference/pro-api.dmt_pcb.copypcb.html) · [固定 API 声明](https://unpkg.com/@jlceda/pro-api-types@0.4.33/index.d.ts)

整板对照使用隔离的本地工程复制件。原理图与 PCB 身份从文档树双向复核。三个阶段的 PCB 各有 659 项规范化记录，页 P1 各有 905 项绘图记录，包括 104 个 COMPONENT、80 个 WIRE。JLCEDA 原理图网表含 25 个器件、97 个引脚条目，规范化全网表 SHA-256 均为 `43cea96f15aba4fa46460f73643182074e3b1847244646bbd5479ad3a5e5a11e`。上述相等针对同一工程转换内的同类文档。原工程自带一项待导入网表变更。[完整实机对照](whole-board-4.json) · [官方 copyBoard](https://prodocs.lceda.cn/cn/api/reference/pro-api.dmt_board.copyboard.html)

## 0.6.0 整板副本补线

在同一遮盖归档的独立临时工程中，`routePathCopy` 以 `copyScope: "board-with-schematic"` 复制整个 Board，再把从当前飞线两端读取的一条直线写入副本。首次尝试已创建新 Board 和 PCB，但读取副本原理图页清单时数据尚未齐全，回执为 `partial`，铜线差异为空。修订后的插件对同一个 PCB 的不完整目录读取进行有界重试。第二次验收运行加载 `0.6.0` 扩展包，SHA-256 为 `2acd11c69c395eae1ad71041cfc5b6692eca040936ca32da198c5858a9038e7d`。宿主版本为 4.1.128，写入、保存及 PCB 重开验收共 36.565 秒。原插件激活期间重放相同请求得到相同回执。[首次回执](paired-repair-1.json) · [第二次完整回执](paired-repair-2.json)

| 保存后在新会话读取的项目 | 遮盖源板 `Key Gle` | 补线副本 `Key Gle_1` |
|---|---|---|
| PCB UUID | `b1a12ccb16cd4299832d2f7785461795` | `0d3cc52c9fce2b0a` |
| 原理图 UUID / P1 页 UUID | `3d76f23d83d04c048bddee9c2be78cc7` / `5f014ec8325141d6b31cddbf43060819` | `e731b048da037f51` / `49d136a30db3900e` |
| PCB 回读 | 659 项原记录，1 条 KEY1 飞线 | 保留 659 项，新增 1 条 KEY1 底层 5 mil 铜线，飞线 0 条 |
| 图页和网表 | P1 有 905 项绘图记录，JLCEDA 网表含 25 件、97 个引脚条目 | P1 绘图、全网表、器件和引脚摘要均与源图一致 |
| 全板 DRC | 14 项，其中两项为遮盖后出现的断连 | 12 项，与完整原版逐项一致，含 11 项间距及 1 项 `Import Changes` |

新增铜的端点为 (65, 60) 与 (138.9815, 60) mil。离线审核从冻结源归档独立重建被删的金线，核对层、宽、两个端点以及所有原 PCB 记录。本次求解使用实时飞线与同层等宽锚点的独立研究流程。通用规划器在该区域仍报告 `unmodeled-region-geometry`，其正式 R1 单独计分。[求解入口](../keygle-route.mjs) · [从源归档复算](../native_trial_review.py)

```powershell
python evaluation/native_trial_review.py evaluation/native-holdout/paired-repair-2.json
python evaluation/schematic_pair_review.py evaluation/native-holdout/paired-repair-2.json
```

离线复核已保存的研究回执可用下面两条命令。第一条查配对与 DRC 增减，第二条从本机冻结归档重建参考铜核对几何。

```powershell
python evaluation/schematic_pair_review.py evaluation/native-holdout/direct-gap-2.json
python evaluation/native_trial_review.py evaluation/native-holdout/direct-gap-2.json
```

从已准备的遮盖包重新执行整板复制实验时，指定新的输出文件。程序只复制独立临时工程中的完整 Board，关闭后在新隐藏会话分别读取两个 PCB 和各自原理图。最初三次启动在工程树尚未就绪时终止于读源阶段，均未到达复制操作。第四次读到 PCB 目录后执行并完成。[运行脚本](../probe_whole_board_copy.py) · [首次记录](whole-board-1.json) · [第二次](whole-board-2.json) · [第三次](whole-board-3.json)

```powershell
$masked = Join-Path $env:LOCALAPPDATA 'ChatElectra/native-trials/key-gle/a84da78-v1/solver/key-gle-masked.epro'
python evaluation/probe_whole_board_copy.py --masked $masked --report "$env:TEMP/key-gle-whole-board-new.json"
```
