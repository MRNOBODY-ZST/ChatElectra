# ESP32-PoE 底层三种铺铜的制造图

0.6.0 的独立制造导出发现，底层共有三个带网名和实际填充的母区。Earth 的 `ie3782` 优先级为 2、含 2 个 fill；Net-(C2-Pad2) 的 `ie3783` 优先级为 3、含 1 个；GND 的 `ie3785` 优先级为 5、含 37 个。原始断口采集因源文件与 SDK 的锚线小数位不同退出。随后绑定现有底层锚线 `ie1509` 导出了全层和仅 CopperFilled 两份制造图。这一组采集的图元身份为已存在的铜线。[第一次导出的作用范围、规则与退出原因](report.json) · [实铜帧和两个输出摘要](plots/native.json)

在另外一个相同掩码的工程上，原生源将 `ie1509` 的线端记为 (3644, −5071) mil，将 `ie1506` 的线端记为 (3644, −4812) mil。SDK 的 x 值均是 3644.0000393700793 mil；对应的 y 值为 −5070.999960629922 与 −4812.000039370078 mil。源线宽为 6，SDK 回读 6.000000000000001 mil。全部十个坐标或宽度值可通过将 SDK 值舍入至小数点后 4 位恢复源记录。0.6.1 安装包运行于相同的 4.1.128 宿主。[两条实际源 LINE 及 SDK 值](anchor-observation.json)

第一次的全层 GBL 为 168540 字节，仅铺铜 GBL 为 64518 字节，后者有 40 个 Gerber 区域。两份的 `Copper Start / End` 块一致。仅铺铜图在结尾第 2494 行用 `G54D10*` 选择一个已定义的光圈，此后只有空行和 `M02*`。解析器现在允许末端纯选刀，仍拒绝铜块前的未知状态、块外绘图或未定义光圈。[全层原图](plots/bottom-full.gbl) · [仅铺铜原图](plots/bottom-copperfilled.gbl) · [解析回归](../../../test_gerber_pour_review.py)

固定输入及派生数据遵循 OLIMEX ESP32-PoE Rev D 上游的 Apache-2.0 许可。该项目在原板遮盖一段底层线、导入临时工程并导出图纸。[板文件、版本与许可](../../esp32-poe-r1-target/README.md)

## 双锚线配准后的正式测量

在 4.1.128 宿主、ChatElectra 0.6.1 安装包 SHA-256 `03b283261580ba985fddd604355127c5390776698b4cd6a039d7f4d1a0f08fce` 上重新导入同一掩码。测量以 SDK 原坐标为准，两次检查飞线、锚线、工程、板号、图页、原生规则和全部底层填充签名。两个 6 mil 锚线分别唯一配准到全层 GBL 第 4126 和 4120 行。仅铺铜 GBL 包含三个网的 40 个区域，铜块与全图一致。两种输出间均使用相同的 10 nm 坐标栅格。[最终现场回执](gap/report.json) · [制造采集及两次签名](gap/plots/native.json)

在制造图坐标上，两端连成的假设直线直径为 152400 nm，距全部底层异网铺铜并集的边到边距离为 **431800 nm**。将端点登记的位移上界 2 nm 与半径差上界 1 nm 计入后，本次 SDK 原坐标候选的间距为 **431797–431803 nm**，约 **17 mil**。上界见证来自只含铺铜的 GBL 第 1665 行所标记的区域。该导出没有逐区域的网名属性，最近边只能归于三网并集。整段板上仍有一根飞线，这里测量的是拟议直线。[全底层](gap/plots/bottom-full.gbl) · [仅铺铜](gap/plots/bottom-copperfilled.gbl)

几何核验返回 `bounded`，适用门限核验返回 `unknown / regional-rule-applicability-unresolved`。原生默认表的 Track 对 Copper/Plane Zone 单元为 0.1524 mm，但 `/ESP_EN` 和 GND 的 `Copper Safe Spacing` 均为空。单独解析这一项返回 `unresolved-spacing-reference:/ESP_EN`。另外两个铺铜框网名为 `Earth` 和 `Net-(C2-Pad2)`，而规则原文中存在的是 `EARTH` 与 `NET-(C2-PAD2)`。只有重新核实各网的实际规则适用性后才能作合规判断。本次保留制造图测距，工作台预览继续返回 unsupported。[逐网实际字符串与规则矩阵](gap/report.json)

在仓库根目录可不连接 EDA 复算上述区间。要采集新的官方导出，运行第二条命令并给出一个新目录。

```powershell
python evaluation/preview_gap_pour.py evaluation/rule-regression/esp32-poe-r1-calibrated/manufacturing/gap/plots --board-id 52caa9452ee66dee --design-sha256 327fd54b9a0c6df42b0358f7b2f64df5b49d9c06a6597419064e729d2f2ed86f --net /ESP_EN --start-id ie1509 --end-id ie1506 --pour-net GND --additional-pour-net Earth --additional-pour-net 'Net-(C2-Pad2)'
python evaluation/probe_esp32_gap_plots.py --out "$env:TEMP/esp32-fresh-gap-plots"
```
