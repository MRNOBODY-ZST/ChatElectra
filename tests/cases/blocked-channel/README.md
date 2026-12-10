# 案例 C · 两个可走层上的闭合隔断

两层 PCB 上，普通网 KEY_IN 的两个顶层焊盘分别位于锁定矩形铜环的里面和外面。顶层、底层各有四段 GUARD 铜，投影位置相同。工程允许两层和垂直过孔，约束为保持所有锁铜并避免异网短接。[输入尺寸与验收约定](board.json)

## 复现

在仓库根目录运行。需要 Node.js 22+、LCEDA Pro 4.1.128 和可连接的官方 CLI。

```powershell
npm --prefix extension ci
npm --prefix extension run build
node extension/scripts/blocked-channel.mjs --report ./case-c-run.json
```

脚本创建隔离工程，保存并重开源板，在工程内创建一个独立工作副本。求解、证明和 DRC 都读取此副本的真实对象。结束时重新打开已保存的源板，比较锁铜、焊盘、网表及规则记录摘要、飞线和整份 DRC。可用 `--export ./case-c-project` 单独生成可在桌面打开的源工程。输出目录或报告文件需要尚未存在。

## 怎样判定不可达

每个可用铜层上都必须有相同投影的四条完整矩形边。证明器独立核对层、锁定属性、异网身份、端点闭合，以及每个圆形焊盘的整个铜面处于内侧或外侧。任何连接这两个焊盘的连续路径在 XY 投影上都必须经过矩形边界。垂直过孔保持 XY 坐标，因此换层也会在某一铜层碰到 GUARD。这个证据在格点分辨率改变时仍然成立。只要出现开口、铜环错位、未覆盖的层或端点边界不明，证明器返回 `unknown`。格点搜索的状态另列在报告的 `search` 字段。

两层共 8 根锁线，0 段新增目标铜，目标网保留 1 根飞线，初始的未连接 DRC 项逐条匹配。报告包含两次读回的设计摘要、两个焊盘 ID 和每层四个隔断对象 ID。[实机验收记录](../../../docs/evidence/blocked-channel.json)

用 `--model` 可以让外部 Codex 在新一份夹具上读取本次真实板号、端点所在侧和各层四个阻隔对象 ID，选择继续搜索、请求更多证据或停止恢复。在本次调用中模型选择 stop-and-restore，回报的板号、两层和全部八个对象与几何证据逐项相同。控制器随后重开源板并核对设计摘要与完整 DRC。[模型选择与实际恢复记录](../../../docs/evidence/blocked-channel-model.json)

### 用 Claude Code 读取同一个封堵案例

本机需要能调用模型的 Claude Code CLI。以下命令创建独立的两层夹具，让 Claude 通过受限工作台分别查询目标网 `KEY_IN` 和保护网 `GUARD`。控制器提供这次副本板号、矩形和两端点所在侧，实际焊盘及锁线 ID 由模型通过 `inspect_route_net` 读回。执行器核对 CLI 的工具调用、返回数据、服务端调用记录以及两层的几何证书，再重开源板核验。模型超时或判断不符时，报告会同时记录模型失败和已完成的工程恢复检查。

```powershell
python companion/chatelectra.py run blocked-channel --harness claude
python companion/chatelectra.py verify <本次运行ID>
```

用 `--harness codex` 或已有的 `--model` 可以复现 Codex 对照。两种入口共用同一几何、飞线、设计摘要与 DRC 判据。Codex 对照根据控制器给出的实测观测回答；Claude Code 还必须自行调用只读 MCP 取得原生对象 ID。

初次接入的两次 Claude 实跑通过了两个网的 MCP 读回及独立证书核对，随后均在最终答案校验阶段被拒收。第一次用时 24.731 秒，旧版校验只报告答案不一致；第二次用时 20.520 秒，诊断到行动选择与封堵证明不符。这两次的旧日志保留了拒收原因，当时还未保留具体回答。每次拒收后都核对了源板设计摘要、锁铜、飞线和 DRC，新增目标铜均为 0。[第一次失败回执](claude/attempt-1.json) · [第二次失败回执](claude/attempt-2.json)
