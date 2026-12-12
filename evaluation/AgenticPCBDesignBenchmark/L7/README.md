# ModularDock · L7 原理图评审版 A0
嘉立创在线工程 AgenticPCBDesignBenchmark 的 15 块 L7 板。可逐个导入下列嘉立创专业版 .epro，每个文件只包含一份原理图及其库。已核对压缩包完整性、页 UUID、位号和在线引脚网络。未在另一个账号重新导入。无 PCB 或固件。**禁止投板或据此直接接入 PSU 和大功率负载。**

[54 页合订图](L7-Schematics.pdf) · [逐板检查](Documentation/Checks.csv) · [全部单引脚网络](Documentation/Open-nets.csv) · [总 BOM](BOM/All.csv) · [接口映射](System/Links.csv)

|独立原理图|PDF 起页|页数|器件数|悬空警告|
|---|---:|---:|---:|---:|
| [L7-POWER-BASE](Power_Base/L7-POWER-BASE.epro) | 1 | 2 | 46 | 4 |
| [L7-POWER-XT60](XT60_Power/L7-POWER-XT60.epro) | 3 | 2 | 26 | 2 |
| [L7-MCU-MGMT](MCU_Management/L7-MCU-MGMT.epro) | 5 | 2 | 33 | 1 |
| [L7-PD-EPR-240](PD_EPR_240/L7-PD-EPR-240.epro) | 7 | 5 | 97 | 7 |
| [L7-PD-EPR-140](PD_EPR_140/L7-PD-EPR-140.epro) | 12 | 5 | 97 | 7 |
| [L7-PD-100W](PD_100/L7-PD-100W.epro) | 17 | 5 | 97 | 7 |
| [L7-USB-A-8](USB_A_8/L7-USB-A-8.epro) | 22 | 7 | 185 | 18 |
| [L7-USB-C-10G](USB_C_10G/L7-USB-C-10G.epro) | 29 | 2 | 37 | 7 |
| [L7-NET-10G-SFP](Ethernet_10G_SFP/L7-NET-10G-SFP.epro) | 31 | 5 | 48 | 123 |
| [L7-NET-10G-RJ45](Ethernet_10G_RJ45/L7-NET-10G-RJ45.epro) | 36 | 2 | 35 | 31 |
| [L7-NET-2.5G](Ethernet_2_5G/L7-NET-2.5G.epro) | 38 | 2 | 29 | 21 |
| [L7-NET-1G](Ethernet_1G/L7-NET-1G.epro) | 40 | 3 | 56 | 10 |
| [L7-EXP-BACKPLANE](Expansion_Backplane/L7-EXP-BACKPLANE.epro) | 43 | 4 | 75 | 0 |
| [L7-TB4-MAIN](TB4_Main/L7-TB4-MAIN.epro) | 47 | 4 | 81 | 50 |
| [L7-DISPLAY-IO](Display_IO/L7-DISPLAY-IO.epro) | 51 | 4 | 69 | 17 |
|合计| |54|1011|305|

## 审图入口
- [架构与预算](System/Architecture.md)、[电源、管理及 USB](System/Review.md)、[网络与整机](System/Integration.md) 和 [数据手册](Datasheets/README.md)。对 240W 的热预算使用双级修正值。主机、PSU、EPR 输出、盲插与部分 NIC 有实质设计缺口。
- 每板 Review.md 记录功能链和测试建议。BOM.csv 只统计已放置的器件。Pin-to-Net.csv 为在线回读的引脚号与网络名，名称来自导出符号，Intel AC6 已注明冲突。Netlist.json 按位号与针脚归一化。空网名为图中未接引脚，NC 处理仍需逐芯片审核。
- DRC.json 是嘉立创原理图检查结果。Open-nets.csv 单列只有一个器件脚的网络，便于按信号名查找。即使某根线接到多个器件，也可能仍缺电源、板间连接器或控制器。回读一致只证明按预定网表画出。没有做电路仿真、PCB DRC 或实物测试。
- 先查 [82599 球位核对](Ethernet_10G_SFP/82599-pin-audit.csv)，再看 PDF 第 33 页 AC6。PD 的 DC12、PRE16、VAC、VB_PORT、VB_LV 是不同网络。USB-A 根上行在第 24、25 页。显示接口在第 52、53 页。
- [验收计划](Test_Plans/System.md) 与 [约束输入](PCB_Rules/Constraints.md) 供后续阶段评议。
