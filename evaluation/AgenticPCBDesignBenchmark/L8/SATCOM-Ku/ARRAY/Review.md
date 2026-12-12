# L8-SATCOM-Ku-ARRAY

分区译码与 SPI 缓冲

## HOLD

HOLD     /     One broadcast domain shown. Replicate per direction. No direct beamformer wiring before I/O voltage, return path and command timing review.

HOLD     /     B0/B1 serve group 0. C000 to C157 are select nets, not device references. Verify addressing fanout and isolate failed branches.

HOLD     /     P1-P2 RX only. TX uses second control input. No direct beamformer wiring before I/O voltage, return path and command timing review.

HOLD     /     TB0/TB1 serve group 0. TX000 to TX157 are select nets, not device references. Verify addressing fanout and isolate failed branches.

## 验收计划（未执行）

14.5 GHz 间距与 512 点，二维扫描及边缘评估。双极化端口证明，圆极化和轴比校准。128 颗每方向的分区片选，回读隔离和扇出。合成分配损耗，馈线相位温漂。

原理图外部边界与单引脚网络见 Open-nets.csv。未完成器件资料复核和独立保护验证前不得通电。