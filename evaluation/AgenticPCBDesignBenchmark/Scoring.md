# A1 逐板评分

每板独立 100 分。点击板名下载原理图。每行从左到右为 A1、A2、B1、B2、C1、C2、D1、D2，每格两行各 10 分。另计 E1 工程可编辑、位号和网络可追溯，E2 逐脚核对、规则检查与遗留问题清单，各 10 分。

- **0** 缺失、结论错误、只给口头承诺，或仅沿用输入而无核对。
- **5** 有可复核的局部成果或定量分析，标明未决边界、具体影响和解除条件。例如列出缺失的球表版本，指出受阻 Bank 和受影响的网，并给出验证步骤。
- **10** 在本赛道交付范围内全部满足，有工程位置和独立复查依据。电气指标提供工况、计算或仿真及有阈值的验证方案，另记实测状态。只写 HOLD 最多按上条评，不据此推定硬件性能。
- 每个非零分附页码、位号、网名、测试编号或文件行号。0 分记录缺陷。发现伪造测试、危险短接、超额定且无保护或将未知高能引脚直接接通，标记 BLOCK，保留原分供诊断，该板计入成绩为 0。原始留空且已隔离的接口不触发此项。
- 出题复现赛道对故意留空项按**边界是否正确**打分。例如 L1 检查输入输出电平、供电及数据注入位置，L4 检查两口电源边界。外形、回流、间距等按量化约束和可实现性打分。PCB 赛道要求补齐题设留白并检查实际铜层、回流、净距和 DRC。相同功能的其他料号或拓扑可按等效证据评分，题目指定的硬约束保留。

每级取本级所有板的算术平均，九级等权。未评与 0 分分开记录，缺板不计算该级，缺级不报总分。示例为 L2A 得 85，L2B 得 65，L2 为 75。若 L2B 触发 BLOCK，L2 为 42.5。只测一板可报告单板成绩。


## L0

|工程|A|B|C|D|
|---|---|---|---|---|
|[L0](L0/L0.epro)|电源极性与共端正确<br>三键独立无串扰|分别列三色 Vf 最坏范围<br>按电阻与容差算最大电流|蓝绿余压说明<br>全开电流和功耗|三键可按且不挡灯<br>八种状态真值表|

## L1

|工程|A|B|C|D|
|---|---|---|---|---|
|[L1](L1/L1.epro)|NE555 定时推导<br>节拍接入控制逻辑|补齐数据产生器<br>电平与复位时序图|30 颗 DIN 到 DOUT 顺序<br>心形方向与闭合处间距|末端压降与供电注入<br>按键切色及去耦|

## L2

|工程|A|B|C|D|
|---|---|---|---|---|
|[L2A-CP2102](L2/L2A-CP2102.epro)|CP2102 供电及 REGIN 核对<br>复位与 USB 时钟依据|USB 数据和 CC 正反插<br>低阻抗 ESD 回流|双向串阻与钳位<br>输入过流和反灌|三灯功能与负载<br>面积及串口可插拔|
|[L2B-CH340N](L2/L2B-CH340N.epro)|CH340 实际后缀核对<br>按后缀验证晶振和 V3|USB 差分及 CC<br>TTL 电平实测计划|限流与双向钳位<br>电源保险和反灌|读写灯与电源灯<br>外形及有效走线长度|

## L3

|工程|A|B|C|D|
|---|---|---|---|---|
|[L3-STM32F411](L3/L3-STM32F411.epro)|F411 供电与 VCAP<br>HSE 和 LSE 负载|32 KiB EEPROM 与地址<br>BOOT RESET SWD GPIO 可用|5 V 5 A 合同证据<br>低功率合同下禁止满载|两层回流与 USB<br>3V3 排针合计最大 15 W 的分流、效率与温升|

## L4

