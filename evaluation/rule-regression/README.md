# BMP280 底层宽度行

在 LCEDA Pro 4.1.128 的同一冻结 EAGLE 遮盖输入上，CS 的默认 `trackWidth` 使用 mm，`form.status=1`，`form.data` 初始只有键 `1`。底层缺口宽为 10 mil。第一次独立诊断读到目标层的显式宽度行数为零。[缺行的原生回执](bmp280/bmp280-R1-deterministic-1.json)

官方使用说明区分全部层和逐层导线规则。SDK 的自动布线入参文档将名义值和下限分别定位到 `config.Physics.Track[规则名].form.data[层ID].defaultValue`、`minValue`。`getNetRules` 的 `default` 是对当前默认规则的引用。为了判明单行在本机的实际含义，在另一份临时导入工程改变默认规则，保持源码与目标铜不动。[嘉立创 EDA 设计规则](https://prodocs.lceda.cn/cn/pcb/design-design-rule/) · [官方布线参数](https://prodocs.lceda.cn/cn/api/reference/pro-api.ipcb_autoroutingprops.engineconfig.html) · [官方规则写入 API](https://prodocs.lceda.cn/cn/api/reference/pro-api.pcb_drc.overwritecurrentruleconfiguration.html)

冻结掩码中保留了 CS 的两段顶层和四段底层 10 mil 铜。逐次改变导入副本的 `minValue`，按其实际图元 ID 与全板 DRC 对账，每次检查的 `failedItems` 均为零。

| 顶层行下限 | 底层行下限 | CS 顶层线宽违规数 | CS 底层线宽违规数 |
|---:|---:|---:|---:|
| 8 mil | 无显式行 | 0 | 0 |
| 12 mil | 无显式行 | 2 | 4 |
| 8 mil | 12 mil | 0 | 4 |
| 12 mil | 8 mil | 2 | 0 |
| 8 mil | 8 mil | 0 | 0 |

对这台宿主、两层普通信号和此规则形态，单设第 1 行时其下限在两层都生效。显式第 2 行优先。顶层和底层都为 8 mil 时，整板违规条数也与仅设 8 mil 第 1 行一致（34 项）。校准结果含实际规则、6 个目标铜 ID、完整检查总数及各条件下匹配的违规，可用 `python evaluation/probe_eagle_track_layers.py --out NEW.json` 重测。[五组原生校准结果](bmp280/layer-mode.json)

评测导入器仅对 EAGLE 的 `layerSetup=(1*16)`、已知版本、两层均启用 SIGNAL、没有原生 Region、目标网直接使用默认类和默认线宽、且该规则只有符合上述格式的第 1 行时投影缺失的第 2 行。其最小值须与遮盖源板的 `msWidth` 和 class width 下限一致，名义值须与目标网唯一的实际余铜宽一致，最大值沿用宿主原有全层上限。这项适配只写临时工程。任何已有底层行、其他结构或规则指派均保留。落盘重开后逐字段核验改写值，并核对所有 Track 类的完整 form。[适配实现](../eagle-track.mjs) · [显式底层例外等离线测试](../eagle-track.test.mjs)

## 单次回归与下一项限制

后续诊断保留了实际编译窗口的全部四页，识别到唯一的底层 GND Pour `ie1`。在同一遮盖输入的独立工程，0.5.1 正式插件可直接报告缺少链接填充以及两端锚线。另有两份工程副本用于对照重建前后的真实飞线与 DRC。[诊断和对照数据](bmp280-region/README.md) · [0.5.1 全新宿主预览](bmp280-region-051/README.md)

初版 `b2ffc84` 将全部 Track form 按序列化后的精确数值比较，19.520 秒后在保存重开验证阶段退出，未进入规划。正式保留该次失败记录。后续 `3f922e5` 仍逐项检查完整字段结构，数值以绝对容差 1e−8 个规则单位比较。实机回读可见两个具名类 `highpower`、`lowpower` 的 0.3048 mm 在保存后成为 0.30479999999999996 mm。[初版回执](bmp280-after-projection/bmp280-R1-deterministic-1.json)

用 `3f922e5` 在另一份全新 BMP280 遮盖导入工程运行一次 R1，耗时 23.552 秒。默认 `trackWidth` 底层 2 重开后的最小、名义、最大宽分别为 0.2032、0.254、2.54 mm（8、10、100 mil），所有 Track 类 form 的字段与数值检查通过。CS 有 1 根飞线，基线全板 20 项 DRC。规划越过原先的 `track.rows` 缺行拒绝后，因 `unmodeled-region-geometry` 停止。此次没有生成布线副本，区域中具体哪一种几何导致拒绝未在这份回执中记录。各次诊断分别封存，第二轮完整通过数仍为 0/54。[独立新版本回执](bmp280-field-readback/bmp280-R1-deterministic-1.json) · [冻结系列](../holdout-v2/README.md)
