# 案例 A 的供电与返回支路

从 0.5.0 冻结运行生成的源板区域快照中选取 VCC、GND、AREF 的全部直线，以及 U1 和 C1 至 C4 在这三个网上的焊盘，共 97 个原生对象。原快照有 641 个对象，本目录快照的 `extraction` 字段保留其 SHA-256、筛选范围与运行 ID。引脚对采用案例 A 预设的器件意图。C3 只预登记了 U1.18 的 AVCC 支路。[输入定义](../board.json) · [数据](snapshot.json) · [逐段读数](review.json)

| 电容与对应 MCU 引脚 | 供电或 AREF 支路中心线 | 返回支路中心线 |
|---|---:|---:|
| C1 → U1.4 / U1.3 | 118.5530 mil | 106.4165 mil |
| C2 → U1.6 / U1.5 | 未在本方法识别的铜中确认 | 325.4875 mil |
| C3 → U1.18 | 152.0155 mil | 未指定返回引脚 |
| C4 → U1.20 / U1.21 | 101.1898 mil | 114.9627 mil |

每个长度对应一条真实线段序列，起止端点落在焊盘内切圆内。同层铜段按宿主坐标量化至 1 nm 后的共同端点连接，长度不含焊盘内部和器件。C2 的返回支路值得在画布上复核。覆盖范围不含跨层过孔、铜面、非共端的 T 接、管脚内部和实际高频回流。缺少该种线段序列时，仍需另查其他铜；零飞线也不能量出电感或验证去耦效果。

```powershell
python companion/decoupling.py tests/cases/mcu-2l/decoupling/snapshot.json tests/cases/mcu-2l/decoupling-pins.json --board eec644a8024765c8 --revision 66b49ac3910ab305d25ad3be64ac6c84c088f810da2b4e5d2c682e51dfcd336e
```
