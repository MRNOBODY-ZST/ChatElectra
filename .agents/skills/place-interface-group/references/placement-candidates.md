# 从实盘回读计算同面平移候选

适用于相对位置与朝向固定的单件或一组。先确定功能、可动集和固定锚点。在源 PCB 用 `inspect_placement_group` 取全组和锚点，将结果对象保存为 `snapshot.json`。坐标已是右、上为正的绝对 mil，底面不再镜像。换面、旋转、曲板边、重号焊盘或多高度装配需要单独建模。已有铜不会随器件平移。

按同版板框、器件库、贴装余量、禁布、孔、插拔面及邻件确定包络。矩形一律为左、下、右、上。用实测边界保守内接可用范围 `bounds`，外接现有可动件 `moving` 与固定障碍 `obstacles`。按实际净距预留一次，扩展后边界允许恰好相接。脚本只看显式列表，不能从引脚推断本体、层面或完整障碍。缺项先补测。

下面的 `plan.json` 用[四层板历史回读](../../../../tests/cases/eco-4l/bank/claude/output/model-south-east.json)的 `reads[0].observation` 演示固定偏移，矩形是测试输入。按当前板另取数据。每轴给出最小平移、最大平移和正步长。每行焊盘对依次是移动位号、盘号、固定位号、盘号和同一精确网名。

```json
{
  "boardId": "21fd448f4f195ca0",
  "moving": {"J2":[1070,290,1250,470],"R1":[640,300,740,360],"R2":[640,400,740,460]},
  "bounds": [0,0,1600,600],
  "obstacles": [[100,250,350,500]],
  "dx": [40,40,1],
  "dy": [-110,-110,1],
  "pairs": [["R1","1","J1","1","UART_TX_DUT"],["R2","1","J1","2","UART_RX_DUT"]]
}
```

从仓库根运行[平移筛选](../scripts/placement_candidates.py)。

```sh
python3 .agents/skills/place-interface-group/scripts/placement_candidates.py snapshot.json plan.json
```

返回原始直距、各类格点数和最多五个候选。排序先减小最差脚对直距，再比总直距和移动量。零位移可能最好。不适用这一目标时保留原来的优先级，分组比较不同方案。退出 1 仅表示给定网格无可行点，退出 2 核输入或减小搜索范围。实际试摆前重新核板版、ID、原位姿、焊盘及障碍，变化后重算。仅把复核过的 `boardId` 和候选 `moves` 交给 `previewPlacement`，按[布局入口](../SKILL.md)执行授权和重开验收。直距不能替代扇出、实际回流、装配与 DRC。
