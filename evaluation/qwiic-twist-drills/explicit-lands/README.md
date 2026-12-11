# Qwiic Twist 的八个自动焊盘外径修正试验

同一块 SparkFun Qwiic Twist 单板前后各导入两次。第一组使用冻结原版，第二组使用按协议遮盖 `ENCODER_A` 一段顶层线的版本。每组的第二次输入仅在 J7 的 1–6 脚和 SW1 的 M1、M2 两个安装脚上写明原 EAGLE 规则计算出的圆盘外径。两组都单独保存工程、关掉导入会话、冷开后重新导出制造文件。LCEDA Pro 4.1.128 的**两份铜图对照均从 94/110 提升至 110/110**。分母为 22 个封装镀孔和 33 个过孔在顶、底面的 110 个观测。独立对照取自 KiCad 10.0.8 的 X2 铜图和冻结 EAGLE 原规则。[规则与对照方法](../kicad-land-control.md) · [源板与原始导出](../README.md) · [本次两份宿主原生文档、SDK 回执与完整制造包](evidence.zip)

| 源脚位 | 数量 | 孔径 mm | 初始铜盘外径 mm | 显式处理后铜盘外径 mm | 处理后最窄径向铜环 mm |
| --- | ---: | ---: | ---: | ---: | ---: |
| J7.1–J7.6 | 6 | 0.508 | 1.016 | 0.8636 | 0.1778 |
| SW1.M1、M2 | 2 | 2.1 | 2.608 | 3.116 | 0.508 |

每个导出都按文件和绘制顺序比对原始、显式两种输入的 Gerber。原版顶铜 289 个图元，遮盖版顶铜 288 个，两份底铜均为 142 个。每层各有八个同孔心的深色圆闪仅改变外径。其他铜图元逐一核对了类型、坐标、极性、孔径形状及区域轮廓。对回读的主钻带，59/59 个孔与源板匹配，22 个封装脚按位号、脚号、网络对应 SDK。过孔专用带的 33 个孔与主带重复。处理前后三份钻带的刀号、刀径、坐标和执行顺序逐一相同。

**阻焊也随导入改变。** 顶、底阻焊图各有同八处圆闪同步改变外径。EAGLE 八个脚均设了 `stop="no"`，J7 封装含 6 个顶面自定义阻焊圆，SW1 封装的顶、底面各含 10 个阻焊多边形。要判断实际露铜和帐篷效果，还需对照自定义图形、叠加后的开窗和板厂工艺。顶底丝印、顶底钢网、板框及本包五个自定义层的已绘制图元在各组前后相同。本次验收止于导入态制造图和钻带，覆铜重铺、断网修复、DRC、阻焊源图等价及实物公差各需独立证据。

## 离线复算与宿主重采

后续用 SparkFun 原厂生产拼板和独立 KiCad 阻焊图核对了上面提到的开窗问题，包括六个 J7 底面多开、SW1 安装脚两面开窗不对称，以及四个支柱孔的局部缺窗。[阻焊逐孔测量及全板面积](../mask-review/README.md)

在仓库根目录、已安装 Gerbonara 1.5.0 的 Python 环境中执行。核验器绑定原始、KiCad 和处理后证据包的 SHA-256。加上 `--detail` 可逐个查看孔心、绘制序号、钻孔记录和来源外径。脚本碰到额外图元变化、未匹配的孔或源规则差异会退出失败。

```powershell
python evaluation/review_qwiic_explicit_lands.py --detail
python -m unittest discover -s evaluation -p test_qwiic_explicit_land_review.py -v
python -m unittest discover -s evaluation -p test_prepare_qwiic_explicit_lands.py -v
```

在能从命令行调用 `lceda-pro`、已构建本仓库扩展和工作台依赖的 Windows 上运行以下三条，可在独立无界面宿主中重做。两个子目录都应为新路径。生成器也支持 `--export qwiic-explicit.brd` 单独输出变更后的新文件。单元测试验证对两份输入撤回精确八处新增属性，都逐字节恢复各自原文。

```powershell
python evaluation/prepare_qwiic_explicit_lands.py --capture ./qwiic-recapture/original
python evaluation/prepare_qwiic_explicit_lands.py --masked --capture ./qwiic-recapture/masked
python evaluation/review_qwiic_explicit_lands.py --captures ./qwiic-recapture
```

| 冷开状态 | 新输入 SHA-256 | 桥接回读走线 | 封装/过孔 |
| --- | --- | ---: | --- |
| 原版处理后 | `84901d00ac43c2771566720da5c407829198762d3c6f0b5fc3f204c80c049c37` | 241 | 61/33 |
| 遮盖版处理后 | `ea14524f01d3883ab221c2c3319fad1630b54e212f3ee37a574d1105d8df57a2` | 240 | 61/33 |

两次回读的 PCB UUID 均为 `52caa9452ee66dee`，工程和冷开 session 各自独立，详见两份 `native.json`。导出时桥接版本为 0.6.1，包 SHA-256 为 `03b283261580ba985fddd604355127c5390776698b4cd6a039d7f4d1a0f08fce`。本包 SHA-256 为 `b26c5e46f65b22a985678a725d5a0fbfd46a0bf88f78edd54279d380a65f730f`。

硬件作者为 SparkFun Electronics，冻结修订为 `f9bbde3fad9b549a7cbdb31b192a003f8ffae182`。ChatElectra 在该修订原版和单段遮盖副本上显式写出八个圆盘外径并转为 LCEDA 原生文件及制造图。附包保留上游许可原文，衍生硬件文件按 CC BY-SA 4.0 分发。[上游许可](https://github.com/sparkfun/Qwiic_Twist/blob/f9bbde3fad9b549a7cbdb31b192a003f8ffae182/License.md) · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)
