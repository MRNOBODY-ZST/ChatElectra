# Key-Gle 未落铜候选间距预览

这个回执来自冻结的 Key-Gle 遮盖源工程。遮盖操作删除了 `KEY1` 的一条底层 `LINE`。工作台从该 PCB 读取实时飞线、两个原有等宽锚线和底层派生填充，再导出全对象及仅铺铜两份制造图。关闭后重开，全部 659 项原始记录、14 项 DRC 和这条飞线保持一致。[完整回执](report.json)

| 项目 | 结果 |
|---|---|
| 源 PCB / 原生设计摘要 | `b1a12ccb16cd4299832d2f7785461795` / `764dad72dc83690d58fb292357396fbda45e7f4a72cd229f0a5f8b890b384e7f` |
| 目标网与锚点 | `KEY1`，`e276` → `e271`，实时飞线 `rate276e271` |
| 候选 | 底层 2，(65, 60) → (138.9815, 60) mil，直线宽 5 mil |
| 参考铺铜 | `GND` 与 `VUSB` 的并集 |
| 光绘净距 | `7.973188976`–`7.973976378` mil，即 `202519`–`202539` nm |
| 光绘配准 | 两条已有锚线均唯一匹配，4 个区域、68 条圆笔直线、50 条圆弧。与候选同端点同宽的直线数量为 0 |
| 绑定检查 | 源 PCB、工程、活动标签、设计摘要、规则摘要、飞线 ID 和底层填充清单在导出前后保持一致 |
| 离线重放 | 与现场结果逐字段一致 |

最大端点取整误差为 0.1 nm，光绘线宽与原生线宽一致。`lowerNm`、`upperNm` 是按这次光绘取整后的圆头候选到现状铺铜的净距。每个网的单独最近距离、重新铺铜后的铜形及整板布线验收，需要相应的独立证据。[原生数据](captures/f603685c2f7d4d979981b7043485e28d/native.json) · [完整底层](captures/f603685c2f7d4d979981b7043485e28d/bottom-full.gbl) · [仅铺铜图](captures/f603685c2f7d4d979981b7043485e28d/bottom-copperfilled.gbl)

Gerbonara 1.5.0 与 Shapely 2.1.2 / GEOS 3.13.1 在上述文件中独立定位两条锚线。请求的弦化误差从 100 nm 收紧为 10 和 1 nm 时，最近对象始终是第 44 号圆弧，点估值分别为 202514.436、202536.482 和 202538.708 nm。最粗的一次落在区间外，后两次均位于认证区间内。[独立算法与依赖](../../crosscheck_gap_plot.py) · [数值回执](gerbonara-crosscheck.json)

在另一次独立工程采集中，工作台同时返回精确 mil 候选的保守净距 **202518–202540 nm**。两端取整引起的最大位移向上取整为 1 nm，半径误差为 0 nm。源 PCB 的 KEY1、GND、VUSB 各自读取 `Safe Spacing` 和 `Copper Safe Spacing`，两组规则均在第 1 表的第 7 行第 0 列给出约 0.1999996 mm。保守下界高出相同标称门限约 **2518.4 nm**。现场及离线均返回 `meets-nominal-matrix`，局部规则和制造验收另行核对。源板重开仍有完整 659 项原记录、1 条飞线、14 项 DRC。[一体化工作台实机回执](../gap-pour-3/report.json) · [独立工程的原生数据与六组规则](../gap-pour-3/captures/2898928321aa49c4872df9766ebdf63b/native.json)

```powershell
python evaluation/preview_gap_pour.py evaluation/native-holdout/gap-pour-2/captures/f603685c2f7d4d979981b7043485e28d `
  --board-id b1a12ccb16cd4299832d2f7785461795 `
  --design-sha256 764dad72dc83690d58fb292357396fbda45e7f4a72cd229f0a5f8b890b384e7f `
  --net KEY1 --start-id e276 --end-id e271 --pour-net GND --additional-pour-net VUSB
```

第一次现场调用因内部标签参数被宿主严格的 `inspectNet` 模式拒绝，重新打开确认源板数据完整。第二次将内部参数与接口参数分开传递，在两个独立 Workbench 进程上分别完成现场测量和离线重放。[首次尝试](../gap-pour-1/report.json) · [复现实验](../../probe_keygle_gap_pour.py)

这些光绘及工程记录派生自 @clomads / vdbx.io 的 Key-Gle，依 CC BY-SA 4.0 发布。改动为上述单段铜遮盖、宿主格式转换、制造导出及测量。上游 NOTICE 列出 Stefan Wagner 的早期设计与单独声明的材料。[固定版本的硬件工程](https://github.com/vdbxio/key-gle/tree/a84da78465f0fc2ee06b5334a71222cd4f0e09b6/hardware) · [许可证](https://github.com/vdbxio/key-gle/blob/a84da78465f0fc2ee06b5334a71222cd4f0e09b6/LICENSE) · [NOTICE](https://github.com/vdbxio/key-gle/blob/a84da78465f0fc2ee06b5334a71222cd4f0e09b6/NOTICE.md)
