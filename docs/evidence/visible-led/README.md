# 在可见的专业版编辑器里补回 TinyFPGA-BX 的 LED 走线

2026-12-11，Codex 通过官方 stdio MCP 打开一个本地工程，宿主会话报告 `headless:false`，标题为 TinyFPGA-BX。这个窗口已加载用户安装的 ChatElectra **0.6.1**，`bridgeInfo` 返回 24 个接口。工程有 70 个网、45 个 PCB 器件、4 层铜。输入是从上游设计遮盖一段顶层 LED 铜后得到的真实配对工程。建副本、落铜、保存、比较及回读均在该可见会话内执行。

| 工程树 | PCB 文档 | PCB UUID | LED 飞线 | 全板 DRC | 铜段 |
|---|---|---|---:|---:|---:|
| TinyFPGA-BX_1 | TinyFPGA-BX | `c830bf2ecff6e341` | 1 | 21 | 802 |
| TinyFPGA-BX_2 | TinyFPGA-BX_1 | `79fcdcfd7cabd41a` | 0 | 19 | 803 |

插件从工程读取顶层标称规则和两端直线，在许可窗口内生成一条 109.2926 mil 长、3.9370 mil 宽的竖直候选。Codex 将同一批输入和预览基线交给带原理图的副本写入接口。新增线的 ID 为 `e43b524b38c5344c`。源板和副本各有独立的原理图和图页。关闭并重新打开已保存的副本 PCB 标签后，`compareReviewBoard` 返回新增 1、删除 0、修改 0、锁定记录变化 0。复查的两份完整 DRC 只差 `ie1063` 和 `ie1067` 两个断口端的连接提示。仍有 19 个 PCB 检查项。可运行 `python docs/evidence/visible-led/verify.py` 独立比较回执。[预览与写入回执](write.json) · [源板回读](source-readback.json) · [副本回读](copy-readback.json)

**在画布上找改动。** 工程树切到第二块 Board 的 PCB。新段在 USB 三条并行信号线的左侧，经过黄色 BX 丝印的 B 字，连接 LED 网原有的两个折点。通过 `external.chatElectra.captureBoard` 得到以下宿主 PNG。全板前后两图均为 737 × 632 像素，差异限于图像左上角起算的 x=364–366、y=218–258 区域。区域缩放返回成功时仍可能拿到整板画面；本轮局部图采用宿主定点缩放后读取当前画布获得。[全板补线前](LED-before.png) · [全板补线后](LED-after.png) · [补线后局部](LED-repaired-detail.png)

**重做一次。** 下载下方配对工程，解压到新目录，在专业版打开 `TinyFPGA-BX/TinyFPGA-BX.eprj3`。先确认插件版本，打开对应 PCB 并绑定实读 UUID，再预览 `LED`、层 1、窗口 `{left:5862,bottom:-4355,right:5963,top:-4144}`，选择 `board-with-schematic`。用本次返回的基线和新请求 ID 应用，再在活动副本查 LED、完整 DRC 及保护对象。下载 ZIP 的 SHA-256 为 `3db8d5672768ffd22acd56fcf374bce678eabc4ff92632d4d4ae87d1ce7b4fc1`。独立打开原生工程已读回 1 条 LED 飞线和原有 2 条 +3V3 飞线。[可直接打开的原生工程 ZIP](https://github.com/MRNOBODY-ZST/ChatElectra/releases/download/v0.7.0/TinyFPGA-BX-LED-demo.zip) · [同一断口的独立实验与工程生成方法](../../../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/paired-native/led-route/README.md)

硬件设计及衍生画面来自 TinyFPGA-BX，上游修订 `27c97a36958cb65ee7529a5410650d07b9a1a3d2`，沿用 CERN-OHL-1.2。本次修改为在已遮盖一段 LED 走线的 Board 派生副本中补回目标铜。[上游硬件](https://github.com/tinyfpga/TinyFPGA-BX/tree/27c97a36958cb65ee7529a5410650d07b9a1a3d2/board) · [许可证](../../../evaluation/rule-regression/tinyfpga-electrical/kicad10-rescue/LICENSE.upstream)
