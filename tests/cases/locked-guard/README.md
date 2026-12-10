# 普通网绕过锁线

这个自制双层 PCB 放置了两个直径 60 mil 的顶层焊盘。P1 与 P2 同属普通信号网 `LED_SIG`，一段属于 `LOCKED_GUARD` 的锁定铜线横在两个端点之间。板框为 1000 × 1000 mil 的矩形。[夹具尺寸与两个可写窗口](board.json)

从仓库根目录运行下列命令。Node.js 需要 22 或更新版本。执行实机评测需要桌面 LCEDA Pro 4.1.128、可用的 `lceda-pro` 命令和构建后的 ChatElectra 插件。

```powershell
npm --prefix extension ci
npm --prefix extension run build
node extension/scripts/routing-benchmark.mjs
```

命令新建隔离的文件夹工程和隐藏编辑器，在其中依次测试封堵和绕行。若该隐藏会话已加载桥接插件，报告的 `bridge.source` 为 `installed`。若该会话的插件命名空间尚未注册，评测加载本地 `.eext` 的编译入口，来源为 `packaged-entry`。完成后关闭该窗口、清理临时工程。标准输出为 JSON 报告，退出码表示验收是否通过。用 `--report ./run-001.json --images ./run-001-images` 可将报告及同一视口的源板与副本 PNG 另存为新文件。图像取自完成独立回读和重试检查后的画布。

| 案例 | 宿主读回的验收条件 |
|---|---|
| 封堵窗口 | 锁线把允许走线的高度完全隔断。返回 `blocked`，源工程的原生设计记录摘要一致，工程树没有新增 PCB。 |
| 绕行窗口 | 同一板扩大允许窗口。直连诊断命中锁线，算法从实板数据生成拐点。副本保存重开后两端焊盘属于同一条连续的目标铜路，飞线由 1 降到 0，所有线段满足已选窗口、层、线宽与角度。 |
| 保护与重复请求 | 独立读取焊盘、锁定铜和其余原生设计记录，核对源板和副本。原请求切回源页后重试，仍返回同一副本。 |
| DRC | 完整读取两次宿主 DRC，以规则名、类型、图层、关联对象、位置和间距做多重集比较。已有违规的排序或报告序号可以变化，增加一条不同的违规会使验收失败。 |

在 LCEDA Pro 4.1.128 上，副本回读到 3 段铜线，总长 682.84 mil，与保护线的实际最小边缘间距为 10 mil。目标网飞线从 1 降到 0，整板 DRC 从 3 项降到 1 项，剩余项为保护线本身的未连接提示。[同一次运行的 JSON 报告](../../../docs/evidence/route-selected-nets.json) · [源板截图](../../../docs/evidence/locked-guard/before.png) · [副本截图](../../../docs/evidence/locked-guard/after.png)

若要在桌面里自行观察，可只生成一份供长期保存的输入工程。目标目录须尚未存在。生成器保留夹具几何和网络语义，每次分配新的工程与图元 ID，避免不同运行在宿主缓存中发生碰撞。

```powershell
node extension/scripts/routing-benchmark.mjs --export ./locked-guard-project
```

打开输出中列出的 `.eprj3` 文件，再打开工程树中的 PCB。两种窗口共用这一份源板。负向案例只收窄可写窗口，不需要改动铜线。

## 带原理图的工作台副本

从项目根目录运行以下命令。它生成新的临时工程，以独立 stdio 进程调用 `preview_routes` 和 `apply_route_copy`，在两次请求中都使用 `copyScope=board-with-schematic`。保留输出的 JSON 可查源板与副本身份、完整 DRC、保存后重新读到的三段铜和关闭宿主后的持久化回执。

```powershell
node evaluation/probe-paired-workbench.mjs "$env:TEMP/paired-workbench-$([guid]::NewGuid()).json"
```

0.6.0 实机从源 PCB `82cfaa1e2f3fe5ce` 得到副本 `0f6fac0b13b65185`。两份 PCB 各自关联一份独立的原理图和图页。重开后，682.843 mil 铜路导通，飞线 1 → 0，完整 DRC 3 → 1，剩余项指向原有锁线。相同请求再次调用后，工程仍只有两份 PCB。关闭临时会话后，从另一工作台进程读取的写入回执逐字段一致。首次试验已读回副本的铜与 DRC，但复核脚本在副本活动时试图直接关闭源板标签，后续源板和幂等检查未运行。修正标签切换并从新工程复验后全程通过。[首轮回执](paired-workbench-1.json) · [第二轮回执](paired-workbench-2.json)
