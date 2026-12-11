# ChatElectra 本地 PCB 知识库

这个目录收录 297 张工程知识卡。63 份 ChatElectra 冻结材料与 22 份厂商来源（乐鑫指南的 3 个源文件，加上 TI、Microchip、ST、Analog Devices、Infineon、AMD 的 19 份 PDF），共提供 687 处证据。源码和实测材料可定位到修订和行号，原厂 PDF 可定位到文档版次、页码和表格。每张卡写明适用范围、仍需采集的输入和出处。普通查阅只需 Python 3.11+ 和支持 FTS5 的标准库 SQLite。

```powershell
python knowledge/kb.py scopes
python knowledge/kb.py scopes --match TinyFPGA
python knowledge/kb.py search "飞线为什么过不去？怎么查挡住它的对象？" --limit 2
python knowledge/kb.py search "规则间距和实际铜边距各是多少？" --scope locked-guard
python knowledge/kb.py search "差分对跨层时如何安排地回流？" --scope esp32s3-native-usb --limit 1
python knowledge/kb.py search "顶层地铜本来就少，晶振旁还要留隔离区吗？" --scope esp32s3-crystal --limit 1
python knowledge/kb.py search "U0TXD 串阻放在哪里？" --scope esp32s3-uart --limit 1
python knowledge/kb.py search "同一 byte 的 DQ 到 DQS 偏斜上限" --scope am64x-am243x-ddr4 --limit 1
python knowledge/kb.py search "AVR AREF 去耦典型值" --scope avr-decoupling --limit 1
python knowledge/kb.py search "3.3V 主电源线最少多宽" --scope esp32s3-layout --limit 1
python knowledge/kb.py search "两只高速旁路电容能不能共用过孔" --scope am64x-am243x-ddr-board --limit 1
python knowledge/kb.py search "LPDDR4 需要 VTT 吗" --scope am64x-am243x-lpddr4 --limit 1
python knowledge/kb.py search "debugWIRE 时复位上拉最小多大" --scope avr-hardware --limit 1
python knowledge/kb.py search "ESP32-PoE 板框线宽导入后变了多少" --scope holdout-v2 --limit 1
python knowledge/kb.py search "Qwiic Twist 的 84 项 LINE 差异都是修改旧线吗？只取目标新线能否通过？" --scope holdout-v2 --limit 1
python knowledge/kb.py search "ESP32-PoE Rev D 过孔补充钻带为什么多出 234 条" --scope holdout-v2 --limit 1
python knowledge/kb.py search "Qwiic Twist 支柱孔与 J7 底面的阻焊开窗比原厂多多少" --scope holdout-v2 --limit 1
python knowledge/kb.py search "Qwiic Twist 0.6.1 额外新增的 84 段铜是哪一层哪个网？" --scope holdout-v2 --limit 3
python knowledge/kb.py search "GND 和 ENCODER_A 的网对分层规则校准后，25 mil 以外的地铜改变多少？" --scope holdout-v2 --limit 1
python knowledge/kb.py search "TinyFPGA 可见窗口补 LED 后铜段和 DRC 怎样变化？" --scope holdout-v2 --limit 1
python knowledge/kb.py search "P1 定点缩放返回原画面后像素差异多少？" --scope locked-guard --limit 1
python knowledge/kb.py search "底层 /ESP_EN 到三种铺铜并集的 Gerber 净距区间是多少？" --scope holdout-v2 --limit 1
python knowledge/kb.py search "TinyFPGA 的 C6、C8、H8 都是电源网，为什么仍有两根飞线？" --scope holdout-v2 --limit 1
python knowledge/kb.py search "TinyFPGA 的 LED 补线后为何严格验收仍为 failed" --scope holdout-v2 --limit 1
python knowledge/kb.py search "TinyFPGA 原理图 GND 的两处交点分段后，还差哪十个单脚？" --scope holdout-v2 --limit 1
python knowledge/kb.py search "配对副本的 Import Changes 还在吗，P1 和 P2 的网表有电气器件吗？" --scope holdout-v2 --limit 1
python knowledge/kb.py search "TinyFPGA 排针怎样按违规坐标核实位号？" --scope holdout-v2 --limit 1
python knowledge/kb.py search "已打开 A 板的图元定位 p95 包括哪些阶段？" --scope mcu-2l --limit 1
python knowledge/kb.py search "KEY1 首次修复为什么停在板框" --scope key-gle --limit 1
python knowledge/kb.py search "KEY1 到 GND 和 VUSB 铺铜的光绘铜边净距" --scope key-gle --limit 1
python knowledge/kb.py show lceda.net-rules
```

