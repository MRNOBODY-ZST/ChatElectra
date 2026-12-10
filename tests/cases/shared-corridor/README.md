# 两条普通信号争用一条顶层通道

这块自制夹具放置四个表贴焊盘和一条竖直锁线。`KEY_B` 靠近可写窗口上缘，`LED_A` 可以从锁线的上方或下方通过。输入文件仅描述物理尺寸、层、网络和允许窗口。每次运行重新生成临时工程身份。[输入尺寸](board.json)

同一个矩形窗口下，每个网序获得 20,000 个搜索状态的总预算。先布 `LED_A` 时它占用上方通道，后续的 `KEY_B` 在本次网格内无路可走。先布 `KEY_B` 时两根都能通过。规划器在比较网序时预留先前网络的铜和间距，保守地细分斜线包围盒。预算耗尽和给定网格未找到解分别报告。完整候选可绑定基线和 requestId 在一个新副本上执行，失败候选保留在只读比较结果中。

| 本次实机记录 | 结果 |
|---|---|
| 选定网序 | KEY_B → LED_A，2/2。反向顺序 1/2。 |
| 副本重开 | 两网各 3 段铜线，长度分别为 608.28、682.84 mil。逐网核对目标焊盘、铜连通，飞线合计 2 → 0。 |
| 保护与规则 | 两网测得最小异网线间铜边距各 10 mil，所需为 6 mil。锁线及其他保护记录一致。全板详细 DRC 从 5 项降至 1 项，剩余项对应孤立锁线。 |
| 重试 | 多网写入创建 1 个副本，回到源页重试额外副本为 0。 |
| 原生对照 | 同一次测试用相同源板、网络和层另建一个原生路由副本。两网均通过铜接触图连通验证，DRC 逐项比较没有新增。原生任务参数能限定网络和层；本次对照的 KEY_B 铜线有一段超出自定义窗口。原生走法可随运行变化。 |

[本次实机报告](run.json) · [源板画布](images/before.png) · [副本画布](images/after.png)

从仓库根目录运行。实机需 LCEDA Pro 4.1.128、`lceda-pro` 和编译好的 v0.3.0 包。评测在自己的隐藏编辑器运行。报告记录本次加载的插件来源。

```powershell
npm --prefix extension ci
npm --prefix extension run build
node extension/scripts/multi-net-benchmark.mjs --native --report ./corridor-report.json --images ./corridor-images
```

只生成能在桌面打开的工程，运行 `node extension/scripts/multi-net-benchmark.mjs --export ./shared-corridor-demo`。报告、图片目录和导出目录均使用新路径。打开导出的 PCB 后，可从项目根目录复现只读预览。

```powershell
$scope = @('--session','<session>', '--board','<pcb-uuid>', '--net','LED_A','--net','KEY_B', '--layer','1','--bounds','190,350,810,620')
node extension/scripts/multi-net.mjs @scope
```
