# 四层接口改版样板

这个自制的 PCB 工程用于验证 ProjectPlan 案例 B 的接口改位、锁定保护与目标支线重布。基线放置两只 Samtec TSM-102-01-L-SV 两脚接口和两只 330 Ω 0603WAF3300T5E 串阻。生成器从嘉立创系统库按 MPN 和封装取件，按真实引脚号分配四个普通网，依照焊盘中心创建原有铜线。L2 有一块连接到两只 GND 测试端子的锁定实心铜；顶层两根已有铜登记为 ECO_REF 差分对并锁定。测试使用四个器件的 PCB 局部电路。计划中 40–80 器件的整板、完整原理图网表和量产层叠仍需另行验收。[冻结输入与可写对象](contract.json)

在已安装 LCEDA Pro 4.1.128、Node.js 22 或更高版本的机器上，从仓库根目录运行以下命令。系统器件库需可访问。

```powershell
npm --prefix extension ci
npm --prefix extension run build
node extension/scripts/eco-4l.mjs --report ./eco-placement.json
node extension/scripts/eco-4l.mjs --export ./eco-source
```

第一条评测使用隔离隐藏工程，在两个不同副本上分别将 J2、R1、R2 整组平移 (40,110) mil 和 (40,−110) mil。脚本核对源板摘要、实际器件位姿、焊盘网名和位置、固定 J1、原铜、保护对、L2 实心铜及层叠。相同请求重试沿用原副本。使用 `--export` 时指定新目录，打开输出的 `.eprj3` 即可查看原生源板。每次生成新 UUID。

基线保存重开后，宿主返回的铜层顺序为顶层、内层 1、内层 2、底层（ID 1、15、16、2），7 个网全部零飞线。完整 DRC 执行成功，剩 1 项原理图与 PCB 网表不符。SDK 的 `getStackup()` 在创建内层后须保存重开才反映四层。报告保留 SDK 返回的原始层叠信息，供检查介质和厚度；该样板不含阻抗仿真或板厂叠层承诺。

单独移动器件并保存重开后，每个变体的四个普通网合计产生 6 条飞线，保护对和地网仍为零飞线。北侧位置出现 13 项 DRC，南侧出现 12 项。两次都回读了完整违规明细，包括开路和间距冲突。这是局部改位的中间状态。[真实宿主的两次布局回读](placement-run.json)

可加 `--native` 对每次改位后的板分别试跑宿主原生布线，保留旧铜并限顶层。实测北侧作业进入 completed，保存重开后尚有 3 条目标飞线和 8 项 DRC，保护铜未变。南侧宿主未返回独立作业 ID，桥接返回 unknown 和已创建副本的 UUID。两个结果均未通过验收；反复提交相同任务前需先核对工程树和既有作业。[原生对照报告](native-run.json)

### 在已布板上替换目标支线

v0.4.0 的 `previewEcoRoute` 接收每个普通双端网的实际旧直线 ID、层、线宽和候选点。宿主核对两个焊盘、已指名的全部可写直线和源板记录，给出 previewId。以源板 UUID、previewId 和唯一 requestId 调用 `applyEcoRouteCopy` 后，插件在一个独立副本内删除已列明的旧铜并生成新铜，精确比较新线段与所有保护记录，确认后保存。位置、规则、原铜或工程发生变化会使预览失效。

这个案例以可移动组件的实测焊盘中心为输入，在固定连接器与串阻间设置两个平行 45° 折点。候选为此接口拓扑编写。两种变体各实际替换 4 条旧线、创建 8 段铜；重开后四个普通网均形成连接本网络两焊盘的单一连续链，7 网零飞线，完整宿主 DRC 通过、0 项违规。原板的 `Import Changes` 提示在复制的 PCB 上消失，项目里仍没有配套原理图，独立网表一致性待验。[两次换线与全板回验](eco-run.json)

```powershell
node extension/scripts/eco-4l.mjs --replace --report ./four-layer-result.json
node extension/scripts/eco-4l.mjs --replace --export ./four-layer-demo
```

第二条命令保留源板、两份布局中间板及各自的最终布线板。打开输出路径的 `.eprj3`，按 `finishedBoards` 中的 UUID 区分两个最终方案；同目录的 `eco-report.json` 记录坐标、替换线和检查结果。
## 完整接口板

44 器件、88 端点的正式 B 样板由真实配套原理图经官方“导入变更”形成 PCB。提供原理图和整板 DRC、两次已布板改位、保护对象比较、可重建工程及前后截图。[四层低速数字控制转接板](bank/README.md)
