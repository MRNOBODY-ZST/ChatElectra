# L8 · 绘图前可行性评审 A0

## 决定
每个产品独占 VR1902。按 [AMD RF 系列](https://www.amd.com/en/products/adaptive-socs-and-fpgas/versal/rf-series.html) 与 [选型表](https://docs.amd.com/api/khub/documents/LLwf~6xQPkRWqhxcjKlTIw/content) 的 VSVA2488 行，16 路 14 位 8 GSPS ADC、16 路 14 位 16 GSPS DAC 可列为目标。缺少经校验的 [封装球表](https://docs.amd.com/r/en-US/am013-versal-pkg-pinout/ASCII-Pinout-Files)、具体速度等级、存储器选型、五组 DDR 可同时引出的证明、时钟 Tile 分组和功耗估算。禁止绑定 BGA、DDR、Bank 电平或核心电源。先画有依据的外围和变频单元。每版六个原生子工程，不能作为生产图。

## 频率与通道
采用实 IF，低侧注入，GHz 为单位。8 GSPS 第一奈奎斯特区 0–4，16 GSPS 为 0–8。以中心 2、通带 1–3 留出过渡带。Ku RX 两窗 10.70–12.70、10.75–12.75，LO 9.70、9.75。Ku TX 13.75–14.50，LO 12.125，IF 1.625–2.375。Ka RX 两窗 17.7–19.7、19.2–21.2，LO 16.7、18.2。Ka TX 两窗 27.5–29.5、29–31，LO 26.5、28。切窗不等于同时覆盖全频段。2 GHz 瞬时只是评估，Ku TX 频段本身只有 750 MHz。每路先评 DDC ×1/3、DUC ×6 至 2.667 Gcomplex/s，具体抽插因子、NCO 和 PL 资源待确认。原始数据率 RX 1.792 Tb/s、TX 3.584 Tb/s，10GbE 只做管理。全速不成立时先 4 路验证，逐步扩到 8、16 路。
- 8 个子阵各用模拟 I/Q 一对，只能保留一条合成极化。16 个单极化独立子阵不能同时保留正交极化。选 8 个空间子阵 × 每阵两个实 IF 极化通道。每方向第 2g、2g+1 对应第 g 子阵 P/Q，g 为 0–7。P/Q 表示正交馈电基，不是 I/Q。模拟域做阵元加权，数字域校准两基增益和相位、合成圆极化并作跨阵波束形成。
- 每组 64 单元，每方向 16 颗四单元芯片，再分 2 个八片控制区。每方向共 128 颗。须确认 Qorvo 双独立公共端口及其可编程关系；若实际只有单一合成口，必须调整分组或重新选型。禁止把两条合成路径当作已证实。参见 [Ku RX](https://www.qorvo.com/products/p/AWMF-0240)、[Ku TX](https://www.qorvo.com/products/p/AWMF-0241)、[Ka RX](https://www.qorvo.com/products/p/AWMF-0238)、[Ka TX](https://www.qorvo.com/products/p/AWMF-0239)。
- Ku 双向和 Ka RX 评估 [HMC773ALC3B](https://www.analog.com/media/en/technical-documentation/data-sheets/HMC773ALC3B.pdf)，Ka TX 用 [HMC329ALC3B](https://www.analog.com/media/en/technical-documentation/data-sheets/HMC329ALC3B.pdf) 并复核上变频实测。低侧 LO 均落在相应范围。RX 镜像及 TX 不要边带在 LO−IF，LO 泄漏在 LO。混频损耗、滤波、驱动电平和转换方向须按频点测量。[ADF4371](https://www.analog.com/media/en/technical-documentation/data-sheets/ADF4371.pdf) 每方向独立，同参考不能保证跨 PLL 相位可重复。接收 [QPA2626](https://store.qorvo.com/products/detail/qpa2626-qorvo/595814/) 仅列候选，待获取 BF 噪声级联和压缩点后决定是否增设。
