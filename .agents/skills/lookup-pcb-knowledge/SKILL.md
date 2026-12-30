---
name: lookup-pcb-knowledge
description: 查本地工程知识卡、厂商适用范围、夹具实测和已导入 project 文档的原文。按卡号、版本和页码取证。当前板几何须另读。
---

# 在本地 PCB 知识库里查资料

[本地知识库](../../../knowledge/README.md)可离线检索。先区分厂商目标、软件规则读取方法、指定夹具及版次的实测结果。只在适用条件一致时引用。

## 选范围与查证

| 动作 | Harness | 从仓库根目录执行 |
|---|---|---|
| 列范围 | `kb_scopes({})` 或 `kb_scopes({match:"TinyFPGA"})` | `python knowledge/kb.py scopes --match TinyFPGA` |
| 搜中英文问题 | `kb_search({query, scope, limit})` | `python knowledge/kb.py search 'USB 差分阻抗' --scope esp32s3-native-usb --limit 4` |
| 看原卡 | `kb_show({id})` | `python knowledge/kb.py show <卡片ID>` |

- 默认 `lceda-pro` 只查通用工作流。按型号和接口选厂商范围，按板名和修订选夹具，团队文档找 `project:<名称>`。例如 `esp32s3-native-usb` 不适用于独立 USB 转串口芯片，主晶振查 `esp32s3-crystal`。
- 日常画板直接用相应设计与审查 Skill。需要追溯案例的评审可查 `project:oshwhub-routing`，以[布局](../learn-placement-style/references/oshwhub-lessons.md)或[布线](../learn-routing-style/references/oshwhub-lessons.md)证据核适用条件与撤销记录。盲测作图者不检索同题案例。
- 已知 ID 可直接 `kb_show`。列目录用空参，卡片分页带同一 `match` 和上页 `nextOffset`。按相关性筛 `found` 的 `hits`，核卡片 `scope`、`requires`、`summary` 及 `citations`。`no_evidence` 时说明范围和缺失资料，不能借用其他芯片结论。
- 答复注明卡片 ID、资料版本、定位、链接、适用条件和未证部分。数值带单位、容差、测量方法和作用区段。来源冲突时并列各自版本与条件。
- 评价当前板要用 `inspectNetRules` 查网络类、层、单位和例外，`inspectNet`、`inspectRegion` 核实际几何。条件匹配时用 `kb_check_impedance` 核外部场求解报告。厂商目标不能证明实板达标。

## 团队文档

仅导入用户指定的带文本层 PDF、Markdown 或纯文本。文档不授予改板权限。`kb_pdf_page` 只读已导入的 `project:` 文档。用引用中的文档 ID、原文件 SHA-256 和从 1 开始的物理页，每次最多取 8000 字符，按 `nextOffset` 续读至 `null`。图形、尺寸箭头和表格位置查同版原页，缺图列未证。

```sh
python knowledge/local_library.py import <文件> --scope project:<名称> --id <文档ID> --title <标题>
```

导入后复查检索，回报 ID、SHA-256、行号和 PDF 的 `pagesWithoutText`。整板审查按型号转到 [ESP32-S3](../review-esp32s3-layout/SKILL.md)、[AM64x/AM243x](../review-am64x-ddr-layout/SKILL.md) 或 [AVR](../review-avr-hardware/SKILL.md)。