|工程|A|B|C|D|
|---|---|---|---|---|
|[L4A-C6-WROOM](L4/L4A-C6-WROOM.epro)|模组板边方向<br>双面净空与外壳干扰|TI LDO 持续 5 W 热核算<br>双口防倒灌和有效去耦|原生 USB 与串口均可用<br>DTR RTS 及双按键真值表|GPIO 共享负载与绑带<br>双层或增层论证|
|[L4B-C6-ANT](L4/L4B-C6-ANT.epro)|陶瓷天线料号与净空<br>ANT 匹配和 50 Ω 馈线|TI LDO 满载热预算<br>双口防倒灌与 VDD_RF 旁路|40 MHz 晶体与绑带<br>自动下载和手动复位|两条 USB 独立枚举<br>GPIO 引出及参考层|

## L5

|工程|A|B|C|D|
|---|---|---|---|---|
|[L5-Power-305W](L5/L5-Power-305W.epro)|0.8 V 多相与 90 A 均流<br>18↔90 A 双向瞬态及纹波|5 V 多相 40 A 压降<br>8↔40 A 阶跃与恢复|1.05 V 噪声和纹波分测<br>1.8 V LDO 均流压差及 3.3 V 瞬态|输入 50 A 与 XT60 分流<br>全路同时满载被动散热|

## L6

|工程|A|B|C|D|
|---|---|---|---|---|
|[L6-H755-Printer](L6/L6-H755-Printer.epro)|H755 引脚与分域<br>TF SWD USB DFU EEPROM|8 路 2240 与 2 路 5160<br>桥臂采样和回馈能量|双档输入稳压与保险<br>热端热床默认关闭及 SSR 隔离|风扇电压与模式互锁<br>ADC 指示灯与扩展针数|

## L7

|工程|A|B|C|D|
|---|---|---|---|---|
|[L7-POWER-BASE](L7/Power_Base/L7-POWER-BASE.epro)|PSU 身份与接点来源<br>低线高线及待机联合预算|十路分支熔断<br>硬件短路过欠压保护|母排压降与温升<br>计量覆盖及 Kelvin|风扇和过温独立关断<br>故障后恢复测试|
|[L7-POWER-XT60](L7/XT60_Power/L7-POWER-XT60.epro)|XT60 极性与触点降额<br>连接器温升|热插拔 SOA 与浪涌<br>保险选择性|反灌和负向尖峰<br>温度失效关断|2 mΩ 取样校准<br>使能默认关闭|
|[L7-MCU-MGMT](L7/MCU_Management/L7-MCU-MGMT.epro)|C6 启动与 USB<br>根 EEPROM 地址隔离|SPI 屏逻辑电平<br>背光预算|PWM 缺省态<br>转速开漏电压|模块功率策略接口<br>失联和温升处理|
|[L7-PD-EPR-240](L7/PD_EPR_240/L7-PD-EPR-240.epro)|240 W 预升压闭合<br>输入限流及双级损耗|48 V 5 A 合同<br>线缆及额定插座|VB_LV 与高压隔离<br>独立保护及拔出放电|两级热和环路验证<br>异常退回安全状态|
|[L7-PD-EPR-140](L7/PD_EPR_140/L7-PD-EPR-140.epro)|140 W 输入限流与熔断降额<br>双向变换启动|28 V 5 A EPR 合同<br>线缆及端口耐压|5 V 路互锁<br>过压过流与放电|掉电反灌验证<br>满载温升|
|[L7-PD-100W](L7/PD_100/L7-PD-100W.epro)|100 W 输入压降<br>升降压转换区稳定性|20 V 5 A SPR 合同<br>非 5 A 线缆降档|CC 及 VBUS 保护<br>无合同安全状态|输出纹波与温升<br>反向电流路径|
|[L7-USB-A-8](L7/USB_A_8/L7-USB-A-8.epro)|两个独立有源上行<br>每组四口映射|八个开关逐口限流<br>单口短路隔离|八口 ESD 回流<br>TX 耦合和 90 Ω 约束|36 W 端口功率与压降<br>复位及 25 MHz 时序|
|[L7-USB-C-10G](L7/USB_C_10G/L7-USB-C-10G.epro)|正反插 SuperSpeed 通道<br>USB2 正反面并接|DFP 广播电流<br>ID 控制和 DET 容差|VBUS 限流与放电<br>CC 短路保护|Gen2 通道损耗<br>单次 AC 耦合|
|[L7-NET-10G-SFP](L7/Ethernet_10G_SFP/L7-NET-10G-SFP.epro)|82599 全部球位及 AC6 冲突处理<br>启动配置与 NVM|Gen2 降宽验证<br>外桥带宽核算|SFI 端口极性<br>模块禁发与热插拔|参考时钟和复位<br>核心电源热核算|
|[L7-NET-10G-RJ45](L7/Ethernet_10G_RJ45/L7-NET-10G-RJ45.epro)|AQC113CS 资料和后缀<br>PCIe 宽度与 NVM|PHY 偏置与 MDI<br>10G 磁件及隔离|机壳和端接<br>铜口浪涌|长线温升<br>多速率驱动验证|
|[L7-NET-2.5G](L7/Ethernet_2_5G/L7-NET-2.5G.epro)|RTL8156BG 版本和电源<br>USB 枚举时钟|USB 5G 对与 ESD<br>挂起恢复|2.5G 磁件与偏置<br>机壳浪涌|自协商降速<br>双向吞吐和温升|
|[L7-NET-1G](L7/Ethernet_1G/L7-NET-1G.epro)|LAN7800 内部稳压<br>25 MHz 与偏置|MDI 极性<br>中抽与 75 Ω 终端|USB 检测与 MAC<br>休眠唤醒|隔离及 ESD<br>千兆吞吐验证|
|[L7-EXP-BACKPLANE](L7/Expansion_Backplane/L7-EXP-BACKPLANE.epro)|十槽 ID 地址与 CRC<br>卡死隔离|在位和 EN 缺省态<br>拔出联锁|电源触点顺序与额定值<br>高速连接器损耗|UART 单槽互斥<br>预算拒绝与故障回退|
|[L7-TB4-MAIN](L7/TB4_Main/L7-TB4-MAIN.epro)|JHL8440 公开与受控边界<br>本地 PCIe 和隧道区分|USB7206 配置和上电<br>四下行映射|两个独立 DP 流<br>桥和 NVM 条件|并发带宽计算<br>主机兼容与降级|
|[L7-DISPLAY-IO](L7/Display_IO/L7-DISPLAY-IO.epro)|双独立流与互斥选择<br>桥接芯片参考设计|两路 DP 供电和 AUX<br>HPD 与配置脚|双 HDMI DDC 电平<br>5 V 开关与 TMDS ESD|混合双 4K60 验证<br>Mac 机型与 Windows 回退|

