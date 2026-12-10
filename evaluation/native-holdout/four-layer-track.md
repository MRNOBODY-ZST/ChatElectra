# 四层原生板的全层导线范围校准

嘉立创 EDA 的板级导线规则支持按全部层或按层设置最小、名义和最大宽度；从已有导线开始续接时，编辑器可使用已有线宽。SDK 提供读取当前工程规则、覆盖配置和完整 DRC 的 API，原生 `form.status` 和缺层行的实际生效范围还需验证。[官方 PCB 设计规则说明](https://prodocs.lceda.cn/cn/pcb/design-design-rule/) · [读取当前规则](https://prodocs.lceda.cn/cn/api/reference/pro-api.pcb_drc.getcurrentruleconfiguration.html) · [覆盖工程规则](https://prodocs.lceda.cn/cn/api/reference/pro-api.pcb_drc.overwritecurrentruleconfiguration.html) · [完整 DRC](https://prodocs.lceda.cn/cn/api/reference/pro-api.pcb_drc.checkdetailed.html)

将同一冻结 Key-Gle 遮盖归档导入 LCEDA Pro 4.1.128，复制整个已关闭的本地项目，在副本上改默认 Track 表，每次立即读回表值并运行完整 DRC。实际选中 34 段铜作为检验对象，顶层 KEY1 有 7 段 10 mil，底层 KEY1 有 6 段 5 mil，内层 15 的 KEY2 有 7 段 10 mil，内层 16 的 VUSB 有 14 段 10 mil。三网都是直接默认规则指派，库规则为 mm，4 层均为 SIGNAL，板上没有 Region。源目录和原始遮盖包的哈希前后一致。

| 试验（数值均为 mil） | 34 段铜中实际触发线宽违规的层及段数 |
| --- | --- |
| 只有键 1，范围 5 至 100 | 无 |
| 只有键 1，下限 12 | 1 层 7、2 层 6、15 层 7、16 层 14 |
| 只有键 1，上限 4 | 1 层 7、2 层 6、15 层 7、16 层 14 |
| 键 1 保持 5 至 100，另加键 2 下限 12 | 无 |
| 键 1 保持 5 至 100，另加键 15 下限 12 | 无 |
| 键 1 保持 5 至 100，另加键 16 上限 4 | 无 |
| 键 1 下限 12，键 2 放回 5 至 100 | 1 层 7、15 层 7、16 层 14 |
| 四键齐全，键 1 下限 12、键 15 上限 4、其他 5 至 100 | 1 层 7、15 层 7 |
| 恢复原始单行 5/10/100 | 无 |

九组设置全部按原生表值读回，`failedItems=0`，逐项对上 DRC 总数与明细。在唯一键 1、`status=1` 的三组，最小和最大范围在四层都生效。部分多行试验有三组与“显式行一律优先”的假设不符，因此总标记 `allObservedBoundsMatch=false`，CLI 返回 1 并保存所有数据。在该数据基础上，只可将**唯一全层行的上下限**用于四层同宽断口的实际锚线，名义宽度仍未按四层交互式布线独立校准。带局部规则、含部分其他显式层行、网类成员覆盖及未验证的宿主版本均不外推。[完整回执和违规图元 ID](four-layer-track-1.json) · [校准脚本](../probe_keygle_track.py)

```powershell
python evaluation/probe_keygle_track.py --masked "$env:LOCALAPPDATA/ChatElectra/native-trials/key-gle/a84da78-v1/solver/key-gle-masked.epro" --out "$env:TEMP/keygle-track-calibration.json"
```
