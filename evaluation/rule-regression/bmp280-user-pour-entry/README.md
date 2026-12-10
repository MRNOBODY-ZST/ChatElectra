# 铺铜间距 Skill 用户入口实测

在全新、独立的 BMP280 遮盖工程副本上补回真实 CS 断口、重建铺铜、保存，然后另开隐藏会话复核 11 项字段。保持该 PCB 活动，按 Skill 文档的普通命令运行 `capture_pour_clearance.py`，关闭会话后再运行 `review_pour_distance.py`。两次 CLI 都返回 0，测量报告逐字段一致。受测图元 `9b3bd63c119ee19b` 是底层 10 mil 的 CS 线，完整路径从 (900,225) 到 (900,465) mil。对应光绘实铜到 GND 铺铜的最小边距区间为 **8.099212598425197 至 8.1 mil**。这高于该工程中适用的 8 mil 标称间距，覆盖这段铜与所绑定 GND 铺铜的比较。[用户级运行回执](live-entry-1.json) · [原生捕获](capture/native.json) · [完整底层图](capture/bottom-full.gbl) · [仅铺铜图](capture/bottom-copperfilled.gbl)

同一程序结束时核对了独立源目录前后 SHA-256、捕获时与重开时的规范化设计签名，以及对应隐藏会话的关闭确认。实验使用 LCEDA Pro 4.1.128、ChatElectra 0.5.1。运行 `python evaluation/probe_user_pour_entry.py NEW_OUTPUT_DIRECTORY` 可从同一冻结源重新生成一份独立样本，新建铜线会有不同的图元 ID。

板形、路径和制造导出由 Adafruit 的 BMP280 PCB 派生，按 CC BY-SA 3.0 发布，改动及固定来源见[独立比较与许可](../bmp280-copper-capture/README.md)。
