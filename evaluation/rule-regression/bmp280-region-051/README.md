# 0.5.1 正式插件的 BMP280 只读预览

在固定提交 `aebe62d663a7c88ba9c1a9b49ff9817110a9e761` 的独立检出中，使用 SHA-256 为 `b8ec0caf506ce5d4703fb2d6d59edb3d40d636d8d8486ea45cd0877bec90ea43` 的 0.5.1 扩展包。按上一组的同一命令，重新导入相同遮盖输入到全新的隐藏工程。官方 MCP 实际查询到 `ChatElectra 0.5.1`、`regionPourState=true` 与 `LCEDA Pro 4.1.128`，24.440 秒完成预览。[原始调用与原生记录](bmp280-R1-deterministic-1.json) · [回执摘要与字节哈希](diagnostics.json)

本次产品 `planSelectedNet` 自身返回 1 个拦截对象 `ie1`、类型 `Pour`、层 2、网络 GND、`cause=no-linked-region`。它同时定位了实际窗口 [887,212] 至 [913,478] mil、`contains-query-bbox` 和 CS 两个 10 mil 锚线端点；关联所需证据为当前有效填充轮廓和可适用的走线到铺铜间距。检查时 CS 有 1 根飞线、全板 20 项 DRC。预览状态仍为 `unsupported / unmodeled-region-geometry`，创建副本数为零。此试次独立于六板评分。[同版规划实现](../../../extension/scripts/plan-selected-net.mjs) · [0.5.0 控制观测、复现命令和上游设计许可](../bmp280-region/README.md)