默认只查 `lceda-pro`，覆盖工程身份、网络类和单位、直连诊断、布局预览、写入副本、取消/重试、锁线保护、完整 DRC、搜索预算。样板测量和厂商数值须显式指定相应范围。确认端点属于 ESP32-S3 原生 USB 时才选 `esp32s3-native-usb`。CP2102N 等桥接器需要其自身的资料。无证据返回 `no_evidence`；命中也需核对 `requires`。一张包含相似关键词的卡只提供查阅线索。每项 `citations` 含文档修订、原文、章节和页码或行号、来源链接、抓取日期及 SHA-256。文本来源用 UTF-8、统一 LF，PDF 按原始文件字节求散列。

### 在本机加入自己的设计资料

可以显式导入带文本层的 PDF、UTF-8 Markdown 或文本，例如某一块板的连接器朝向、允许改动清单、厂家已确认的工艺约束。每份资料使用工程范围、文档 ID 和标题。以下命令从根目录运行，文件名和范围换成实际工程。

```powershell
python knowledge/local_library.py import ./design-notes.md --scope project:controller-r1 --id layout --title "控制板 R1 布局约束"
python knowledge/kb.py search "J5 缺口朝向" --scope project:controller-r1 --mode hybrid
python knowledge/local_library.py source --scope project:controller-r1 --id layout --sha256 <引用中的完整摘要>
```

PDF 导入需要本机能执行 Poppler 的 `pdftotext`。例如导入自己的数据手册后，可在同一个 Harness 会话中 `kb_search` 找到资料，用 `kb_pdf_page({scope,document,sha256,page})` 阅读该物理页，页内有剩余文本时传回 `nextOffset`。页内行号对应 Poppler 的保布局文本，核对示意图、合并表头或脚注时应打开原页。导入回执列出没有可抽取文字的页，全扫描 PDF 可先生成带文本层的副本。原始 PDF 字节保存在本地的对应修订。以下用法可读取单页或导出该版原件。

```powershell
python knowledge/local_library.py import ./datasheet.pdf --scope project:controller-r1 --id datasheet --title "控制器数据手册"
python knowledge/local_library.py source --scope project:controller-r1 --id datasheet --sha256 <原文件摘要> --page 20
python knowledge/local_library.py source --scope project:controller-r1 --id datasheet --sha256 <原文件摘要> --out ./saved-revision.pdf
```

