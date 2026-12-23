# 混合信号板的接地与去耦 · 取证与出处

| 检查表章节 | 需要看什么 | 从哪里拿 |
|---|---|---|
| MT-031 §2、§4 地平面 | 有没有一整层专用于地；地层被走线和过孔挖掉多少；有没有孤立地岛、细颈 | `inspectBoard` 读铜层清单；`inspectRegion` 逐层取地铺铜和该层的非地图元；`capture_board_view` 目视地层 |
| MT-031 §3，MT-101 §1、§4 去耦摆放 | 每只 IC 每个电源引脚旁的电容位号、容值、所在层；电容地焊盘到地过孔的线段长度；IC 地引脚到地过孔的线段长度；大电解电容到芯片的距离 | 原理图 + BOM 取容值和类型；`inspectBoard` 取器件坐标与层；`inspectNet` 读电源网和地网在电容附近的线段、过孔，沿 `cursor` 取完 |
| MT-031 §6 分割地平面 | 模拟地、数字地铺铜各自的范围；不同层上的投影是否重叠；两者之间有几处连接、各在哪里；有没有肖特基或磁珠及预留位 | `inspectRegion` 逐层取两个地网的铺铜；`inspectNet` 读连接元件两端的网；原理图 |
| MT-031 §7、§11、§12 AGND/DGND | 转换器每个 AGND、DGND 引脚接在哪个地网、到地铜或过孔的线段长度；VD 去耦电容的位置和地端所在的地网；VD 上有没有磁珠 | 数据手册引脚表；`inspectNet`；`inspectBoard` |
| MT-031 §8 数字输出 | 转换器输出后面有没有缓冲寄存器、串联电阻及阻值；每个输出网上挂了几个负载；寄存器的地和去耦在哪个地网 | 原理图 + BOM；`inspectNet` 读输出网的焊盘 |
| MT-031 §9、§14 采样时钟 | 时钟源器件及其地、去耦所在的地网；时钟网的走线路径是否跨越两个地平面的缝；时钟周围有哪些网；是否差分传输 | 原理图；`inspectNet` 读时钟网线段；`inspectRegion` 取时钟走线周围的对象；`inspectNetRules` 读该网的线宽与间距规则 |
| MT-031 §5、§14 连接器 | 连接器地引脚占比；信号引脚之间有没有地引脚；每路电源用了几个引脚 | 原理图的连接器引脚表 |
| MT-031 §14 分区 | 模拟器件与数字器件的位置分布 | `inspectBoard` 的器件坐标；`capture_board_view` |
| MT-101 §3 电容类型 | 每只去耦电容的介质（X7R、Y5V、NP0 等）、电解电容的系列、钽电容的额定电压 | BOM |
| MT-101 §5 LC 谐振 | 每一处“串联电感或磁珠 + 对地电容”的 L、C 值；有没有阻尼电阻；串联元件是电感还是磁珠 | 原理图 + BOM；磁珠和电感的数据手册 |

## 估算时钟抖动对信噪比的上限

用户问“这个时钟够不够好”时，按 MT-031 的式 4 计算（检查表 G66）：

```text
SNR = 20 × log10( 1 / (2π × f × tj) )
```

- `f`：**模拟输入信号**的频率，不是采样率。
- `tj`：采样时钟的均方根抖动，是外部时钟抖动与 ADC 孔径抖动的方和根。
- 结果是只考虑抖动时的理想上限。原文算例：tj = 50 ps rms、f = 100 kHz 时 SNR = 90 dB。

回答时写明 tj 的来源（哪份数据手册、哪个积分带宽）。没有抖动数据时写“证据不足”。

## 出处

- Analog Devices MT-031，Rev.A，10/08，官方 PDF 的 SHA-256 为 `9dd21b95f00a6d3b31648774e0fef4f456644dcf4a5f4bceccf821d4730f4128`。[原文 PDF](https://www.analog.com/media/en/training-seminars/tutorials/MT-031.pdf)
- Analog Devices MT-101，Rev.0，03/09，官方 PDF 的 SHA-256 为 `d7d7ab776638cd79a2934521adc37df1a9229e2538ee45255df32635d6a9d507`。[原文 PDF](https://www.analog.com/media/en/training-seminars/tutorials/MT-101.pdf)

用 `mixed-signal-grounding` 限定 [知识库](../../../../knowledge/README.md) 的检索范围。用 `kb_search`、`kb_show` 核引文、页码和哈希。
