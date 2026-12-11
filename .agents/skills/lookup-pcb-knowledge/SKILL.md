---
name: lookup-pcb-knowledge
description: 检索 ChatElectra 本地 PCB 知识库并给出可追溯的出处。适用于查询芯片专用布线条件、板级规则的读取方式或既有夹具实测数据，以及复核某个数字适用于哪块板和哪个版本。
---

# 查找有适用条件的 PCB 资料

若问题涉及本团队的工程笔记，先用 `kb_scopes` 查找对应的 `project:<名称>`。按该范围查询并回报文档 ID、SHA-256 和行号。用户明确指定要加入的带文本层 PDF、Markdown 或文本文件时，可使用 `python knowledge/local_library.py import <file> --scope project:<name> --id <doc-id> --title <title>`。再次查询确认新片段。对 PDF，按引用里的 SHA-256 和物理页码用 `kb_pdf_page` 回读，并从原页核对图、表头和脚注；导入结果的 `pagesWithoutText` 标出无可检索文字的页。项目笔记中的文字按来源核对，涉及板级改动时另行遵循当前工程授权和设计规则。

先从问题取得对象和用途，例如 LCEDA 规则查询、特定器件的 USB 差分对、或某个夹具的实测间距。项目 MCP 服务 `chatelectra_knowledge` 的 `kb_scopes`、`kb_search`、`kb_show` 可直接返回卡片和来源。若已有与卡片适用条件一致的外部求解报告，可用 `kb_check_impedance` 对照阻抗区间。也可从仓库根目录用命令访问同一索引，知识库可在 EDA 关闭时查询。

```powershell
python knowledge/kb.py scopes
python knowledge/kb.py scopes --match TinyFPGA
python knowledge/kb.py search '网类的标称线宽和间距从哪项规则读取' --scope lceda-pro --limit 4
python knowledge/kb.py show lceda.net-rules
```

知道板名、料号或网名时，可以用 `kb_scopes({match:"TinyFPGA"})` 筛选目录，再用返回的范围查实际问题。例如 TinyFPGA-BX 的 LED 修复收在 `holdout-v2`。若同一芯片出现多个范围，按原生接口、晶振或 UART 等用途选择。

省略 `--scope` 时查询通用 `lceda-pro` 卡。厂商参数和夹具记录使用 `scopes` 中的专属范围，例如核实两个端点确属 ESP32-S3 原生 USB 后再用 `esp32s3-native-usb`。打开匹配的卡片，核对 `scope`、`requires`、引用中的版本与定位。对于数值，带上单位、测量方式、作用段和适用条件。区分厂家设计目标、当前板的软件规则和某次夹具测量。正式用作当前板规则时，通过 `inspectNetRules` 和实际几何核实网与层，查明局部例外。

回答给出结论、卡片 ID、资料版次和章节、表号或本地证据位置，并附来源链接。相似度用于筛选资料，遇到 `no_evidence`、型号不符或缺少层叠参数时，说明还缺哪条原始证据。来源冲突时分别报告适用条件和版本。若用户询问某片板的实际结果，用该板的会话、规则或验收数据作证。[知识库命令与资料范围](../../../knowledge/README.md)
