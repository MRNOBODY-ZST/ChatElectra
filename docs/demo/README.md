# ChatElectra 中文工程演示

下载后可用系统播放器观看，时长 **4 分 42 秒**，含中文旁白、烧录字幕、14 个可跳转章节。视频用嘉立创专业版真实画布静帧和实机记录剪辑。03:02 起有一段按实际时间播放的 MCP 操作回放。[播放或下载 MP4](https://raw.githubusercontent.com/MRNOBODY-ZST/ChatElectra/main/docs/demo/ChatElectra-demo.mp4) · [仓库内视频文件](ChatElectra-demo.mp4) · [字幕 SRT](ChatElectra-demo.zh-CN.srt)

**发布简介**　ChatElectra 让工程师在 Codex 等外部助手里操作嘉立创 EDA。演示两层 MCU 板串阻选位与布线、四层接口支线改位，以及两层均被锁铜封堵时的诊断与恢复。每个画面附原始验收记录，便于用自制工程重跑。#嘉立创EDA AI生态热身赛

| 时间 | 内容 | 可复查的材料 |
|---|---|---|
| 00:00 | 工程怎么接入，写副本后怎样验收 | [插件与运行入口](../../README.md) |
| 00:36 | 锁线夹具的规则间距与实测铜边距 | [本地知识查询](../../knowledge/README.md) · [几何记录](../evidence/route-selected-nets.json) |
| 00:57 | A 的 25 器件、16 个目标网和允许移动的对象 | [源板输入](../../tests/cases/mcu-2l/board.json) |
| 01:17 | 一项间距冲突如何改变模型选择 | [模型决策与时长](../../tests/cases/mcu-2l/model-run.json) |
| 01:37 | 保存重开、逐网铜连通、原生对照和制造文件 | [确定性运行](../../tests/cases/mcu-2l/run.json) · [基线](../../tests/cases/mcu-2l/baselines.json) |
| 02:20 | B 在同一视窗显示源板、东北布局中间板与最终东南替代方案 | [实机截图和 PCB 身份](frames/capture.json) · [夹具重放方法](../../tests/cases/eco-4l/README.md) |
| 03:02 | B 的独立东北重布，按 1× 实测时间显示预览、写入、回读、DRC、请求重试 | [14 次调用与返回事件](eco-timing/events.json) |
| 03:42 | C 的双层锁铜封堵、独立证明与恢复检查 | [截图记录](frames/capture.json) · [证明、对象和恢复结果](../evidence/blocked-channel.json) |
| 04:22 | 案例复现入口与适用范围 | [A](../../tests/cases/mcu-2l/README.md) · [B](../../tests/cases/eco-4l/README.md) · [C](../../tests/cases/blocked-channel/README.md) |

A 的画布取自确定性验收，模型选位是同一冻结源板上的独立运行，分别保留了各自的副本 UUID。B 使用四器件、四层的局部工程，源板有 1 项网表提示。片中展示的独立东北调用从中间板保存重开至整套检查结束用时 17.925 秒，图像是操作前后的画布快照。另一次两种方向全程评测的 62.942 秒包括生成工程数据、两次改位及两次局部换线。C 的截图来自按同一规格重建的独立工程。板厂工艺、实物供电、接口时序和差分阻抗须分别验证。

## 重建视频

在仓库根目录运行以下命令。只渲染已归档画布时不需要 EDA 或模型。依赖 Python 3.11+、Pillow、可用的中文字体，以及 PATH 中启用了 libx264 和 AAC 的 FFmpeg。语音版使用 Windows Desktop SAPI 简体中文语音，例如 Microsoft Huihui。其他系统可选带字幕的静音版，用 `--font` 和 `--bold-font` 显式指定中文字体。

~~~powershell
python -m pip install pillow
python docs/demo/render.py --out ./demo-render
python docs/demo/render.py --out ./demo-silent --silent
ffprobe -v error -show_format -show_chapters ./demo-render/ChatElectra-demo.mp4
ffmpeg -v error -i ./demo-render/ChatElectra-demo.mp4 -f null -
~~~

可从头在本机安装的专业版生成 B、C 工程、捕获图像和换线调用记录。需要可查询的宿主元件库。以下命令使用单独的目录与隐藏会话。每次新建工程的 UUID、秒数和截图哈希会因环境变化。

~~~powershell
npm --prefix extension ci
npm --prefix extension run build
node extension/scripts/eco-4l.mjs --replace --export ./demo-eco-project
node extension/scripts/demo-capture.mjs --eco-project ./demo-eco-project --out ./demo-canvases
node extension/scripts/demo-eco-replay.mjs --eco-project ./demo-eco-project --out ./demo-timing
~~~

发布影片为 H.264 1280 × 720，24 fps，AAC 中文单声道音轨，6,399,733 字节。SHA-256 为 `6631189739e52726482ff9ac144df198a9c5a2ca7ed22b21b28826d6606e9430`。[镜头与中文解说稿](storyboard.json) · [渲染程序](render.py)
