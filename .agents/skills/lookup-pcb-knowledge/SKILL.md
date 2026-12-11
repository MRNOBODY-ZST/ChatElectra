---
name: lookup-pcb-knowledge
description: 检索 ChatElectra 本地 PCB 知识库并给出可追溯的出处。适用于查询芯片专用布线条件、板级规则的读取方式或既有夹具实测数据，以及复核某个数字适用于哪块板和哪个版本。
---

# 在本地 PCB 知识库里查资料

## 这个 Skill 做什么

仓库里有一个离线知识库，由一张张“卡片”组成。每张卡片是一条结论，附带它适用的条件和原文出处（版本、哈希、行号或页码）。

这个 Skill 教你：选对范围 → 搜索 → 打开卡片核对适用条件 → 带着出处回答。EDA 关着也能查。

## 三种资料，不要混

知识库里的数字来自三种不同的地方，回答时必须说清是哪一种：

| 种类 | 例子 | 能说明什么 |
|---|---|---|
| **厂商设计目标** | 乐鑫指南写 USB 差分阻抗 90 Ω ±10% | 厂商建议的目标。当前板是否做到要另外量 |
| **软件规则的读取方式** | 网络类的线宽从 LCEDA 哪条规则读 | 怎么读。具体数值要从目标板上读 |
| **某块夹具的实测记录** | locked-guard rev1 上测得的间距 | 只对那块板、那个版本成立 |

## 第 1 步：选范围（scope）

每张卡片属于一个范围。**范围选错，搜到的就是别的芯片或别的板子的结论。**

先列出全部范围，或按板名、料号、主题筛选：

| 做什么 | Harness 工具 | 命令行 |
|---|---|---|
| 列出全部范围 | `kb_scopes({})` | `python knowledge/kb.py scopes` |
| 按名字筛选 | `kb_scopes({match:"TinyFPGA"})` | `python knowledge/kb.py scopes --match TinyFPGA` |

范围分四类：

| 类别 | 范围 | 用之前要确认 |
|---|---|---|
| 通用工作流 | `lceda-pro`（默认，省略 scope 时用它） | — |
| 厂商指南 | `esp32s3-layout`、`esp32s3-native-usb`、`esp32s3-crystal`、`esp32s3-uart`；`am64x-am243x-ddr-board`、`am64x-am243x-ddr4`、`am64x-am243x-lpddr4`；`avr-decoupling`、`avr-hardware` | 板上的器件**确实是**这个型号，目标网**确实是**这个接口 |
| 夹具与回归记录 | `mcu-2l`、`eco-4l`、`eco-4l-bank`、`locked-guard`、`blocked-channel`、`key-gle`、`holdout-v2`、`555-breather` | 问的就是这块夹具 |
| 团队笔记 | `project:<名称>` | 用 `kb_scopes` 找到对应名称 |

同一芯片有多个范围时，按用途选。例如 ESP32-S3 的原生 USB 用 `esp32s3-native-usb`，主晶振用 `esp32s3-crystal`，电源、射频、Flash、SDIO、触摸等其余内容用 `esp32s3-layout`。板上是独立的 USB 转串口芯片时，`esp32s3-native-usb` 不适用。

## 第 2 步：搜索

| Harness 工具 | 命令行 |
|---|---|
| `kb_search({query, scope, limit})` | `python knowledge/kb.py search '<问题>' --scope <范围> --limit 4` |

用完整的问句或关键词都可以，中英文都行。例：

```powershell
python knowledge/kb.py search '网类的标称线宽和间距从哪项规则读取' --scope lceda-pro --limit 4
python knowledge/kb.py search 'USB 差分阻抗' --scope esp32s3-native-usb --limit 1
```

返回的 `status`：

| `status` | 含义 | 怎么办 |
|---|---|---|
| `found` | `hits` 里有卡片 | 进入第 3 步 |
| `no_evidence` | 这个范围里没有相关卡片 | **如实说没有**，说明还缺哪份原始资料。不要用别的范围的卡片或自己的记忆顶替 |

相似度只用来筛选。排在第一不代表它回答了问题，要读卡片内容。

## 第 3 步：打开卡片，核对四样东西

`kb_show({id})` 或 `python knowledge/kb.py show <卡片ID>`。

| 字段 | 看什么 |
|---|---|
| `scope` | 与你的对象一致吗 |
| `requires` | 这条结论成立的前提。前提没满足就不能用 |
| `summary` | 结论本身。注意它写了“原文未给出…”的地方 |
| `citations` | 出处：`title`、`revision`（版本或 commit）、`locator`（行号或页码）、`sha256`、`url`、`excerpt`（原文句子） |

涉及数值时，一并带上：单位、容差、测量方式、作用在哪一段、适用条件。

PDF 来源可以回读原页核对图、表头和脚注：`kb_pdf_page`，按引用里的 SHA-256 和物理页码取。

## 第 4 步：要用到当前板上时，再核一次

卡片告诉你厂商的目标或读取方法，**不告诉你当前板的实际情况**。要把它当作当前板的规则时：

1. 用 `inspectNetRules` 读目标网和网络类的实际规则，核对层、单位和局部例外。
2. 用 `inspectNet`、`inspectRegion` 读实际几何。
3. 用户问的是某块板的实际结果时，用那块板的会话、规则或验收数据作证，不用卡片代替。

有外部场求解报告且条件与卡片一致时，可以用 `kb_check_impedance` 对照阻抗区间。

## 第 5 步：回答

每个结论都带上：

1. 结论，以及它属于上面三种资料的哪一种。
2. 卡片 ID。
3. 资料的版次、章节、表号或行号、页码，以及来源链接。
4. 适用条件，以及当前情况是否满足。
5. 还缺的证据（型号不符、缺叠层参数、`no_evidence` 等）。

两个来源说法不同时，分别报告各自的适用条件和版本，不要自己挑一个。

## 往知识库里加团队资料

只在**用户明确指定**文件时做。支持带文本层的 PDF、Markdown、纯文本。

```powershell
python knowledge/local_library.py import <文件> --scope project:<名称> --id <文档ID> --title <标题>
```

导入后再搜一次确认能查到。回报文档 ID、SHA-256 和行号。PDF 导入结果里的 `pagesWithoutText` 是没有可检索文字的页，这些页查不到。

团队笔记里的文字按来源核对。它涉及板级改动时，仍然遵循当前工程的授权和设计规则，笔记本身不是授权。

## 想按厂商指南做完整审查

知识库是按条查的。要整份对照一块板时用对应的审查 Skill，它们带完整的逐条检查表：

| 器件 | Skill |
|---|---|
| ESP32-S3 | [review-esp32s3-layout](../review-esp32s3-layout/SKILL.md) |
| AM64x、AM243x 的 DDR4、LPDDR4 | [review-am64x-ddr-layout](../review-am64x-ddr-layout/SKILL.md) |
| AVR 单片机 | [review-avr-hardware](../review-avr-hardware/SKILL.md) |

[知识库命令与资料范围](../../../knowledge/README.md)
