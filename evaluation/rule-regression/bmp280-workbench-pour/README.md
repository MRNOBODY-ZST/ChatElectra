# Workbench stdio MCP 的现场捕获和离线重放

在独立 BMP280 遮盖工程副本上修复并保存 CS，另起隐藏会话重读 11 项工程字段。第一个 Workbench 1.1.0 进程完成 MCP 初始化、工具发现并按 session 调用 `review_pour_clearance`。关闭 EDA 后，第二个全新的 stdio 进程用 captureId、相同 PCB、图元 ID 和网名调用同一工具，得到逐字段相同的回执。宿主 4.1.128、扩展 0.5.1、协议 2025-06-18。[现场及离线回执](live-entry-1.json)

底层 CS 图元 `4c8d768e28c46956` 为 10 mil 等宽直线，从 (900,225) 至 (900,465) mil。注册到完整底层光绘后，测得它与 GND 铺铜之间的制造图形边距为 **8.099212598425197 至 8.1 mil**。源目录前后 SHA-256 相同，现场捕获的设计签名与另起会话重读结果一致。[原生数据](captures/8b6fe90d06d34c2a9d56a61b33f34045/native.json) · [完整底层](captures/8b6fe90d06d34c2a9d56a61b33f34045/bottom-full.gbl) · [仅铺铜](captures/8b6fe90d06d34c2a9d56a61b33f34045/bottom-copperfilled.gbl)

在有相同冻结源和 LCEDA 环境的机器上，可用 `python evaluation/probe_user_pour_entry.py NEW_OUTPUT_DIRECTORY --workbench` 复验。图形派生自 Adafruit BMP280，按 CC BY-SA 3.0 发布。[冻结来源、改动及许可](../bmp280-copper-capture/README.md)
