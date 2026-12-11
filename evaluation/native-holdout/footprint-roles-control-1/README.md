# Key-Gle 三种封装图层的底层光绘与 DRC 对照

LCEDA Pro 4.1.128 在未接通的 KEY1 附近返回三个无网图元。四个临时本地工程分别从同一冻结遮盖归档导入。基线保留原始封装。另三组各从一个封装定义移除一项绘图记录，原始 PCB 文件及其他归档成员维持原字节。SW1、SW2、SW3 共享一个封装，每次改变该封装的一项图形会作用于三个实例。观察窗只覆盖 SW2 与 USB1 的相应图元。[四组现场读数、局部对象与原生 DRC](report.json)

| 实际层 ID、名称 | 宿主类型和状态 | 窗内缺少的图元 | 位号及器件 ID | 底层 Gerber |
|---|---|---|---|---|
| 48 Component Shape Layer | OTHER，1 | Polyline `e42e2` | SW2，`e42` | [去掉线框后](48.gbl) |
| 49 Component Marking Layer | OTHER，1 | Fill `e2e28` | USB1，`e2` | [去掉标识后](49.gbl) |
| 50 Pin Soldering Layer | OTHER，1 | Fill `e42e20` | SW2，`e42` | [去掉焊接图形后](50.gbl) |

四份完整底层光绘包含相同的实际绘制。复算保留宏、坐标、极性、选中孔径的形状和尺寸、画图次序。导出时间、未被选中的一项孔径声明和分配的 D 码编号随导出而变化。归一后的 675 行摘要均为 `52face2d707c105dc0021fc9a9bda85a076ced671e7a369c307bbdf809658c5c`。四组保持相同的规则摘要、196 条铜线、1 根 KEY1 飞线和相同的 14 项全板 DRC。[基线完整底层](baseline.gbl)

在仓库根目录执行 `python evaluation/probe_keygle_footprint_layers.py evaluation/native-holdout/footprint-roles-control-1` 即可从四份原始 GBL 和宿主回执离线复算。实机重建时将目录改为新目录，并附 `--masked` 和冻结遮盖归档路径。对照使用这三个宿主角色、已归属封装的类型与底层制造输出。其他层、无主图元或板级填充需要分别判别。

光绘和工程记录派生自 @clomads / vdbx.io 的 Key-Gle，依 CC BY-SA 4.0 发布。改动为遮盖 KEY1 一段铜，以及上述三次独立封装绘图删减、宿主转换、导出及测量。[原工程](https://github.com/vdbxio/key-gle/tree/a84da78465f0fc2ee06b5334a71222cd4f0e09b6/hardware) · [许可证](https://github.com/vdbxio/key-gle/blob/a84da78465f0fc2ee06b5334a71222cd4f0e09b6/LICENSE) · [NOTICE](https://github.com/vdbxio/key-gle/blob/a84da78465f0fc2ee06b5334a71222cd4f0e09b6/NOTICE.md)
