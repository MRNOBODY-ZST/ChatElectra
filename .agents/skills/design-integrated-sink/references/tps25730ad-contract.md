# TPS25730AD 固定 5 V / 5 A 合同静态复核

只查 **VBUS 供电、单向受电、失配即断开** 的 AD 版快照。工具不访问设备和网络，不写寄存器，不运行固件。结果中 `load_authorized` 和 `firmware_authorized` 恒为 `false`。禁止用退出码、结论或脚本作使能、供电、喂狗或固件放行依据。

## 输入与复测

用 Python 3 标准库。命令行 `python -B .agents/skills/design-integrated-sink/scripts/tps25730ad_contract.py` 从标准输入读取一个至多 4096 字节的 ASCII JSON 对象，无参数。只传下表八个地址，键形如 `0x1A`，值为完整十六进制读响应，可用空格隔开每字节。第一个字节为 Byte Count，后面是小端有效载荷，排除总线地址、寄存器号、ACK 和 PEC。拒绝短读、额外字节、非字节值、重复地址和附加字段。不传工程、日志、令牌或文件路径。

Python 接口 `audit_snapshot({0x1A: bytes.fromhex("05 0d 00 10 00 00"), ...})` 使用整数键及原始 `bytes`。在仓库或解包后的训练包根目录运行以下命令，末行仅演示合成样例。

```sh
python -B tests/test_tps25730ad_contract.py -v
python -B -O tests/test_tps25730ad_contract.py
python -B -c "import sys, json; sys.path.insert(0, 'tests'); import test_tps25730ad_contract as t; print(json.dumps({hex(a):v for a,v in t.SAMPLE.items()}))" | python -B .agents/skills/design-integrated-sink/scripts/tps25730ad_contract.py
```

测试使用合成帧。在四组电压范围中穷举 Battery 的全部 1024 个功率编码，覆盖 160 个历史原因编码和 512 种供电源、开关、legacy 及 Rp 组合。逐个翻转正例有效载荷的 720 位，确认授权字段始终为假，关键位变化不再得到静态一致。还有些变化允许通过，例如插头方向和未计数槽位。测试不操作硬件。

| 退出码 | status | 含义 |
|---|---|---|
| 0 | `consistent_static` | 所支持的静态字段一致，仍缺外部证据 |
| 1 | `inconsistent` | 字段与目标配置或彼此冲突，详见 issues |
| 2 | `invalid_input` | 数据形态、地址、长度或 Byte Count 错误 |
| 3 | `unsupported` | 版本、保留位、组合或编码需人工核对 |

先拒收结构不完整的输入。结构完整时，若有明确冲突，返回 `inconsistent` 并同时列出未识别项。仅存在保留或不支持的内容时返回 `unsupported`。例如表 4-6 的 0x26[39:38] 为 0 或 3、表 4-12 的 0x40[12:8] 为 2 或 3 都是保留编码，不能归为已知故障。0x1A[25:24] 的 2、0x26[14:12] 未列出的值以及复位和恢复原因中的未列值同样需要核对。实际发生时间和当前是否仍在故障中都无法由原因字段单独确定。

## 判据和适用版本

