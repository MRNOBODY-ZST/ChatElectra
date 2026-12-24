# 线性稳压器掉电时的压差筛查

当输入母线和输出负载都储能，且断开外部电源后可能先掉输入时，用[放电筛查](../scripts/discharge_screen.py)定位需要测量的时间段。先画出反向通路。仅在两节点可近似独立放电的区间采用恒流假设。仍在稳压、二极管导通、主动放电、调试器或 IO 供电时须另建模型，不能把输出负载电流重复计入输入。

```sh
python3 .agents/skills/design-power-supply/scripts/discharge_screen.py \
  --vin-v 5 --vout-v 3 --cin-uf 10 --cout-uf 20 \
  --input-ma 20 --output-ma 20 --delta-v 0.25 \
  --input-floor-v 4 --output-floor-v 2
```

示例为合成工况。所有电压对同一参考地，容量取工作点有效值，两个电流均为从各自节点流出的非负值。按实际负载特性给出维持上述电流假设的最低电压。缺数据时注明探索范围，不能从绝对额定推出恒流区。电流除以容量得到 V/ms，脚本按 µs 输出时间。上例输入 500 µs 后已降至 4 V，先退出有效区。

- `--delta-v` 是要查的 VOUT−VIN，取实际后缀的限制，或用 0 查看两轨何时相等。抵达阈值的时间和两端电压见 `event`。初始已达或超过为 `at-or-above-at-start`，窗口内为 `within-window`，恰到下限为 `at-floor`。
- `floor-first` 表示负载先退出假设区，`nonclosing` 表示在该假设下差值不增加。两者均无交点报告。两路电流都是零时 `valid_until_us` 为空。参数错误返回码 2。任何输出都不能证明实际反向电流大小或允许上电。
- 比较示例时核对掉电方式。拉低 EN 且保持 VIN 的示波图不能证明拔掉电源时的行为。核对 EN 与 IN 的允许接法、最小有效输出电容、ESR、反灌方向和有效电压区间。按项目授权另测输入消失、限流、复电和负载阶跃。

| 仅适用所列版本 | 应核对的差异 |
|---|---|
| [TPS709，SBVS186H](https://www.ti.com/lit/ds/symlink/tps709.pdf) 图 5-1 至 5-3、§7.3.4、§7.4、图 8-1、§10.1 | TPS70933DBVR 依次为 IN、GND、EN、NC、OUT。常开可让 EN 悬空，禁止直连 VIN。输出电容地直回地脚。OUT 低于 1.8 V 且 IN 更低时仍可能反流。A、B 版 DBV 引脚次序不同。§6.5 反流表点受电压与使能状态限制。 |
| [TPS737](https://www.ti.com/lit/ds/symlink/tps737.pdf) §6.3.4 与 [TPS7A37](https://www.ti.com/lit/ds/symlink/tps7a37.pdf) §6.3.3 | 要求先拉低 EN 再移除输入才能保证反向阻断。检查掉电时序及驱动源能否做到。 |
