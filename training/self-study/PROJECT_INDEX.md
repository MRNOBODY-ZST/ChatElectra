# OSHWHub 项目库

[开源广场](https://oshwhub.com/explore) · [执行清单](TODO.md) · [旧项目索引](../oshwhub-study/projects.md)

自学 L0 单功能小板、L1 MCU 最小系统、L2 接口转接、L3 多模块开发板、L4 高性能开发板、L5 SoC / FPGA / 主板。数量为选题参考，功能复杂度还取决于供电域、封装、接口速度和信号层。估值注明依据。只有在实际导入同版工程后才记作已核板。

2026-12-25 核过下表的开源工程页。除注明估算的项目外，件数按网页选中板的 BOM 展开后合计 Quantity，用位号数交叉核对。这里不扣除未装件，不能作为采购数量。板族按电路来源和复用程度保守去重，分级不依件数单独决定。

| 级别 | 来源与作者 | 件数及依据 | 功能复杂度 | 适合学习 | 状态 |
|---|---|---|---|---|---|
| L0 | [A01 NE555＆CD4017 流水灯](https://oshwhub.com/zhoubingbo/ne555cd4017-water-lamp) · 脆啵啵 | 10 行 30 件，实板 30 件 | 单功能，模拟定时驱动十进制计数，十路指示，Type-C 供电 | 追定时节点和灯序，成排阻灯逐对落盘，局部复布 | GPL 3.0，2025-02-24。[第 28 轮 T0016](A01.md) 已完成读图、试摆和两批局部复布，与 OH-01/02 同组 |
| L1 | [M01 CH32V003A4M6 最小系统板](https://oshwhub.com/sunbooshi/ch32v003) · 孙博士研究所 | 网页 13 行 19 件，epro2 实读 15 个 PCB 组件 | MCU、供电、下载和引出 | 管脚、位号漂移、去耦与排针扇出 | Public Domain，2023-11-20。网页 F4P6/RT9080 与同版 A4M6/无稳压器冲突。第 29 轮 T0017 只读阻塞，见[M01](M01.md) |
| L1 | [W01 ESP32 最小系统板](https://oshwhub.com/qq2711185814/esp32-zui-xiao-xi-tong-ban-xiang-mu) · 屈老师 | 网页 16 行 31 件，原 PCB 副本 34 个组件记录，自拟板 30 件 | 模组、下载握手、双排引出、OLED、Type-C | 原理图分组、上拉与去耦、GPIO 扇出 | GPL 3.0。[第 30 轮 T0018](W01-REVIEW.md) 已核同源 34 件，C8 试摆、补孔和原位 USB 复布。T0013–15 同族，原训练 L4 |
| L2 | [I01 GJ01 USB 转 TTL 串口下载器](https://oshwhub.com/lighting-electronic-education/ch30c-chuan-kou-xia-zai-qi-dian-deng-dian-zi) · 点灯电子科技 | 网页 17 行 27 件，下载 V1.0 为 13 行 16 件 | USB-A、CH340C 桥接、稳压、指示，无自动握手 | 对照接口脚序、数据对、串口指示与回流 | CC BY-NC-SA 3.0，禁止擅自转载。T0019 已取源，已封存，见[I01 复盘](I01-REVIEW.md) |
| L3 | [D01 黄山派 SF32LB52](https://oshwhub.com/li-chuang-kai-fa-ban/li-chuang-huang-shan-pai-sf32lb52-kai-fa-ban-v1-2) · 立创开发板 | 网页 53 行数量总和 136，归档 PCB 组件 156 / 14 | 模组、充放电、九轴、显示与音频 | 九页功能分配、板间连接、模拟与数字分区 | GPL 3.0，2026-03-20，[第 33 轮](D01-REVIEW.md) 核心板只读、屏板整板重布 |
| L4 | [D02 庐山派 K230-CanMV](https://oshwhub.com/li-chuang-kai-fa-ban/li-chuang-lu-shan-pai-k230-canmv-kai-fa-ban) · 立创开发板 | 约 200–500 件，粗估。17 页中多电源、内存及主控约 120–300，其余接口约 80–200。网页无 BOM | LPDDR4、三路摄像、DSI、Wi-Fi 与多路稳压 | 电源树、接口分组、层叠与换层回流 | GPL 3.0，2026-03-20，候选，实件数待从 PCB 清点 |
| L5 | [S01 泰山派 3M RK3576](https://oshwhub.com/li-chuang-kai-fa-ban/project_gzzvrwqn) · 立创开发板 | 193 行 885 件 | 22 页，HDMI、DP、MIPI、千兆网、USB、PCI 等 | 先拆一组高速接口，查参考层切换和多组并行扇出 | CC BY-NC-SA 4.0，V1.4，候选 |
| L5 | [X01 X86 电脑主板](https://oshwhub.com/oshwhub/dian-nao-zhu-ban) · OSHWHub | 317 行 1065 件 | 35 页，LGA1700、DDR4 双槽和 PCIe | 分页电源时序、内存通道和插槽扇出 | GPL 3.0，2025-11-05，候选。作者用于验证编辑器能力，不建议复刻 |

仅据公开页面和可获授权的本地副本学习。作品标注和平台使用说明同时保留。候选条目不计训练完成，未经同版编辑器复核的 BOM 冲突仅作待查线索。

I01 网页表另含 USB-B、U3、D1/D2、Q1/Q2、R4–R9。下载工程为单板单页、USB-A，分开记录，组装前需核版本。少折和提前偏移均断地，分段偏移通过冷开连接检查。

D01 已看公开页和专业版工程树。核心板 V1.2 与 LCD 屏板 V1.1 是两个独立 Board，[归档核查](D01-READONLY.md)显示核心九页四层、屏板一页两层。六张预览漏了三页。

## 阶段记录 · 第 32 轮 · I01 整板 · 完成

I01 T0020 完成固定布局整板重布，仍计 I01 板族。D01 继续 L3 项目库，不提前合并双板物料。

## 第 33 轮 · D01 / T0021 · 屏板整板重布

[D01](D01-REVIEW.md) 黄山派 L3/P。核心板 156 组件、104 网、BOM 136 位。屏板 14 件、19 网、BOM 13 位。仅在屏板固定原布局整板重布。先按实体板、版本与排线观察方向对接，再追同名异域的电源。实物未确认。