依据 TI [SPMU380 2026-07 图 2-3、表 3-1](https://www.ti.com/lit/ug/spmu380/spmu380.pdf#page=5)、[表 4-5 至 4-12](https://www.ti.com/lit/ug/spmu380/spmu380.pdf#page=11)、[§6.1](https://www.ti.com/lit/ug/spmu380/spmu380.pdf#page=28) 和 [SLVSJG8A 表 8-5 至 8-8](https://www.ti.com/lit/ds/symlink/tps25730a.pdf#page=36)、[表 9-1](https://www.ti.com/lit/ds/symlink/tps25730a.pdf#page=41)。长度由各表最高位推得，只支持全长响应。下列长度不含 Byte Count。

| 地址 | 字节数 | 静态判据 |
|---|---:|---|
| 0x1A | 5 | 已连接，状态 6 或 7，UFP 受电，非 legacy，VBUS 状态 1 或 2 |
| 0x26 | 5 | [39:38] 为 2，[14:12] 为 3。表 3-1 将 AD 的 PP3 映射到 PP_HV |
| 0x30 | 29 | 首字节低三位给出 1–7 个有效源 PDO，第一项固定 5 V / 5 A |
| 0x33 | 29 | 接收方第一项固定 5 V / 5 A，可加表 9-1 所述 5–5 V / 5 A Variable 项 |
| 0x34 | 6 | 低 32 位须逐位等于选中的源 PDO。另核 [41:32] 控制副本。[47:42] 保留 |
| 0x35 | 4 | [31:28] 仅接受位置 1，无 GiveBack 和失配。[19:10] 和 [9:0] 均为 500。通信和挂起位分别与 0x33 及 0x37 对照 |
| 0x37 | 8 | [6] 为 1，失配自动关断。[3] 为 0，保留失配报告。[61:52] 门槛 25 W，[21:12] 上限 5 A。主机指定时要求 5–5 V、最低 25 W。自动计算时查 0x33，不把停用字段当设定值 |
| 0x40 | 4 | PD 及 Type-C 均受电，有 Rp，[12:8] 软复位、[21:16] 硬复位和 [27:22] 故障恢复原因均为零 |

四个字节构成一项 PDO，未计数槽位即使非零也只留提示，绝不参与匹配。按 ST 官方 [类型](https://github.com/STMicroelectronics/stm32-mw-usbpd-core/blob/a20a2cdb95c3589b2112aa6c4052a8c376e197db/inc/usbpd_def.h#L1487-L1501) 和 [位域](https://github.com/STMicroelectronics/stm32-mw-usbpd-core/blob/a20a2cdb95c3589b2112aa6c4052a8c376e197db/inc/usbpd_def.h#L2378-L2537) 解析固定、Battery、Variable、PPS。固定项 [19:10] 每步 50 mV，[9:0] 每步 10 mA。额外源项仅核基本类型、范围、顺序及空槽。固定电压范围限定在 5、9、12、15、20 V。Battery 和 Variable 只查 5–20 V，PPS 只查 3.3–21 V，均不作为此处的目标合同。未做 USB-IF 合规认证。

### Battery PDO 的功率与电流

Battery 的 [29:20]、[19:10] 分别给上下限电压，每步 50 mV，[9:0] 给最大功率，每步 250 mW。对这条 5 A 路径，5 A × 50 mV = 250 mW，故可直接按整数编码比较。功率超过最高电压乘 5 A 时，即使取最高电压也无法在该路径上提供声明的功率，返回 `inconsistent`。只有在电压区间低端超出时，返回 `unsupported`，不推定全区间均可用。此规则针对本硬件的审查范围，不能据此判定其他设备违反 PD 规范。

按 SPMU380 §6.1，在无匹配 APDO、按当前策略重新选取的前提下，先比较电压合适的供电项功率，同功率优先 Fixed。合成回归固定首项 5 V / 5 A，且主机窗口为 5–5 V。第二项若是 Battery 5–5 V、25 W（`0x46419064`），首项赢得平局。换成 25.25 W（`0x46419065`）或 100 W（`0x46419190`）时后者会排在首项之前，且超 5 A，必须拒收。脚本没有重建控制器完整的选取算法。Variable 的 [9:0] 仍按 10 mA 解析。

### 生效时间与采集开销

SPMU380 §3.2、§5.3.1、§6.1 说明，已有合同时写入 0x37 通常不会自动重谈。更新策略将在下一轮协商使用。ANeg 的完成也可能只表示新 Request 已获 GoodCRC，或控制器判定无需发送。0x34 在源端接受请求后即可更新。上述事件都不能替代 PS_RDY。对每组完整输入，`notes` 均包含 `0x33/0x37.policy_application_unverified`。需要独立确认 0x33、0x37 的实际更新时间、当前合同对应的协商记录和供电稳定性。表 4-11 未使用的自动字段不参与主机设定值比较。§6.1 所述前四字节全零写入会回退到 5 V / 100 mA，不符合本检查条件。

SPMU380 §2.3.1 允许提前 STOP，本工具为获取完整证据而拒绝短读。按图 2-3，每个寄存器的独立读操作含写地址、寄存器号、读地址和 Byte Count 四个字节，再加表中有效载荷。八帧共 90 字节有效载荷，含 ACK/NACK 至少为 `(90 + 8 × 4) × 9 = 1098` 个时钟。400 kHz 时一轮至少 2.745 ms，两轮至少 5.490 ms。100 kHz 时一轮至少 10.980 ms。均未计起停时间、等待、时钟拉伸、重试、其他总线请求或主机处理。该值仅供采集预算，无法给出最坏延时或保证多寄存器原子性。

## 证据边界

- SPMU380 未明确逐字节映射。小端是本工具的解析假设，未在实机确认。0x34[41:32] 取首项 [29:20] 的解释参考[旧 TPS25730 表 2-8](https://www.ti.com/lit/ug/slvucj7/slvucj7.pdf#page=15)，不符即人工复核。旧表 2-6 的 Variable 与 Battery 编码与 ST 定义冲突，按 Variable=10、Battery=01 解析。0x35[22:20] 依 AD 手册保留处理。
- 对于 0x37 混合电压模式、非常规源列表、非零保留位、历史故障或其他合法策略，可能拒绝有效合同。自动模式推导值没有在此实测。表 4-11 位说明存在歧义，自动最小电压不能臆定为精确的 5 V。
- 分次读取可能混合新旧合同。应另查采集对象、方向、时刻、固件版本、连续读回、独立分析仪的 Source_Capabilities、Request、Accept、PS_RDY、5 A 电子标记线缆及电源。再核 VBUS 和 PP_HV、限流、重协商、掉线、尖峰、温升。未覆盖这些证据时不得声称 5 A 或下游持续输出已验证。
