# L7-NET-10G-SFP

独立 TB 桥 → 82599ES → SFI → SFP+

## HOLD

HOLD     /     82599ES   /   AC6 library error. Follow Intel 331520, NOT symbol text. Verify rails, straps and NVM.

HOLD     /     Debug only. Confirm TX disable driver and safe boot straps, SFP power class, cage and inrush. Do not enable laser.

HOLD     /     No PCIe endpoint approval. Power integrity, coupling, reset and flash straps require Intel checklist and validation.

## 验收计划（未执行）

先消除 AC6 符号冲突，核对 1.2V、时钟、NVM、Tx 禁用，再验证 x4 协商和光模块热插拔、LOS、PRBS。

原理图外部边界与单引脚网络见 Open-nets.csv。未完成器件资料复核和独立保护验证前不得通电。