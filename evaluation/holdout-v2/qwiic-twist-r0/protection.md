# Qwiic Twist 的 R0 副本保留了哪些差异

第 2、3 次 R0 均将顶层 ENCODER_A 的飞线从 1 降到 0。两次均检出一条目标网新增线，另有 84 项 LINE 差异、0 项删除。冻结比较器将「原有键的负载改变」和「新增的非目标网 LINE」合并成同一个类型列表。两次回执均未保存这 84 项的图元 ID、原网和新网、原层和新层、锁定标志或前后坐标。现有记录足以拒绝整板复制；逐网归因、变更项和新增项各有多少、是否移动锁定铜仍待直接证据。[冻结比较器](https://github.com/MRNOBODY-ZST/ChatElectra/blob/31527b6bda0c62c8c4206d402279a6b2516602c4/evaluation/native_baseline.mjs) · [第 2 次回执](qwiic-twist-R0-native-2.json) · [第 3 次回执](qwiic-twist-R0-native-3.json)

### 单独取出 ENCODER_A 新线

两次实际新增线均为层 1、宽 5.98 mil，从 (759.9981, 764.9981) 到 (839.9979, 764.9981) mil。冻结遮盖线宽 6 mil，端点 (760, 765)、(840, 765) mil；线宽偏差 −0.020 mil，两端点分别偏离 0.002687、0.002832 mil，三项均超出 0.001 mil 容差。单独采用这条新增线也会被本板的几何验收拒绝。回执中的新增线负载没有图元 ID，原始飞线和已消失的飞线计数不能代替间距、独立连通和保护集核验。[遮盖线参考与源板计数](../../holdout-native-import.json) · [冻结几何判定](https://github.com/MRNOBODY-ZST/ChatElectra/blob/31527b6bda0c62c8c4206d402279a6b2516602c4/evaluation/run_native.py)

### 新增 DRC 能定位到哪里

每次均新增一项 `Common / No Connection`，顶层标记在 (1078.29225, 685.67325) mil。第 2 次副本 `5dd7367adcebe046` 中的 Track ID 为 `6987b9d33e97ec32`，第 3 次副本 `4b2a7039a00a2dd1` 中为 `fca742b5ffa33e31`。两份 DRC 都未给出该图元的网名；将这两个 ID 归入 84 项差异，需要相应副本的记录负载。两次的源设计摘要相同，副本摘要不同。完整 DRC 各从 43 降为 21，正式槽位均为 failed。

### 离线复算

从产品根目录运行。程序检查冻结索引、两次回执、独立导入预检的 SHA-256，输出每案的铜层、目标铜几何、DRC 图元号、差异分类和判定。

```powershell
node evaluation/qwiic-r0-delta.mjs
```

如持有当时源板与重开副本的完整 `getDocumentSource()` 文本，可传入两者，分别校验冻结的归一化设计 SHA-256，再输出 `addedTarget`、`addedOther`、`edited`、`removed` 及每个键的实际前后负载。原试验在临时工程运行，公开回执仅存整板摘要和上述差异分类。本次仅离线读取，未重开 EDA 或产生新的布线副本。[原试验工程生命周期](https://github.com/MRNOBODY-ZST/ChatElectra/blob/31527b6bda0c62c8c4206d402279a6b2516602c4/evaluation/run_native.py)

```powershell
node evaluation/qwiic-r0-delta.mjs --trial 2 --source-native ./source.txt --copy-native ./copy.txt
```

在 0.6.1 同板另起的开发试次中，逐条归档了全部差异。该次实际新增 1 段 ENCODER_A 和 84 段 GND 顶层线，已存记录的负载修改和删除均为 0 项。新增的断连 DRC 也可按 ID 归属到其中一段 GND。[本次实机与复算](../../rule-regression/qwiic-native-scope/README.md)
