# ChatElectra 开发进度 · 2026-12-19

**当前状态**　L0、L1 和 L2 的两款 USB 转串口板已有可复查的归档结果。新增的绕行检测器和过孔必要性分析器已接入 Codex 与 Claude Code 的 [PCB 布线 Skill](../.agents/skills/pcb-routing-style/SKILL.md)。本轮只读复算导出文件，未改动在线工程或发布新的插件安装包。

[两款 L2 的原理图、PCB 和重开记录](../evaluation/AgenticPCBDesignBenchmark/Results/L2-Run03.md) · [离线工具用法与判定边界](../.agents/skills/pcb-routing-style/references/route-audit.md) · [上次交接及历史限制](Agent_Handoff_2026-12-11.md)

## 为什么要加这两项检查

L2 Run03 保留了 Run02 的器件位置和过孔。两版普通走线超过 2 mm 的斜段和非标准角度都降到零，但 CP2102 版普通走线增加 6.48 mm，CH340N 版增加 5.51 mm。原板保存重开时 DRC 和飞线均为零。线路是否绕远、换层是否值得，还需要比较可走通的其他方案。

**绕行检测。** 按实际焊盘、过孔和分支拆分线路，保留原宽度和全部异网障碍。在内存移开目标支路，分别试原端点和同一铜岛的其他接入点。用连续线段净距和整网显式铜连通复核候选。另列短转角版本。指定孔径后还可比较增加两颗过孔的捷径。

**过孔必要性。** 逐孔清点并保护关键网络。对简单往返换层，先看直接回层会与什么相交，再试两端锚点间的同层重走。显式选择邻网后比较两种走线顺序，也可试算指定双焊盘器件的平移或旋转。没有候选时保留原因、计算窗口和预算。

## L2 Run03 实测

两版都保留整板障碍，仅对 `RXD`、`TXD`、`RX_L`、`TX_L` 四条普通信号网搜索。默认步长 5 mil，每次最多 12,000 个状态，同层主候选至少节省 0.5 mm。统计的是有候选的原支路数，短转角对照不重复计数。

| 归档板和报告 | 网络 | 直线 | 过孔 | 有更短同层候选的支路 | 过孔清点 |
|---|---:|---:|---:|---:|---|
| [L2A CP2102](evidence/route-audit/L2A.md) | 18 | 162 | 27 | 1 | 21 颗保护，3 对信号孔在固定邻线下未找到同层替代 |
| [L2B CH340N](evidence/route-audit/L2B.md) | 17 | 141 | 19 | 4 | 19 颗保护，未发现普通信号换层对 |

### L2A 的两个决策

[查看逐项对照、实际图元和长度变化](evidence/route-audit/L2A-options.md)

- **RXD 绕过灯区。** 整网含 4 个焊盘，共 25.497 mm。U1.25 到 U4.3 支路原长 16.697 mm，固定层候选为 15.412 mm，最长斜段 2.874 mm。短转角版本长 15.784 mm，最长斜段 1.976 mm。试用 12/20 mil 通孔后，另一条候选长 7.235 mm，代价为新增 2 颗孔和 4.476 mm 底层走线。两孔中心为 (675, 165) 和 (845, 180) mil。
- **RX_L 换层。** e70 和 e72 之间的底层线只有 1.270 mm，直接搬回顶层会与 R7 到 LED3 的 e317 短路。保持 LED3 朝向，先布 RX_L 再布 RXD，两网合计可少 2 颗孔、缩短 0.338 mm，最长斜段增至 3.412 mm。改用短转角后仍少 2 颗孔，总长增加 0.703 mm。允许 LED3 原地转 180° 并重排串阻支路时，可少 2 颗孔、缩短 0.901 mm，需确认灯排阴极方向和装配要求。

每种候选都从原板独立出发。RXD 的捷径和 RX_L 的邻线重排会使用同一片区域，不能把各项节省量直接叠加。这里的铜长均按平面导线中心线统计，不含孔壁。原板的 DRC 记录不能替代候选的实际复验。

### 搜索预算的影响

L2A 的 RXD 在 2.5 mil 步长、12,000 个状态下触发 `budget-exhausted`。把每次搜索预算提高到 60,000 个状态后，找到可缩短 1.443 mm 的同层走法。比较结果时应同时报告预算，不能把一次搜索未命中解读为过孔必需或路径最短。

## 复算

从仓库根目录执行。示例使用 POSIX shell 和已安装 Shapely 2.1.2 的 Python 虚拟环境。输出写入临时目录，不覆盖归档。省略 `--format markdown` 即可取得完整 JSON，包括坐标、阻挡图元、联动对象和截断标记。

```sh
out="$(mktemp -d)"
set -e
audit=.agents/skills/pcb-routing-style/scripts/route_audit.py
results=evaluation/AgenticPCBDesignBenchmark/Results
a="$results/L2A-CP2102-Run03/L2A-CP2102-Run03-PCB.epro"
b="$results/L2B-CH340N-Run03/L2B-CH340N-Run03-PCB.epro"
for name in L2A L2B; do
  if [ "$name" = L2A ]; then pcb="$a"; else pcb="$b"; fi
  python3 "$audit" "$pcb" --signal-net RXD --signal-net TXD --signal-net RX_L --signal-net TX_L \
    --special-net USB_P --special-net USB_N --format markdown > "$out/$name.md"
done
python3 "$audit" "$a" --net RX_L --net RXD --signal-net RX_L --signal-net RXD \
  --neighbor-net RXD --neighbor-net '$1N41' --try-pose LED3,0,0,180 --bridge-mil 12,20 \
  --format markdown > "$out/L2A-options.md"
for file in L2A.md L2B.md L2A-options.md; do
  cmp "$out/$file" "docs/evidence/route-audit/$file"
done
```

## 验证和下一步

- **回归。** [几何读取](../tests/test_pcb_geometry.py)、[绕行](../tests/test_route_audit.py)、[过孔](../tests/test_via_audit.py)、[邻线与器件](../tests/test_local_reroute.py)、[双孔跨接](../tests/test_bridge_trial.py) 覆盖 L0 至 L2 的 10 份归档。逐件比对 1,443 条直线和 283 颗过孔。9 份附有逐脚表的归档另核对了 1,080 个焊盘。运行 `python3 -m unittest discover -s tests`，有仓库固定的两份外部 KiCad 样板时 54 项全通过。缺样板时两项历史测试跳过。
- **工程。** [干净检出检查](../companion/check_checkout.py) 的 11 组检查通过，含插件构建、358 项扩展测试、57 项 Node 评测、8 项副本验收脚本测试。此流程隔离了外部样板缓存，按各测试自己的条件跳过依赖外部资料的项目。macOS 的临时目录如经符号链接重定向，调用检查程序前把 `TMPDIR` 设为实际路径。副本验收脚本已支持仅有 `python3` 的环境。
- **限制。** 当前试算针对两层、直线铜和可解析的顶层封装。没有重建铺铜、计算阻抗、模拟回流、审核全部网类和局部规则，也未验证器件外形及制造可行性。复杂分支、盲埋孔、多层参考面、受约束网络和未建模图元需要单独复核。
- **下一步。** 先在获准的 L2A 副本比较 RXD 短转角和双孔方案。核对准入规则、底层地铜与 C5 回流，重铺、DRC、查飞线、保存重开后重新测量。把工程师的改选条件和负例纳入[布线学习计划](ChatElectra_Project_Plan.md#09--怎样让-ai-逐步学会布线)，在未参与规则调整的其他设计家族盲测。当前进度是可重复的工程检查，候选排序模型尚未训练。