实测导入原厂 TI SPRACU1A（30 页，959,989 字节），搜索 DRS37 命中物理第 20 页第 17–29 行，再经真实 stdio MCP 读回该页；导出的旧版 PDF 字节与原件完全相同，SHA-256 为 `2e070dcb654ee57e5614a22ddad0ccb6873fd90c805308aa8ac39a77b4bf7bb0`。[TI 原始 PDF](https://www.ti.com/lit/an/spracu1a/spracu1a.pdf#page=20)

导入器按标题与源行切块，在事务中同时更新全文索引和稀疏向量索引。再次导入同一 ID 会更新当前版本，旧文本仍可按 SHA-256 复核。同一 MCP 进程的下一次查询即可发现新范围。搜索只在调用者指定的范围内进行。私有文档的摘录在查询时会返回给当前 Harness，选择导入材料时请考虑所用模型服务的数据约定。

Windows 默认库位于 `%LOCALAPPDATA%\ChatElectra\libraries\<本仓库路径摘要>\notes.sqlite3`。设置 `CHATELECTRA_KB_LIBRARY` 可指定固定文件，备份它即可保留历史与索引。知识 MCP 保持只读，文件导入使用上面的本地命令。

### 让 Harness 直接查询

知道板名或料号时，可调用 `kb_scopes({"match":"TinyFPGA"})`。从 `matchingCards` 选中符合问题的标题，把它的 `id` 传给 `kb_show`，即可核对原文及适用条件。目录每页默认 8 张内置卡，最多 20 张。`hasMore` 为真时，用同一筛选词和 `nextOffset` 续页；命令行对应 `scopes --match <关键词> --limit <数量> --offset <偏移>`。本机项目资料按 `scopes` 返回的 `project:` 范围检索。

在项目根目录运行 `python knowledge/mcp_server.py` 可启动本地 stdio MCP。服务名建议取 `chatelectra_knowledge`。`kb_scopes({})`、`kb_search({query,scope?,limit?,mode?})` 和 `kb_show({id})` 用于查找资料。`kb_check_impedance({observation})` 对照 ESP32-S3 的阻抗报告，`kb_check_ddr4_skew({observation})` 按 TI DRS37 对照 DDR4 单个 byte 的归一化 PCB 布线报告。每次调用都会检查知识卡版本。MCP 与 CLI 使用同一索引与判定逻辑，工程观测由调用方传入。

DDR4 检查以板 UUID 与固定板版、控制器和 DRAM 引脚映射、八个 DQ、所属 DQS 对、包含相同参考的报告记录为输入。结果保留每行的引脚、报告位置、有符号原值与绝对值。合成例中 DQ13 为 2.001 ps，超过 2 ps 上限，正负 2 ps 均在边界内。运行 `python knowledge/kb.py check ti.ddr4-byte-skew --input knowledge/examples/ddr4-drs37.synthetic.json` 可以重放；此数据不代表实板测量。[输入示例](examples/ddr4-drs37.synthetic.json) · [Codex 和 Claude Code 的操作流程](../.agents/skills/review-ddr4-byte-skew/SKILL.md)

Codex CLI 0.175.0、配置模型 `gpt-6.2-astra` 的一次中文实测耗时 44.42 秒。测试在临时目录只启用本项目知识 MCP；模型先调用 `kb_scopes`，再分别查询 `cp2102n-usb` 和 `esp32s3-native-usb`。前者得到 `no_evidence`，后者首位命中 `esp32s3.usb-impedance`，模型准确返回 90 Ω、±10% 和乐鑫固定修订的 L402。要用自己的模型账号重跑，可运行 `python knowledge/check_model.py`；脚本从实际 JSONL 提取工具入参及返回结果，用固定的来源和数值断言核验。此次提示显式要求查知识库，未评估自动选择 Skill 的能力。

### 如何检索

第一次查询会在当前用户缓存目录创建 SQLite 索引，Git 工作树只保存可审核的数据和程序。Windows 缓存在 `%LOCALAPPDATA%/ChatElectra`；Linux 和 macOS 使用 `$XDG_CACHE_HOME/ChatElectra`，或 `~/.cache/ChatElectra`。不同仓库位置使用独立子目录，可通过 `python knowledge/kb.py --cache-dir <目录> index` 更换缓存位置。卡片、证据或检索器版本变动会触发事务内重建。查询不访问网络，也不读取当前 EDA 工程。

FTS5 使用 BM25 对标题、别名、摘要加权。中文按连续双字切分；英语料号、D+/D−、方法名和带下划线的网名保留为可精确匹配的词项。第二路把中英词项、双字片段及简单英文词形存成归一化的稀疏 TF-IDF 向量，查询时按余弦相似度排序。默认 `--mode hybrid` 用倒数排名融合两路；可选 `lexical` 或 `vector` 独立查询。当前小语料使用精确向量扫描，不需下载模型。增补同义表达可修改知识卡的 `keywords`。

### 有适用条件的阻抗检查

通过 `python knowledge/kb.py check esp32s3.usb-impedance --input observation.json` 可把已有场求解报告给出的差分阻抗与厂商区间对照。输入中的几何和介质参数用于记录计算条件；此程序本身不求解电磁场。`solverReport` 填报告标识或路径，保留原报告复核。以下输入仅作字段演示。

```json
{
  "device": "ESP32-S3", "interface": "native-usb", "pairConfirmed": true,
  "pairNets": ["USB_DP", "USB_DM"], "boardRevision": "example",
  "referenceLayer": "L2-GND", "dielectricHeightMm": 0.12, "dielectricDk": 4,
  "copperThicknessUm": 35, "traceWidthMm": 0.15, "pairGapMm": 0.15,
  "solverReport": "synthetic-example", "predictedOhm": 92
}
```

程序输出 `within_predicted_range`、`outside_predicted_range`、`unknown`（含所缺字段）或 `inapplicable`（器件或接口不符），同时给出规则版本与原文。模型预测范围与 81、99 Ω 边界的比较有正反测试。回流过孔和参考面卡仅供审查。

### 维护与复验

```powershell
python knowledge/verify_sources.py --worktree
python knowledge/verify_sources.py --fetch
python knowledge/evaluate.py
python -m unittest discover -s knowledge
```

增加条目时，在 [证据清单](evidence.json) 登记来源修订、版权归属、定位与少量必要原文；在 [知识卡](cards.json) 说明适用范围、限制和引用 ID。新增设备范围须在 `SCOPES` 注册，并为该范围添加正例及型号不匹配反例。第一条核验命令检查本地固定修订及工作树漂移，列出受影响卡片。第二条命令还会访问清单中固定修订的乐鑫源码，核对全文哈希与每段引文。浅克隆没有历史对象时，以工作树文件与固定哈希核对。

当前的开发问题集含 333 个正例与 33 个无证据问题，每道正例指定一张应召回的卡。按首位和前五位统计，BM25 分别命中 297/333 和 332/333，稀疏向量命中 297/333 和 333/333，两路融合命中 297/333 和 333/333。三种模式均正确返回 33 个空结果。仅使用 BM25 时，英文 “Retrying after timeout” 问题仍未召回重试卡。评测脚本打印该机的内存索引热查询 p95，计时从索引就绪后开始。[开发问题集](queries.json)

项目资料较多时，稀疏向量使用 SQLite 倒排表，按作用域和查询词取得相关行，选出候选后才读取卡片原文。既有 0.5.0 本地资料库仍可读，下一次有内容变更的导入会建立新索引。在单作用域的 3,200 段合成资料上，28 个查询各重复 3 次，混合查询 p95 从 32.016 ms 降至 2.168 ms。三种模式的前五个 ID、分数及余弦值各自与原实现完全一致。此处只计已建库的内存热查询。运行 `python knowledge/benchmark_search.py` 可重放，`--engine` 可指定旧检出的 knowledge 目录。[数据与口径](../docs/evidence/knowledge-search-performance.json)

另有 6 道在运行前冻结的问答，测模型能否引用实测值、读对厂商型号条件以及在资料缺失时保留未知。一次真实 Codex CLI 0.175.0 会话中，配置模型 `gpt-6.2-astra` 对 5 个范围各查询一次，耗时 43.39 秒。3 道数值题的数值、单位和必要段落链接全部正确。另 3 题关于 UART 串阻阻值、顶层地铜面积阈值、其他收发器的 USB 容差，全部返回 unknown。提示中给出了范围并明确要求使用 MCP，两个晶振问题在同一上下文回答。该实验衡量给定条件下的工具使用，模型自主发现范围和开放式提问的误用率仍需单独评测。运行 `python knowledge/audit_model.py` 可开启一次新的模型评测。[冻结题目与判据](audit-questions-v1.json) · [真实查询及原始答案](audit-result-v1.json)

在同一组六道冻结题上，另用 Claude Code 2.1.90 运行只读知识 MCP，模型回报 `claude-opus-4-6`。一次带 JSON 输出约束的会话用时 35.15 秒，完成 7 次知识工具调用。3 题的数值、单位和指定出处齐全，3 题在证据不足时给出 unknown。6 题中有 5 题实际查询了题目指定的作用域；对另一款收发器的题，模型查询了默认范围，所以该题的专属范围检查未通过。之前两次运行未能形成可评分结果，一次末条输出无法解析，一次调用超出测试允许的工具集合。重放命令为 `python knowledge/audit_model.py --harness claude`。[Claude 实际查询、模型答案与逐题结果](audit-result-claude-v1.json)

### 厂商资料归属

ESP32-S3 的十七张卡（原生 USB、外置主晶振、UART0 七张，`esp32s3-layout` 范围的叠层、电源、射频、Flash、SDIO、触摸和模组净空十张）摘引并改写了 Espressif Systems 的《ESP Hardware Design Guidelines》，来源为同一固定提交下的 `pcb-layout-design.rst`、`shared/pcb-power-layout-four-layer.inc` 和 `esp32/esp32-touch-sensor-pcb-layout.inc`。英文引文保留原文，中文摘要缩小适用对象，并增加工程核查所需字段。上述引用、十七张改编卡以及 [ESP32-S3 逐条检查表](../.agents/skills/review-esp32s3-layout/references/esp32s3-pcb-layout.md) 依 CC BY-SA 4.0 提供。[固定版本原文](https://github.com/espressif/esp-hardware-design-guidelines/blob/170d5a258999e94495d0f8eb1a2e41196adc8d5c/docs/en/pcb-layout-design.rst#L392-L405) · [晶振布局原文](https://github.com/espressif/esp-hardware-design-guidelines/blob/170d5a258999e94495d0f8eb1a2e41196adc8d5c/docs/en/pcb-layout-design.rst#L82-L135) · [UART 原文](https://github.com/espressif/esp-hardware-design-guidelines/blob/170d5a258999e94495d0f8eb1a2e41196adc8d5c/docs/en/pcb-layout-design.rst#L326-L330) · [源项目许可说明](https://github.com/espressif/esp-hardware-design-guidelines/blob/170d5a258999e94495d0f8eb1a2e41196adc8d5c/README.md) · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)

案例 A、四器件 ECO、案例 C 的新记录分别使用 `mcu-2l`、`eco-4l` 和 `blocked-channel` 作用域。例如运行 `python knowledge/kb.py search "垂直过孔能绕过两层闭环吗" --scope blocked-channel --limit 1`。

TI SPRACU1A 与 Microchip AN2519 按文档编号、版次和官方 PDF 字节的 SHA-256 固定；库内仅收录可搜索的简短引文与中文适用条件。使用 `python knowledge/verify_sources.py --fetch` 可重新下载核对。该维护命令使用 Poppler 的 `pdftotext` 验证页内引文；日常离线查询不需要 PDF 解析器。TI 的卡分三个范围：第 1 章通用叠层与旁路电容用 `am64x-am243x-ddr-board`，第 2 章 DDR4 用 `am64x-am243x-ddr4`，第 3 章 LPDDR4 用 `am64x-am243x-lpddr4`。AN2519 的电源去耦用 `avr-decoupling`，RESET、编程接口和晶体用 `avr-hardware`。两份 PDF 的完整中文检查表在对应审查 Skill 的 `references/` 下。DDR4 的 2 ps 对应指定控制器、同一 byte 的 DQSn 到 DQn 和表 2-7 的计量条件。AVR 的 100 nF 在 AN2519 模拟供电章节表述为典型值。[TI SPRACU1A，表 2-7](https://www.ti.com/lit/an/spracu1a/spracu1a.pdf#page=20) · [Microchip AN2519，第 6 页](https://ww1.microchip.com/downloads/en/Appnotes/00002519A.pdf#page=6)

2026-12-11 增加的 17 份 PDF（TI SCAA082A、SNVA021C、SNLA387、SWRA640H；Analog Devices MT-031、MT-094、MT-101；ST AN4879、AN5373、AN2867、AN1709；Microchip DS00005358A；Infineon 栅极驱动笔记与 XDPS2201E 布局规则；AMD UG1099 v2.0、UG583 v1.19 中文版、UG863 v1.12 中文版）同样按版次和 SHA-256 固定，版权归各自厂商所有。库内只有中文转述、数值和简短引文，PDF 本身不在仓库里。AMD 三份由使用者本地提供；UG583 与 UG1099 不是最新修订版，对应 Skill 要求签核前对照现行版本复核数值。中文版 PDF 的引文是中文原文。

`eco-4l-bank` 可查 44 件四层板的引脚身份和两轮改位。`555-breather` 可查前置练习的 SPICE 波形与重开结果。`mcu-2l` 的制造交付、进度用时和实际铜支路来自对应的真实运行。查询“C2 到 U1.5 的去耦返回支路”，可取得该板的中心线长度与几何方法所覆盖的范围。

六板第二轮与独立诊断使用 `holdout-v2`。例如查询 `python knowledge/kb.py search "早期未采样的超时能确定是首次读树吗" --scope holdout-v2 --limit 1`，可核对哪些槽位实际返回了作业号、模型绑定或只有宿主超时。

可见窗口的证据按板和任务查询。TinyFPGA-BX 用已安装的 0.6.1 在配对副本上补 LED，重开 PCB 标签后还剩 19 项 DRC。锁线夹具在已安装 0.6.1 的宿主上单独加载 0.7.0 私有包，验证点位导航、焦点和画面返回；往返的首末图像素相同，设计摘要相同。用 `holdout.tinyfpga-visible-led` 与 `locked-guard.visible-navigation` 可分别回读固定来源与具体行号。[可见 LED 配对副本](../docs/evidence/visible-led/README.md) · [可见点位导航回执](../docs/evidence/visible-navigation-070.json)

Qwiic Twist 的 ENCODER_A 在同样重铺顶层后有两组数据。未补偿导入间距时，原版和配对副本约为 6.099 mil；为唯一顶层 GND 母区与 ENCODER_A 配置网对铜间距后，两者均达到 10.099213–10.100000 mil。第二组修复臂在距任意目标顶层导线超过 25 mil 处仍有约 0.105099 mm² 地铜变化。可分别查询 `holdout.qwiic-top-refill` 和 `holdout.qwiic-top-pair-isolation`，核对对应制造图和条件。[按网对分层的实机对照](../evaluation/rule-regression/qwiic-top-pair-rule/README.md)

要核对 Qwiic Twist 的镜像焊盘，在同一作用域查询“JP7.1 翻面后落在哪一层”，或运行 `python knowledge/kb.py show holdout.qwiic-ground-pad-layers`。卡片将 13 个 GND 接点的层别对到原生回执。三个通孔的孔径只在源封装中有数值，验证导入后的孔径与金属化仍需读取原生焊盘的孔字段。[保真对照](https://github.com/MRNOBODY-ZST/ChatElectra/blob/d03ccf9950ed69939e0f8ec617961ec35e30cdbd/evaluation/FIDELITY.md#L19-L25) · [重开后的原生焊盘记录](https://github.com/MRNOBODY-ZST/ChatElectra/blob/415404d51464b746d37302e96b0c4ac820e140ce/evaluation/outline-regression/copper-gap/rebuilt-project.json#L1546-L1626)

查看冻结 BMP280 的导入态，运行 `python knowledge/kb.py show holdout.bmp-cs-pour-frame`。该阶段底层 CS 缺口的四页查询仅识别一个 GND 覆铜边框，尚无关联填充。返回的 8 mil 是这份工程的间距规则，实际铜边距留待取得轮廓后测量。[实机读取窗口和原始回执](https://github.com/MRNOBODY-ZST/ChatElectra/blob/90560899c213e365e10a294436bf3141410e3f60/evaluation/rule-regression/bmp280-region/README.md#L7-L17)

BMP280 的独立控制研究和 0.5.1 覆铜状态可在 holdout-v2 查询 holdout.bmp-cs-rebuild-controls 与 holdout.bmp-region-state-051。前者分别列出两组研究对照的保存重开结果，第二组还核实了关联接口与全局清单之间的完整填充路径多重集。后者记录规划窗口内的 GND Pour 边框、no-linked-region 和没有布线副本。这两组试验记录了各自的填充状态。后续单独导出制造图量距的回执见下文。[BMP280 重建对照](https://github.com/MRNOBODY-ZST/ChatElectra/blob/90872d7148caf883bf715f7a30f918f7fc738a93/evaluation/rule-regression/bmp280-region/README.md#L28-L42) · [第二组独立复测](https://github.com/MRNOBODY-ZST/ChatElectra/blob/03c6b2d3d2386325a7a7ddbb77b8a5ad0f19f610/evaluation/rule-regression/bmp280-region/README.md#L48-L52) · [0.5.1 规划器回执](https://github.com/MRNOBODY-ZST/ChatElectra/blob/ab1edbdc79a8ba5717dabeac0463b7d2023f5563/evaluation/rule-regression/bmp280-region-051/README.md#L1-L5)

在 `holdout-v2` 范围查询“BMP280 底层 CS 到 GND 的 Gerber 净距”可获得新测量卡 `holdout.bmp-gerber-clearance`。同版光绘含额外的 10 mil 圆笔描边。该段铜的光绘间距约 8.10 mil，卡片包含上下界、注册到光绘中的目标线、独立数值复算和适用的 PCB 版本。[实际制造图测距](../evaluation/rule-regression/bmp280-copper-capture/README.md)
