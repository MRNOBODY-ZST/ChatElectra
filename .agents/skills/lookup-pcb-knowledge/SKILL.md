---
name: lookup-pcb-knowledge
description: 检索 ChatElectra 本地 PCB 知识卡，核对芯片指南、规则读取方式或夹具实测的适用条件和出处。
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
- `found` 的 `hits` 按相关性筛选。核卡片 `scope`、`requires`、`summary` 及 `citations`，必要时用 `kb_pdf_page` 按 SHA-256 和物理页核图表及脚注。`no_evidence` 时说明范围和缺失资料，不能借用其他芯片结论。
- 答复注明卡片 ID、资料版本、定位、链接、适用条件和未证部分。数值带单位、容差、测量方法和作用区段。来源冲突时并列各自版本与条件。
- 评价当前板要用 `inspectNetRules` 查网络类、层、单位和例外，`inspectNet`、`inspectRegion` 核实际几何。条件匹配时用 `kb_check_impedance` 核外部场求解报告。厂商目标不能证明实板达标。

## 团队文档

仅导入用户指定的带文本层 PDF、Markdown 或纯文本。文档不授予改板权限。

```sh
python knowledge/local_library.py import <文件> --scope project:<名称> --id <文档ID> --title <标题>
```

导入后复查检索，回报 ID、SHA-256、行号和 PDF 的 `pagesWithoutText`。整板审查按型号转到 [ESP32-S3](../review-esp32s3-layout/SKILL.md)、[AM64x/AM243x](../review-am64x-ddr-layout/SKILL.md) 或 [AVR](../review-avr-hardware/SKILL.md)。
