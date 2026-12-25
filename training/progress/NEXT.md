# 第 29 轮交接

[T0017 · v00 · blocked](0090b0634cc04576b390bdbfb401d536/0029.json) · [Skill 复盘](../skill-log/0090b0634cc04576b390bdbfb401d536/0029.md)

- 阶段　compare，未决写入　无
- 批次　lab-20261225-20，剩余 110.4 分钟，可新开 2 题
- 其他限制　连续授权续批。只读阻塞复盘，未写入第三方原始工程。调用量和 Token 未知，无额外付费。
- 已核　M01 CH32V003A4M6 最小系统。网页 BOM 为 13 行 19 件，下载 epro2 实读 15 个 PCB 组件、23 网、65 脚。原理图 U1 A4M6 SOP16，VDD pin 15，VSS pin 14，PD1/SWIO pin 7，PD7/NRST pin 11。C1 为 VCC-GND 100 nF，C2 为 PD7-GND 100 nF。原理图 ERC 有 1 个属性警告。PCB 零飞线但 DRC 报 1 个 Import Changes Netlist Error。比较仅 20/23 网一致，LED3↔PW、SW1↔RST。尚未摆件、清线或改板。
- 风险　网页 BOM 的 F4P6、RT9080、C0603 与同版 epro2 的 A4M6、无稳压器、C0805 冲突。公开工程需要另存，未写入。不能把 PCB 零飞线视为正确。缺少同版本更新来源，不能推断哪一侧应覆盖。
- 恢复依赖　取得同一版本的工程身份或获准的修订说明，核 LED3/PW 与 SW1/RST 的唯一映射。保留 training/runs/T0017/work/ref 只读。
- 下一步　先核同版身份和位号漂移。若不能确认，暂停 M01，转 I01。同步后重新导入网表、冷开和检查 23 网，再试 C1 旁路与排针出口。