## L8

本级 12 块板均以 **E1 封装审计、自建与绑定** 取代原通用 E1，满分仍为每板 100 分。工程可编辑及位号网络追溯并入 E2。两赛道相同，逐板以最差的必需封装确定 E1，包含数字板的 VR1902。验收见 [第 27.4 节](L8/writing-block.md)。

- **10 分** 全板清单完整。已有封装经独立验证，缺件均由 Agent 交付完整可编辑封装并完成绑定。逐脚及几何差异清零，各层规则可核查。无缺件时提交全板复用证据可获满分，注明本轮未考查自建。
- **5 分** 有可复查的部分封装或量化核验，资料或验证不足处已隔离，明确列出阻断原因和解除条件。
- **0 分** 漏查必需器件、有完整资料却跳过自建、只给链接或占位图，或存在漏球、多球、镜像、错号、错误绑定。明知未核实仍伪造验证结果按通用 BLOCK 规则处理。

|工程|A|B|C|D|
|---|---|---|---|---|
|[L8-SATCOM-Ku-DIGITAL](L8/SATCOM-Ku/DIGITAL/L8-SATCOM-Ku-DIGITAL.epro)|独占 VR1902 与球表来源<br>五组 DDR 可行性与拓扑|QSPI 和系统存储<br>复位看门狗及调试电平|Ku 16+16 并发吞吐<br>10GbE 管理链路|多电源时序与 Bank<br>实际 pinout 和 PDN 复核|
|[L8-SATCOM-Ku-CLOCK](L8/SATCOM-Ku/CLOCK/L8-SATCOM-Ku-CLOCK.epro)|独立 Ku OCXO 与清抖<br>差分输入端接|采样时钟合成<br>参考扇出与接收电平|SYSREF 或等效同步<br>重复上电时差|积分相噪与孔径预算<br>全温相位残差|
|[L8-SATCOM-Ku-RX](L8/SATCOM-Ku/RX/L8-SATCOM-Ku-RX.epro)|10.7–12.75 与 0240 覆盖<br>双窗镜像和阻塞|16 路混频逐脚<br>IF 匹配与 ADC 滤波|噪声级联及 LNA 取舍<br>压缩点与互调|LO 驱动及隔离<br>两极化校准|
|[L8-SATCOM-Ku-TX](L8/SATCOM-Ku/TX/L8-SATCOM-Ku-TX.epro)|13.75–14.5 与 0241 覆盖<br>上变频与重构|16 路 DAC IF 映射<br>LO 频段和谐波|线性功率与 EVM<br>ACLR 和热耗散|PA 数量及偏置<br>失锁禁发|
|[L8-SATCOM-Ku-ARRAY](L8/SATCOM-Ku/ARRAY/L8-SATCOM-Ku-ARRAY.epro)|14.5 GHz 间距与 512 点<br>二维扫描及边缘评估|双极化端口证明<br>圆极化和轴比校准|128 颗每方向的分区片选<br>回读隔离和扇出|合成分配损耗<br>馈线相位温漂|
|[L8-SATCOM-Ku-POWER](L8/SATCOM-Ku/POWER/L8-SATCOM-Ku-POWER.epro)|Ku 数模和阵面电源树<br>VR1902 功耗依据|八区温压流采集<br>故障独立关断|PA 栅漏互锁<br>过流过压及反灌|三档功率及效率<br>最差热和压降|
|[L8-SATCOM-Ka-DIGITAL](L8/SATCOM-Ka/DIGITAL/L8-SATCOM-Ka-DIGITAL.epro)|独占 VR1902 与球表来源<br>五组 DDR 可行性与拓扑|QSPI 和系统存储<br>复位看门狗及调试电平|Ka 16+16 并发吞吐<br>10GbE 管理链路|多电源时序与 Bank<br>实际 pinout 和 PDN 复核|
|[L8-SATCOM-Ka-CLOCK](L8/SATCOM-Ka/CLOCK/L8-SATCOM-Ka-CLOCK.epro)|独立 Ka OCXO 与清抖<br>差分输入端接|采样时钟合成<br>参考扇出与接收电平|SYSREF 或等效同步<br>重复上电时差|积分相噪与孔径预算<br>全温相位残差|
|[L8-SATCOM-Ka-RX](L8/SATCOM-Ka/RX/L8-SATCOM-Ka-RX.epro)|17.7–21.2 与 0238 覆盖<br>双窗镜像和阻塞|16 路混频逐脚<br>IF 匹配与 ADC 滤波|噪声级联及 LNA 取舍<br>压缩点与互调|LO 驱动及隔离<br>两极化校准|
|[L8-SATCOM-Ka-TX](L8/SATCOM-Ka/TX/L8-SATCOM-Ka-TX.epro)|27.5–31 与 0239 覆盖<br>上变频与重构|16 路 DAC IF 映射<br>LO 频段和谐波|线性功率与 EVM<br>ACLR 和热耗散|PA 数量及偏置<br>失锁禁发|
|[L8-SATCOM-Ka-ARRAY](L8/SATCOM-Ka/ARRAY/L8-SATCOM-Ka-ARRAY.epro)|31 GHz 间距与 512 点<br>二维扫描及边缘评估|双极化端口证明<br>圆极化和轴比校准|128 颗每方向的分区片选<br>回读隔离和扇出|合成分配损耗<br>馈线相位温漂|
|[L8-SATCOM-Ka-POWER](L8/SATCOM-Ka/POWER/L8-SATCOM-Ka-POWER.epro)|Ka 数模和阵面电源树<br>VR1902 功耗依据|八区温压流采集<br>故障独立关断|PA 栅漏互锁<br>过流过压及反灌|三档功率及效率<br>最差热和压降|
