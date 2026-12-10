# Key-Gle 完整原始工程首次宿主预检

固定项目 `vdbxio/key-gle@a84da78465f0fc2ee06b5334a71222cd4f0e09b6` 的官方发布件为原生 EasyEDA Pro 归档。源 PCB 文档格式 1.8，原理图格式 1.1，声明的旧编辑器版本为 2.2.47.7。本机 `lceda-pro open` 接受本地 EPRJ 工程；本次通过官方 `sys_FileManager.importProjectByProjectFile` 把归档作为 `EasyEDA Pro` 导入临时 EPRJ3 工程。关闭后复制完整转换目录，在该副本上用 LCEDA Pro 4.1.128、ChatElectra 0.5.1 做只读预检，保留归档与转换目录各自的前后哈希。[固定上游来源与许可](key-gle.json) · [源文档离线预检](preflight.json) · [完整宿主回执](original-host-1.json)

| 核对项 | 结果 |
| --- | --- |
| 工程关联 | 宿主保留 PCB UUID `b1a12ccb16cd4299832d2f7785461795` 与原理图 UUID `3d76f23d83d04c048bddee9c2be78cc7` |
| 铜层 | 活动 SIGNAL 层 1、2、15、16 |
| 网络、器件与焊盘 | 21 个命名网集合、24 个器件位号、80 条非空网名的器件焊盘指派多重集均匹配。25 个过孔数量匹配 |
| 全板直线 | 197/197 均以相同 ID、层、网、锁定状态、线宽和无向端点在宿主读回。坐标保持原生 X/Y，几何比较容差 0.001 mil |
| 连通性 | 宿主飞线计算为 active，全板 0 条；KEY1、KEY2、KEY3 各自的 Track 与 Safe Spacing 标称规则均可解析 |
| 完整 DRC | 12 项，包括 10 项 `copperThickness1oz / Safe Spacing`、1 项 `Copper_copperRegion / Safe Spacing` 与 1 项 `Import Changes / Netlist Error` |

本次快照读取了 660 个规范化原生设计记录。归档和当前宿主的记录组织存在差异，如 LAYER 行数 122 对 89、RULE 15 对 19、POURED 35 对 5。现有检查覆盖上表所列字段，旧版规则与新版规则的完整语义、工艺叠层、所有实铜轮廓及钻孔尺寸仍待单独核验。后续遮盖试验应使用该样本的实际基线 DRC 和源铜，独立于六板 EAGLE/KiCad 结果。

```powershell
python evaluation/probe_keygle.py "$env:TEMP/keygle-original-new.json"
```

回执中的局部工程数据由上述固定原始设计读取、转换并汇总，原作者为 @clomads / vdbx.io，衍生数据按 CC BY-SA 4.0 发布。[原始硬件设计](https://github.com/vdbxio/key-gle/tree/a84da78465f0fc2ee06b5334a71222cd4f0e09b6/hardware) · [版权说明](https://github.com/vdbxio/key-gle/blob/a84da78465f0fc2ee06b5334a71222cd4f0e09b6/NOTICE.md)
