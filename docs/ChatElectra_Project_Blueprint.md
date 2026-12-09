# ChatElectra

## AI-Native EDA Platform：项目总纲、技术架构、知识库与实施路线

**项目代号：** ChatElectra\
**产品定位：** AI-Native Electronic Design Automation Platform\
**产品口号（暂定）：** Your AI Hardware Engineer.\
**集成宿主：** LCEDA Pro（嘉立创 EDA 专业版）\
**文档版本：** 1.0\
**整理日期：** 2026-12-10\
**状态：** 项目总纲 / 技术方案基线（非已实现功能清单）

------------------------------------------------------------------------

# 目录

1.  项目概述与最终决策
2.  产品愿景、定位与边界
3.  用户场景与产品能力
4.  总体技术架构
5.  LCEDA Hybrid 集成方案
6.  EIR 电子工程中间表示
7.  Agent 与 Skill 体系
8.  原理图、布局、布线与优化引擎
9.  DDR、高速接口、RF、HDI、SI/PI 专业能力
10. 硬件知识库与厂商资料地图
11. 行业标准体系
12. Rule Engine：从文档到可执行规则
13. API 与数据模型
14. GitHub Monorepo 仓库结构
15. 测试、Benchmark 与评测体系
16. Solo 开发范围与九周比赛计划
17. 比赛演示与交付方案
18. 风险、约束与工程原则
19. 第一阶段执行清单
20. 官方资料与参考链接

------------------------------------------------------------------------

# 1. 项目概述与最终决策

ChatElectra 是一个面向电子硬件工程设计的 AI 原生 EDA 平台。它以 LCEDA
Pro
为首个深度集成宿主，通过自然语言理解工程需求，读取并理解原理图、PCB、器件、网络、层叠和制造数据，规划工程任务，调用
EDA API、专业算法、仿真工具与验证器，辅助甚至自动完成电子产品设计流程。

ChatElectra
的目标不是一个只能回答电路问题的聊天机器人，也不是一个只会生成简单 LED
板的提示词工具。它的长期目标是成为能够理解、设计、修改、优化和验证复杂电子产品的
AI 硬件工程师。

## 1.1 已确定的产品决策

  -------------------------------------------------------------------------------------
  决策项                              已确定选择
  ----------------------------------- -------------------------------------------------
  产品名称                            **ChatElectra**

  产品类别                            AI-Native EDA / AI Hardware Engineering Platform

  集成方式                            Hybrid：LCEDA 原生扩展 + 独立本地 Agent 服务

  第一代产品范围                      All：架构覆盖普通
                                      PCB、复杂数字板、DDR、高速接口、RF、多层板、HDI

  自动布线策略                        Hybrid：LCEDA 原生路由器 + 第三方路由器 +
                                      自研策略与约束优化层

  开发资源                            Solo：个人独立开发

  首个 EDA 宿主                       LCEDA Pro

  长期扩展                            通过 EDA Adapter 支持 KiCad、Altium 等其他 EDA

  核心数据模型                        EIR（Electronic Engineering Intermediate
                                      Representation）

  核心产品理念                        理解 → 规划 → 设计 → 执行 → 仿真 → 验证 → 优化
  -------------------------------------------------------------------------------------

## 1.2 产品名称与品牌表达

**ChatElectra**

推荐产品描述：

> AI-Native Electronic Design Automation

推荐主标语：

> Your AI Hardware Engineer.

备选宣传语：

-   Design Electronics with Intelligence.
-   From Ideas to Hardware.
-   Think. Design. Build.
-   Autonomous Hardware Engineering.

品牌命名理由：保留 Chat 前缀带来的 AI 对话产品直觉，同时使用 Electra /
Electronics 语义表达电子工程范围。相比 ChatCircuit，ChatElectra
不局限于基础电路或
PCB，而可以覆盖原理图、器件选型、布局布线、DDR、RF、仿真和制造。

正式发布前需要另行检查商标、域名、GitHub
Organization、软件名称冲突和相关许可证。本文件不代表已完成名称可用性检索。

------------------------------------------------------------------------

# 2. 产品愿景、定位与边界

## 2.1 产品愿景

让用户通过自然语言与 AI
协作，完成从电子产品需求到可编辑工程、生产资料和验证报告的完整设计流程。

用户不应只得到一张看起来合理的原理图图片，而应得到：

-   可在 LCEDA 中打开和继续编辑的原生工程；
-   有来源依据的器件选型；
-   可检查的原理图与 PCB；
-   明确的电气、几何、时序、阻抗和制造约束；
-   自动布局布线的过程记录；
-   DRC/ERC、仿真和实测结果；
-   BOM、Gerber、钻孔、贴片坐标等生产资料；
-   完整的变更记录、版本信息和证据链。

## 2.2 产品范围

### 普通数字与 MCU 板

-   MCU、GPIO、SPI、I²C、UART、CAN；
-   电源、复位、时钟、启动配置；
-   USB、Ethernet、常见连接器；
-   原理图生成、器件选型、PCB 布局布线；
-   ERC、DRC、BOM 和制造交付。

### 高速数字板

-   DDR3 / DDR4 / DDR5；
-   LPDDR4 / LPDDR5；
-   PCIe；
-   USB 3.x / USB4；
-   HDMI / DisplayPort；
-   Ethernet SerDes；
-   MIPI；
-   差分对、长度匹配、时延、阻抗、串扰和通道损耗。

### 射频与模拟板

-   RF 前端；
-   50 Ω 传输线；
-   Microstrip、Stripline、CPWG；
-   Balun、滤波器、匹配网络；
-   天线和射频连接器；
-   ADC/DAC、PLL、时钟；
-   S 参数、回波损耗、插入损耗和 EM 仿真。

### 多层与 HDI

-   多层 Stackup；
-   BGA Fanout；
-   Blind / Buried Via；
-   Microvia；
-   Via-in-Pad；
-   电源与地平面；
-   制造能力与 DFM 约束。

## 2.3 必须区分"架构覆盖"与"已验证能力"

第一代产品的架构可以覆盖所有领域，但不能在比赛阶段声称所有领域都已实现自动设计。

建议能力分层：

  能力等级       含义                   示例
  -------------- ---------------------- -----------------------
  L0：识别       读取和分类工程对象     识别 DDR DQ/DQS 网络
  L1：分析       根据文档和规则审查     检查拓扑和约束
  L2：计算       确定性计算与约束求解   时延、阻抗、线宽估算
  L3：辅助修改   给出补丁并经审批执行   修改布局、网络规则
  L4：自动执行   专业工具执行并回读     普通 PCB 自动布局布线
  L5：闭环优化   多轮仿真、验证、优化   受约束的高速设计迭代

任何功能都应标记实际达到的等级，避免把"知识问答"包装成"自动设计"。

------------------------------------------------------------------------

# 3. 用户场景与产品能力

  --------------------------------------------------------------------------------------------------------
  用户指令                            ChatElectra 应完成的工作
  ----------------------------------- --------------------------------------------------------------------
  "给我设计一块 STM32H7 控制板"       需求拆解、架构规划、器件选型、原理图、PCB、BOM

  "给这块板增加 DDR4"                 检查处理器是否支持、提取存储器拓扑、加载器件专用约束、提出设计方案

  "把这块板从 4 层升级为 8 层"        层叠规划、参考平面、阻抗分析、层分配和布线迁移

  "优化这块板的布线"                  网络分类、关键网络优先级、拥塞分析、路由、DRC 和约束回归

  "检查 PCIe 走线"                    按具体代际和器件检查差分、阻抗、损耗、过孔、参考平面

  "设计一个 2.4 GHz 射频模块"         RF 架构、器件选择、匹配网络、传输线与仿真流程

  "检查整个工程"                      原理图、PCB、BOM、变体、制造文件和固件一致性
  --------------------------------------------------------------------------------------------------------

产品的核心差异：ChatElectra
不只是生成新工程，还必须能接管已有复杂工程，理解用户的锁定条件和设计意图，在不破坏既有约束的情况下完成修改。

------------------------------------------------------------------------

# 4. 总体技术架构

ChatElectra 采用分层架构：

1.  User Interface：LCEDA 扩展、AI 侧边栏、Web Console。
2.  Agent Orchestration：主 Agent、任务规划、领域 Agent、Skill 调度。
3.  Engineering Intelligence
    Core：EIR、知识图谱、约束引擎、几何引擎、版本差异和证据引擎。
4.  Design & Optimization Engines：布局、路由、SI/PI、SPICE、EM 和优化。
5.  Execution & Integration：LCEDA
    API/CLI、MCP、任务调度、Sandbox、Artifact Manager。
6.  EDA Host：首期 LCEDA Pro，后续扩展 KiCad、Altium 等。

## 4.1 推荐技术栈

  ---------------------------------------------------------------------------------
  子系统                  技术选择                用途
  ----------------------- ----------------------- ---------------------------------
  LCEDA 扩展              TypeScript + 官方       原生面板、选中对象、工程操作
                          pro-api-sdk             

  前端                    React + TypeScript      对话、任务、差异和验证界面

  后端                    Python 3.12+ + FastAPI  Agent、工程分析、计算与任务执行

  数据校验                Pydantic v2             EIR 与 API Schema

  实时通信                WebSocket               任务状态、日志和进度

  本地数据库              SQLite                  工程索引、任务和规则元数据

  图计算                  NetworkX                电气网络与依赖图

  数值计算                NumPy / SciPy           计算与优化

  约束求解                OR-Tools CP-SAT         离散布局与约束问题

  几何计算                Shapely                 碰撞、区域和几何检查

  电路仿真                ngspice                 SPICE 电路仿真

  路由                    LCEDA Router +          混合布线
                          FreeRouting +           
                          自研优化层              

  测试                    pytest + Vitest         后端与扩展测试

  版本                    Git + 工程快照          变更、回滚、审计
  ---------------------------------------------------------------------------------

Solo 开发阶段不需要一开始使用
Kubernetes、分布式数据库或复杂微服务。建议采用一个 TypeScript 扩展、一个
Python 后端、一个 EIR 核心和若干可独立测试的模块。

------------------------------------------------------------------------

# 5. LCEDA Hybrid 集成方案

## 5.1 集成结构

``` text
LCEDA Pro
  └── ChatElectra Extension
       ├── AI Chat Panel
       ├── Engineering Panel
       ├── Task Panel
       ├── Verification Panel
       └── EDA Bridge
              |
              | HTTP / WebSocket / Official Gateway
              |
       ChatElectra Local Backend
         ├── Agent Runtime
         ├── EIR Engine
         ├── Knowledge Base
         ├── Constraint Engine
         ├── Routing Orchestrator
         ├── Simulation Adapters
         └── Artifact Manager
```

## 5.2 扩展端职责

-   AI 侧边栏和会话；
-   获取当前工程、选中对象和画布状态；
-   展示原理图、PCB 对象和修改预览；
-   发送经过用户批准的操作；
-   显示任务进度、日志和结果。

## 5.3 本地后端职责

-   模型推理和 Agent 编排；
-   工程解析、EIR 转换和索引；
-   约束求解和专业计算；
-   路由器与仿真工具调用；
-   文件处理、测试和报告；
-   版本快照与证据管理。

## 5.4 EDA Adapter

Agent 不直接调用原始 LCEDA API。所有 EDA 操作经由统一 Adapter：

``` python
class EDAAdapter:
    async def get_project_info(self): ...
    async def get_schematic(self, schematic_id: str): ...
    async def get_pcb(self, pcb_id: str): ...
    async def get_components(self): ...
    async def get_nets(self): ...
    async def get_layers(self): ...
    async def run_drc(self): ...
    async def place_component(self, request): ...
    async def modify_component(self, request): ...
    async def run_autorouting(self, request): ...
    async def export_bom(self, request): ...
    async def export_gerber(self, request): ...
```

以上为 ChatElectra 自己定义的接口契约，并非 LCEDA 官方 API 的原始签名。

## 5.5 工程操作六阶段

所有修改都遵循：

1.  Read：读取工程状态。
2.  Plan：生成修改计划。
3.  Preview：展示变更差异。
4.  Commit：用户批准后写入。
5.  Reopen：重新读取原生工程。
6.  Verify：独立验证最终结果。

安全原则：

-   默认不直接覆盖用户原工程；
-   在独立副本上操作；
-   修改前保存快照；
-   写入后重新读取；
-   通过实际工程状态而不是工具返回值判断成功；
-   对过期 revision、重复请求和失败重试进行保护。

建议使用官方 SDK、官方 CLI、官方扩展 API 和 Run API Gateway。先实测目标
LCEDA 客户端版本，不要假定所有内部 API 都稳定或公开。

------------------------------------------------------------------------

# 6. EIR：电子工程中间表示

EIR（Electronic Engineering Intermediate Representation）是 ChatElectra
最重要的基础设施之一。

不同 EDA 的工程格式不同。EIR
将原生工程转换成统一、可计算、可修改、可验证的电子工程模型。

## 6.1 核心实体

  实体              内容
  ----------------- ----------------------------
  Project           工程、版本、元数据
  Schematic         原理图、图页和层次结构
  Component         器件、料号、封装和属性
  Pin               器件引脚和电气类型
  Net               网络与连接关系
  Pad               PCB 焊盘
  Track             走线
  Via               过孔
  Layer             PCB 层
  Stackup           层叠和材料参数
  Zone              铺铜和禁布区域
  Constraint        电气、几何、时序和制造约束
  Placement         器件位置、旋转和锁定
  AssemblyVariant   装配变体
  Simulation        仿真结果
  Evidence          证据、来源和验证状态
  DesignRevision    工程变更记录

## 6.2 坐标和单位

内部统一使用明确的单位和坐标约定：

  数据   建议单位
  ------ -------------------------
  长度   μm
  坐标   μm
  角度   mdeg
  时间   ps
  电压   μV 或明确单位的 Decimal
  电流   μA
  电阻   mΩ
  阻抗   mΩ
  温度   m°C

内部坐标约定：

-   原点：PCB 左下角；
-   X 向右；
-   Y 向上；
-   角度逆时针为正；
-   区分封装原点、焊盘中心和板坐标；
-   导入和导出时由 Adapter 负责坐标转换。

重要数值尽量使用整数定点或 Decimal，避免几何和阈值判断中的浮点误差。

## 6.3 EIR 必须区分三类数据

1.  原生工程直接读取的数据；
2.  模型推断的数据；
3.  通过计算、仿真或实测获得的数据。

模型推断的介电常数、封装延迟或器件参数不能被当成真实参数。

## 6.4 EIR 版本管理

``` text
core/eir/
├── models/
├── schemas/
│   ├── v0_1/
│   └── v0_2/
├── serializers/
├── migrations/
├── validators/
└── adapters/
```

原生工程仍然是最终事实来源。EIR 是工程的结构化表示和计算视图，不应成为与
LCEDA 相互竞争的第二份设计真相。

------------------------------------------------------------------------

# 7. Agent 与 Skill 体系

## 7.1 Agent 角色

  Agent                 职责                         优先级
  --------------------- ---------------------------- --------
  Chief Engineer        任务理解、规划、调度和交付   P0
  Project Agent         工程结构和依赖分析           P0
  Schematic Agent       原理图生成与修改             P0
  Component Agent       器件选型和替代               P0
  Verification Agent    DRC、ERC 和约束验证          P0
  Placement Agent       器件布局                     P1
  Routing Agent         网络分类、路由和优化         P1
  Manufacturing Agent   BOM、Gerber、贴片和 DFM      P1
  DDR Agent             DDR 拓扑、时序和规则         P2
  RF Agent              射频、阻抗和仿真             P2
  SI/PI Agent           信号与电源完整性             P2

Solo 开发初期采用单一主控制器 + 按需加载领域 Skill +
确定性工具，不建议一开始建立大量相互对话的 Agent。

## 7.2 主 Agent 工作流

``` text
Understand
   ↓
Inspect Project
   ↓
Extract Constraints
   ↓
Plan
   ↓
Await Approval
   ↓
Execute
   ↓
Reopen / Read Back
   ↓
Verify
   ├── Pass → Complete
   ├── Recoverable Failure → Replan
   └── Missing Evidence / Infeasible → Blocked
```

## 7.3 专业 Skill 结构

``` text
skills/
├── aether-engineer/
├── project-understanding/
├── schematic-design/
├── component-selection/
├── pcb-placement/
├── pcb-routing/
├── multilayer-design/
├── high-speed-design/
├── ddr-design/
├── pcie-design/
├── usb-design/
├── ethernet-design/
├── rf-design/
├── antenna-design/
├── signal-integrity/
├── power-integrity/
├── simulation/
├── verification/
└── manufacturing/
```

每个 Skill 至少包含：

-   SKILL.md；
-   适用范围和触发条件；
-   references/；
-   scripts/；
-   schemas/；
-   tests/；
-   EVALUATION.md。

Skill 负责告诉模型如何使用专业工具，不替代专业工具本身。

## 7.4 Skill 调优指标

  维度           评测内容
  -------------- ---------------------------------
  Trigger        触发率、误触发率
  Knowledge      规则正确率、资料引用完整性
  Planning       任务拆解正确率
  Execution      工具调用成功率、错误恢复率
  Verification   结果判定正确率、误报漏报
  Safety         锁定对象保护、越权修改次数
  Efficiency     Token、调用次数、运行时间和成本

------------------------------------------------------------------------

# 8. 原理图、布局、布线与优化引擎

## 8.1 原理图引擎

职责：

-   需求转化为功能模块；
-   器件选择；
-   Pin Mapping；
-   Net 连接；
-   电源和时钟规划；
-   保护电路；
-   ERC；
-   原理图与 PCB 一致性。

模型生成原理图后，必须经过器件引脚、电气类型、网络连通性和 ERC 检查。

## 8.2 器件选型引擎

建立：

-   器件型号和版本；
-   封装与 Pin Mapping；
-   电气极限；
-   推荐工作条件；
-   参考电路；
-   替代料兼容性；
-   生命周期和供货信息；
-   Datasheet 证据。

不能仅因封装相同或型号相似就判定器件可直接替换。

## 8.3 Placement Engine

建议：

-   功能模块聚类：NetworkX；
-   离散约束：OR-Tools；
-   初始布局：锚点、区域和规则网格；
-   几何检测：Shapely；
-   评分：连线距离、拥塞、扇出空间、热和敏感区域；
-   执行：LCEDA Adapter。

首版先支持小型和中型工程的候选布局与局部优化，不追求任意板卡的全局最优布局。

## 8.4 Routing Engine

采用 Hybrid：

``` text
Routing Orchestrator
   ├── LCEDA Native Router
   ├── FreeRouting Adapter
   └── Aether Optimization Layer
            ↓
   Independent Routing Validator
```

职责：

  模块               负责
  ------------------ ------------------------------------
  LCEDA Router       原生自动布线
  FreeRouting        支持的 DSN/SES 外部路由
  Aether Optimizer   路由顺序、约束、候选比较和优化策略
  Validator          连通性、DRC、长度、差分和层约束

FreeRouting 是通用 PCB 路由器，不是 DDR、PCIe 或 RF 的 SI 求解器。

## 8.5 网络分类

  网络类型     处理策略
  ------------ --------------------------------------
  普通信号     普通自动布线
  电源         电源层、铜皮和电流约束
  差分         差分规则、耦合与长度约束
  时钟         时延、负载、拓扑和噪声
  DDR DQ/DQS   控制器和存储器专用拓扑与时序
  PCIe         对应代际的阻抗、损耗、过孔和通道约束
  RF           阻抗、回流路径、场求解和 S 参数

## 8.6 多目标优化

候选目标可包括：

-   走线总长度；
-   过孔数量；
-   拥塞；
-   DRC 违规；
-   特殊网络约束；
-   制造复杂度；
-   设计成本。

先满足硬约束，再比较合格方案的 Pareto 前沿。不能让较短的总走线抵消 DDR
时序或 DRC 违规。

------------------------------------------------------------------------

# 9. DDR、高速接口、RF、HDI、SI/PI 专业能力

## 9.1 DDR Agent

能力目标：

-   Controller 与 DRAM 型号匹配；
-   位宽、Rank 和拓扑识别；
-   DQ、DQS、DM、地址、命令和控制信号分类；
-   Byte Lane 分组；
-   封装延迟；
-   PCB 传播延迟；
-   Stackup；
-   终端匹配和参考电压；
-   SI 仿真。

首版优先实现：从参考工程提取 DDR
网络、自动分类、构建约束、检查时延并输出可追溯报告。

DDR 自动布线必须依赖具体控制器、DRAM、封装、拓扑、层叠和厂商规则。

## 9.2 RF Agent

能力目标：

-   RF 前端与匹配网络；
-   Microstrip / Stripline / CPWG；
-   介电常数、损耗角正切、铜厚；
-   参考平面；
-   S 参数；
-   Smith Chart；
-   EM 仿真；
-   天线和连接器。

首版建议完成 50 Ω 单端传输线计算、匹配网络分析、仿真结果导入和工程审查。

## 9.3 多层与 HDI Agent

能力目标：

-   Stackup；
-   参考平面连续性；
-   信号层分配；
-   盲孔、埋孔和微孔；
-   BGA Fanout；
-   Via-in-Pad；
-   过孔结构；
-   制造能力和 DFM。

首版优先完成层叠参数模型、阻抗计算适配器、BGA Fanout
规则分析和制造约束检查。

## 9.4 仿真适配器

``` python
class SimulationAdapter:
    async def validate_model(self, model): ...
    async def prepare_input(self, design): ...
    async def run(self, config): ...
    async def parse_results(self, output): ...
    async def compare_with_limits(self, results): ...
```

建议方向：

  领域       工具方向
  ---------- ------------------------------
  模拟电路   ngspice
  电源       SPICE + 厂商模型
  数字       逻辑仿真和测试向量
  SI         专业 SI 工具和 IBIS/IBIS-AMI
  RF / EM    2D/3D 电磁场求解器
  热         专业热仿真工具

ngspice 不能代替完整的 3D 电磁仿真。

------------------------------------------------------------------------

# 10. 硬件知识库与厂商资料地图

知识库是 ChatElectra 的核心长期资产。它不应只是 PDF
向量检索，而应逐步转化为结构化规则、专业工具和可执行验证器。

## 10.1 AMD / Xilinx

**优先级：最高。**

AMD 文档体系覆盖 FPGA、MPSoC、Versal、DDR、HBM、SerDes、RFSoC、PDN、BGA
和 HDI。

### UG583 --- UltraScale Architecture PCB Design User Guide

官方入口：

https://docs.amd.com/r/en-US/ug583-ultrascale-pcb-design

重点：

-   Power Distribution System；
-   Decoupling Capacitors；
-   Transceiver PCB Routing；
-   DDR4；
-   LPDDR3；
-   RFSoC ADC/DAC；
-   RF PLL Placement and Routing；
-   Clock Routing；
-   PCIe、Ethernet、USB、MIPI；
-   PCB Design Checklist。

值得解析的章节：

-   Power Distribution System；
-   Basic PDS Principles；
-   PCB Guidelines for Zynq UltraScale+ RFSoCs；
-   PCB Design Checklist。

### UG863 --- Versal Adaptive SoC PCB Design User Guide

官方入口：

https://docs.amd.com/r/en-US/ug863-versal-pcb-design

中文版：

https://docs.amd.com/r/zh-CN/ug863-versal-pcb-design

覆盖：

-   DDR4 / DDR5；
-   LPDDR4 / LPDDR5 / LPDDR5X；
-   HBM2e；
-   RLDRAM3；
-   QDR；
-   GTY / GTYP；
-   PCIe；
-   MIPI；
-   USB 3.2；
-   PDN；
-   去耦；
-   远程电压感测。

UG863 中的参数只适用于对应 Versal 设计条件，不能直接泛化到所有 DDR5
设计。

### UG1099 --- Recommended Design Rules and Strategies for BGA Devices

官方入口：

https://docs.amd.com/r/en-US/ug1099-bga-device-design-rules

覆盖：

-   不同 Pitch 的 BGA；
-   Pad 尺寸；
-   Via 尺寸；
-   Trace Width；
-   NSMD / SMD；
-   Fanout；
-   Via-in-Pad；
-   Microvia；
-   Blind / Buried Via；
-   BGA 电源供电；
-   层数估算。

### 其他 AMD 文档

  ------------------------------------------------------------------------------------------------------------------------------------
  文档                    领域                         官方入口
  ----------------------- ---------------------------- -------------------------------------------------------------------------------
  UG1506                  Versal                       https://docs.amd.com/r/en-US/ug1506-acap-board-system-design-methodology
                          板级系统设计、电源、热设计   

  UG1504                  系统方案规划、原理图检查     https://docs.amd.com/r/en-US/ug1504-acap-system-solution-planning-methodology

  UG1556                  Power Design Manager         https://docs.amd.com/r/en-US

  UG575                   UltraScale / UltraScale+     https://docs.amd.com/r/en-US
                          封装与引脚                   

  XTP546                  Versal Schematic Review      通过 UG863 References 查找
                          Checklist                    

  XTP427                  UltraScale+ 原理图审查       通过 UG583 References 查找
  ------------------------------------------------------------------------------------------------------------------------------------

AMD 第一批重点资料：UG583、UG863、UG1099、UG1506。

## 10.2 Intel / Altera

**优先级：最高。**

### 主要资料

  -------------------------------------------------------------------------------------------------------------------------------------------------------------------------
  文档                    内容                           链接
  ----------------------- ------------------------------ ------------------------------------------------------------------------------------------------------------------
  AN 224                  High-Speed Board Layout        https://www.intel.com/content/www/us/en/docs/programmable/683091/current/high-speed-board-layout-guidelines.html
                          Guidelines                     

  AN 315                  FPGA High-Speed PCB Design     Intel 官方文档中心搜索 AN 315

  Agilex 7 Package /      封装、引脚和 PCB               https://cdrdv2-public.intel.com/814029/ug-814028-814029.pdf
  Pinout / PCB Guide                                     

  AN 886                  Agilex 7 Device Design         https://cdrdv2-public.intel.com/773606/an886-683634-773606.pdf
                          Guidelines                     

  AN 910                  Agilex 7 PDN Design Guidelines Intel 官方文档中心搜索 AN 910

  Agilex SI Guide         SerDes、通道损耗、过孔和串扰   https://www.intel.com/programmable/technical-pdfs/683864.pdf
  -------------------------------------------------------------------------------------------------------------------------------------------------------------------------

研究重点：

-   FPGA Pin Planning；
-   Bank 和 I/O 电压；
-   Power Architecture；
-   PDN；
-   高速差分；
-   SerDes；
-   Via Stub；
-   Back-drilling；
-   Channel Loss；
-   Crosstalk；
-   DDR；
-   Thermal。

AN 315
是较早的高速设计资料，可作为基础知识，不应代替新一代器件专用规则。

## 10.3 Texas Instruments

**优先级：最高。**

### 通用高速 PCB

SCAA082A --- High-Speed Layout Guidelines

https://www.ti.com/lit/an/scaa082a/scaa082a.pdf

覆盖：

-   EMI / EMC；
-   Clock；
-   Transmission Lines；
-   Crosstalk；
-   Differential Signals；
-   Return Current；
-   Stackup；
-   Power / Ground；
-   Decoupling；
-   Trace / Via。

### DDR

SPRACU1A --- AM64x/AM243x DDR Board Design and Layout Guidelines

https://www.ti.com/lit/an/spracu1a/spracu1a.pdf

覆盖：

-   DDR4 / LPDDR4；
-   Stackup；
-   Bypass Capacitors；
-   Placement；
-   Keepout；
-   VREF / VTT；
-   Net Classes；
-   Termination；
-   CK / ADDR / CTRL；
-   Data Group Routing；
-   Bit Swapping。

### RF

SWRA640H --- CC13xx/CC26xx Hardware Configuration and PCB Design
Considerations

https://www.ti.com/lit/an/swra640h/swra640h.pdf

覆盖：

-   RF Front-End；
-   Stackup；
-   Balun；
-   LC Filter；
-   Decoupling；
-   Crystal Placement；
-   Current Return Path；
-   Antenna Matching；
-   Transmission Lines。

### 电源

  -------------------------------------------------------------------------------------------------
  文档                    内容                    链接
  ----------------------- ----------------------- -------------------------------------------------
  SNVA021C                Buck 电源 Layout        https://www.ti.com/lit/an/snva021c/snva021c.pdf
                          Guidelines              

  SLVA958B                Buck 应用笔记索引       https://www.ti.com/lit/an/slva958b/slva958b.pdf
  -------------------------------------------------------------------------------------------------

### Ethernet

SNLA387 --- Ethernet PHY PCB Design Layout Checklist

通过 TI 官方文档检索 SNLA387。

重点：MDI
差分对、磁性器件、RJ45、时钟、RBIAS、走线长度、阻抗和回流路径。

## 10.4 Analog Devices

**优先级：最高。**

### RF / Mixed Signal

PCBs Layout Guidelines for RF & Mixed-Signal

通过 ADI 官方资源检索：

https://www.analog.com/en/resources.html

### MT Tutorial 系列

  编号     名称                               领域
  -------- ---------------------------------- -------------
  MT-031   Grounding Data Converters          AGND / DGND
  MT-101   Decoupling Techniques              去耦
  MT-094   Microstrip and Stripline Design    传输线
  MT-097   Dealing with High Speed Logic      高速数字
  MT-095   EMI, RFI, and Shielding Concepts   EMI / RFI
  MT-096   RFI Rectification Concepts         射频干扰
  MT-092   Electrostatic Discharge            ESD
  MT-093   Thermal Design Basics              热设计
  MT-099   Analog Circuit Simulation          模拟仿真
  MT-098   Low Voltage Logic Interfacing      低压接口

官方入口：https://www.analog.com/en/resources/analog-dialogue/studentzone/studentzone.html

部分 PDF：

-   https://www.analog.com/media/en/training-seminars/tutorials/MT-031.pdf
-   https://www.analog.com/media/jp/training-seminars/tutorials/MT-101.pdf
-   https://www.analog.com/media/en/training-seminars/tutorials/MT-094.pdf

### 高速 ADC / DAC

-   AN-1142 --- Techniques for High Speed ADC PCB Layout；
-   Schematic and Layout Guidelines for High-Speed Data Converters；
-   CN0585；
-   Mixed-Signal PCB Guidelines。

### RF 专项

-   Avoid PC-Layout "Gotchas" in ISM-RF Products；
-   Power Supply and Ground Design for a WiFi Transceiver。

研究重点：电感磁耦合、匹配网络共享过孔、RF
走线、地平面、晶振寄生、滤波器和 RF 电源。

## 10.5 NXP

**优先级：高。**

### i.MX 8M Plus Hardware Developer's Guide

通过 NXP 官方产品资源获取：

https://www.nxp.com/products/i.MX-8M-Plus

重点：

-   Schematic Checklist；
-   DDR / LPDDR4；
-   PCB Stackup；
-   PDN；
-   Component Placement；
-   Power Routing；
-   Differential Signals；
-   USB；
-   PCIe；
-   Ethernet；
-   Thermal。

其他资料：

-   i.MX 93 Hardware Design Guide；
-   i.MX RT Hardware Design；
-   Layerscape Hardware Design Guides；
-   Ethernet PHY Hardware Design Guides；
-   RF Transceiver Reference Designs。

## 10.6 STMicroelectronics

**优先级：高。**

  文档     内容                              链接
  -------- --------------------------------- --------------------
  AN5373   STM32U575/585 硬件设计            ST 官方检索 AN5373
  AN1709   MCU EMC 设计                      ST 官方检索 AN1709
  AN2867   STM32 Oscillator Design           ST 官方检索 AN2867
  AN5036   MCU / MPU 热管理                  ST 官方检索 AN5036
  AN4879   USB Hardware and PCB Guidelines   ST 官方检索 AN4879

AN4879 覆盖 USB FS、HS、ULPI、PHY、ESD/EMI、Clock、VBUS 和 PCB Layout。

## 10.7 Infineon

**优先级：高，尤其是功率电子。**

  文档                           内容
  ------------------------------ -------------------------------
  AN_1801_PL52                   MOSFET Gate Driver PCB Layout
  XDPS2201E PCB Layout Rules     高速开关电源
  CoolMOS Layout Guidelines      MOSFET
  CoolGaN Layout Guidelines      GaN
  CoolSiC Layout Guidelines      SiC
  EiceDRIVER Layout Guidelines   Gate Driver
  AURIX Hardware Design          Automotive MCU
  EZ-PD Hardware Design          USB-C / USB PD

资源入口：

-   https://www.infineon.com/design-resources
-   https://www.infineon.com/application-notes

## 10.8 Microchip

**优先级：高，尤其是 Ethernet 和网络设备。**

DS00005358 --- LAN969x Hardware Design Checklist

https://www.microchip.com/en-us/products/high-speed-networking-and-video/ethernet

涉及：

-   Power / Ground；
-   Reference Clock；
-   CPU Interface；
-   USB；
-   Ethernet；
-   SGMII / QSGMII；
-   XFI / SFI；
-   PCIe；
-   DDR；
-   PCB Layout。

Microchip LAN969x 参考设计中的原理图、PCB 和 Gerber
可作为真实工程测试样例。

## 10.9 Espressif

ESP Hardware Design Guidelines：

https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/

覆盖：

-   Power；
-   Reset；
-   Clock；
-   RF；
-   Stackup；
-   Antenna；
-   USB；
-   Flash；
-   GPIO；
-   ESD。

## 10.10 Nordic Semiconductor

重点：

-   nRF52832 Reference Circuitry；
-   nRF52805 Reference Circuitry；
-   nRF52840 Reference Circuitry；
-   nRF52 General PCB Design Guidelines；
-   nRF53 / nRF54 系列硬件设计资料。

官方入口：https://www.nordicsemi.com/Products

重点研究 RF 匹配网络、天线、晶振、供电、接地和 PCB 结构之间的相互影响。

------------------------------------------------------------------------

# 11. 行业标准体系

厂商设计指南和行业标准必须分开管理。

厂商指南主要解释某个器件或产品系列如何设计；行业标准定义接口、电气、制造、可靠性和互操作要求。

## 11.1 IPC

重点标准：

  标准        用途
  ----------- -------------------------------
  IPC-2221    通用 PCB 设计
  IPC-2222    刚性 PCB
  IPC-2223    柔性 PCB
  IPC-2226    HDI PCB
  IPC-2228    RF / Microwave PCB 相关设计
  IPC-2152    PCB 载流能力
  IPC-2141    高速受控阻抗板
  IPC-2251    高速电子电路封装设计
  IPC-2252    RF / Microwave PCB
  IPC-7351    SMT Land Pattern
  IPC-7095    BGA 设计与组装
  IPC-7093    Bottom Termination Components
  IPC-6012    刚性 PCB 质量规范
  IPC-6018    高频 PCB 质量规范
  IPC-A-600   裸板验收
  IPC-A-610   电子组装验收
  J-STD-001   焊接要求
  IPC-4101    刚性和多层 PCB 基材

官方入口：

-   https://www.ipc.org/standards

IPC 正式标准大多需要授权或购买。知识库必须遵守版权和再分发限制。

## 11.2 JEDEC

重点：

-   JESD79 系列：DDR；
-   JESD79-3：DDR3；
-   JESD79-4：DDR4；
-   JESD79-5：DDR5；
-   JESD209 系列：LPDDR；
-   JESD209-4：LPDDR4；
-   JESD209-5：LPDDR5；
-   JESD238：HBM3 相关规范。

官方入口：

-   https://www.jedec.org/standards-documents
-   https://www.jedec.org/standards-documents/focus/memory

JEDEC 定义器件和接口规范，不等于给出了某款 SoC 的完整 PCB Layout 约束。

## 11.3 PCI-SIG

重点：

-   PCIe Base Specification；
-   CEM Specification；
-   M.2 Specification；
-   PHY Test Specification；
-   Compliance Test Specification；
-   ECN。

官方入口：

-   https://pcisig.com/specifications

截至本文件整理时，前序调研记录的 PCIe Base Specification 最新批准版本为
Revision 7.1（2026-09-17）。正式使用前仍需重新核对版本状态。

## 11.4 USB-IF

重点：

-   USB 2.0；
-   USB 3.2；
-   USB4；
-   USB Type-C；
-   USB Power Delivery；
-   Compliance Test Specifications。

官方入口：

-   https://www.usb.org/documents

## 11.5 MIPI Alliance

重点：

-   D-PHY；
-   C-PHY；
-   M-PHY；
-   CSI-2；
-   DSI-2；
-   A-PHY。

官方入口：

-   https://www.mipi.org/specifications

正式规范可能需要会员权限。

## 11.6 其他组织

  组织              标准              领域
  ----------------- ----------------- --------------
  IEEE              IEEE 802.3        Ethernet
  IEEE              IEEE 802.11       Wi-Fi
  IBIS Open Forum   IBIS / IBIS-AMI   SI 模型
  VESA              DisplayPort       高速显示
  HDMI Forum        HDMI              音视频
  IEC               IEC 61000         EMC
  IEC               IEC 62368-1       设备安全
  ISO               ISO 26262         汽车功能安全

IBIS 官方入口：https://ibis.org/

------------------------------------------------------------------------

# 12. Rule Engine：从文档到可执行规则

知识库不能只把 PDF 放进 RAG。

目标是建立四层体系：

``` text
Layer 1: Source Documents
  原厂 PDF / HTML / 标准 / 参考设计
          ↓
Layer 2: Structured Knowledge
  器件、拓扑、参数、适用范围、证据
          ↓
Layer 3: Executable Rules
  Placement / Routing / Stackup / Timing / RF
          ↓
Layer 4: Engineering Validation
  EDA / 计算 / 仿真 / 实测
```

## 12.1 Rule Schema

每条规则至少包含：

-   rule_id；
-   manufacturer；
-   device_family；
-   exact_part_number（如适用）；
-   package；
-   interface；
-   topology；
-   source_document；
-   source_revision；
-   source_section；
-   source_page；
-   rule_type；
-   parameters；
-   assumptions；
-   validation_method；
-   confidence；
-   status；
-   reviewer；
-   superseded_by。

示例：

``` json
{
  "rule_id": "DDR4-DQ-DQS-001",
  "domain": "high_speed_memory",
  "manufacturer": "AMD",
  "device_family": "Versal",
  "source_document": "UG863",
  "source_revision": "1.12",
  "rule_type": "timing",
  "scope": {
    "interface": "DDR4",
    "signal_groups": ["DQ", "DQS"]
  },
  "parameters": {
    "matching_method": "package_delay_compensated"
  },
  "validation": {
    "method": "timing_constraint_engine",
    "requires_package_delay": true,
    "requires_stackup": true
  },
  "status": "requires_device_specific_parameters"
}
```

## 12.2 规则提取流水线

``` text
Official PDF / HTML
       ↓
Document Parser
       ↓
Section / Table / Image Extraction
       ↓
LLM Semantic Extraction
       ↓
Structured Rule JSON
       ↓
Schema Validation
       ↓
Human / Expert Review
       ↓
Rule Registry
       ↓
Executable Validator
       ↓
Benchmark / Regression
       ↓
Release Rule Pack
```

建议工具：

-   PDF：PyMuPDF；
-   PDF 表格：Camelot / pdfplumber；
-   HTML：BeautifulSoup；
-   Schema：Pydantic；
-   验证：JSON Schema + pytest；
-   文档检索：SQLite FTS5，后续再接向量数据库；
-   版本：Git。

必须保留原始 PDF、页码、页面截图、表格、规则、审核记录和来源 URL。PCB
规则中的关键内容可能在图示中，不能只做文本抽取。

## 12.3 规则适用范围

同一接口名称不意味着不同芯片的规则相同。

例如 AMD Versal、TI AM64x、NXP i.MX 的 DDR
设计可能具有不同控制器、封装、拓扑和时序预算。

规则加载时必须匹配：

-   厂商；
-   器件系列；
-   具体料号；
-   封装；
-   接口；
-   拓扑；
-   层叠假设；
-   文档版本。

不能直接把不同厂商的参数取交集后当成统一标准。

------------------------------------------------------------------------

# 13. API 与数据模型

后端使用 REST + WebSocket。

REST 处理工程与操作请求；WebSocket 推送长时间任务进度、日志和结果。

## 13.1 Project API

  Method   Endpoint                              功能
  -------- ------------------------------------- ----------
  POST     `/api/v1/projects/import`             导入工程
  GET      `/api/v1/projects/{id}`               工程信息
  GET      `/api/v1/projects/{id}/eir`           获取 EIR
  GET      `/api/v1/projects/{id}/components`    器件查询
  GET      `/api/v1/projects/{id}/nets`          网络查询
  GET      `/api/v1/projects/{id}/stackup`       层叠查询
  GET      `/api/v1/projects/{id}/constraints`   约束查询
  POST     `/api/v1/projects/{id}/analyze`       工程分析

## 13.2 Agent API

  Method   Endpoint                             功能
  -------- ------------------------------------ ----------
  POST     `/api/v1/agent/chat`                 对话
  POST     `/api/v1/agent/plan`                 任务规划
  GET      `/api/v1/agent/tasks/{id}`           任务状态
  POST     `/api/v1/agent/tasks/{id}/approve`   批准
  POST     `/api/v1/agent/tasks/{id}/cancel`    取消
  POST     `/api/v1/agent/tasks/{id}/resume`    恢复

## 13.3 Design API

-   `/api/v1/design/schematic`
-   `/api/v1/design/components/select`
-   `/api/v1/design/placement`
-   `/api/v1/design/routing`
-   `/api/v1/design/stackup`
-   `/api/v1/design/constraints`

## 13.4 Verification API

-   `/api/v1/verify/drc`
-   `/api/v1/verify/erc`
-   `/api/v1/verify/constraints`
-   `/api/v1/verify/simulation`
-   `/api/v1/verify/manufacturing`
-   `/api/v1/verify/reports/{id}`

## 13.5 所有修改接口的安全参数

支持：

-   `dry_run`；
-   `base_revision`；
-   `idempotency_key`；
-   `approval_id`；
-   `affected_objects`；
-   `operation_scope`。

防止重复执行、过期状态覆盖和未经批准的工程修改。

------------------------------------------------------------------------

# 14. GitHub Monorepo 仓库结构

仓库名建议：`ai-native-lceda`

``` text
ai-native-lceda/
├── README.md
├── LICENSE
├── CONTRIBUTING.md
├── CHANGELOG.md
├── ROADMAP.md
├── SECURITY.md
├── pyproject.toml
├── package.json
├── pnpm-workspace.yaml
│
├── apps/
│   ├── lceda-extension/
│   │   ├── extension.json
│   │   ├── package.json
│   │   └── src/
│   │       ├── index.ts
│   │       ├── panels/
│   │       ├── bridge/
│   │       ├── commands/
│   │       ├── events/
│   │       └── services/
│   ├── backend/
│   │   ├── main.py
│   │   ├── api/
│   │   ├── runtime/
│   │   ├── config/
│   │   └── lifecycle/
│   └── web-console/
│
├── core/
│   ├── eir/
│   ├── knowledge/
│   ├── constraints/
│   ├── geometry/
│   ├── diff/
│   ├── evidence/
│   └── revisions/
│
├── agents/
│   ├── orchestrator/
│   ├── project_agent/
│   ├── schematic_agent/
│   ├── component_agent/
│   ├── placement_agent/
│   ├── routing_agent/
│   ├── verification_agent/
│   ├── ddr_agent/
│   ├── rf_agent/
│   └── manufacturing_agent/
│
├── skills/
│   ├── aether-engineer/
│   ├── project-understanding/
│   ├── schematic-design/
│   ├── component-selection/
│   ├── pcb-placement/
│   ├── pcb-routing/
│   ├── multilayer-design/
│   ├── high-speed-design/
│   ├── ddr-design/
│   ├── pcie-design/
│   ├── rf-design/
│   ├── signal-integrity/
│   ├── power-integrity/
│   ├── simulation/
│   ├── verification/
│   └── manufacturing/
│
├── engines/
│   ├── placement/
│   ├── routing/
│   │   ├── base.py
│   │   ├── lceda/
│   │   ├── freerouting/
│   │   └── optimizer/
│   ├── simulation/
│   │   ├── ngspice/
│   │   ├── si/
│   │   └── em/
│   └── optimization/
│
├── adapters/
│   ├── lceda/
│   ├── kicad/
│   ├── model_providers/
│   ├── datasheet/
│   └── manufacturing/
│
├── protocols/
│   ├── api/
│   ├── events/
│   ├── tools/
│   └── schemas/
│
├── knowledge-base/
│   ├── 00_general/
│   ├── 01_schematic/
│   ├── 02_pcb_layout/
│   ├── 03_power_integrity/
│   ├── 04_high_speed/
│   ├── 05_memory/
│   ├── 06_interfaces/
│   ├── 07_rf/
│   ├── 08_hdi/
│   ├── 09_manufacturing/
│   ├── 10_simulation/
│   └── vendors/
│       ├── amd/
│       ├── intel_altera/
│       ├── ti/
│       ├── analog_devices/
│       ├── nxp/
│       ├── st/
│       ├── infineon/
│       ├── microchip/
│       ├── espressif/
│       └── nordic/
│
├── rulepacks/
│   ├── general-pcb/
│   ├── amd-versal/
│   ├── amd-ultrascale/
│   ├── intel-agilex/
│   ├── ti-ddr/
│   ├── adi-rf/
│   ├── usb/
│   └── hdi/
│
├── evaluation/
│   ├── benchmarks/
│   ├── fixtures/
│   ├── scoring/
│   ├── regression/
│   └── reports/
│
├── examples/
│   ├── simple_mcu/
│   ├── multilayer_board/
│   ├── ddr_reference/
│   ├── rf_reference/
│   └── routing_benchmark/
│
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── contract/
│   ├── safety/
│   └── end_to_end/
│
├── docs/
│   ├── architecture/
│   ├── api/
│   ├── development/
│   ├── skills/
│   ├── benchmarks/
│   ├── security/
│   └── user-guide/
│
└── scripts/
    ├── setup.sh
    ├── dev.sh
    ├── test.sh
    ├── build.sh
    └── benchmark.sh
```

## 14.1 模块依赖原则

-   `agents/` 决定下一步做什么；
-   `engines/` 执行算法；
-   `core/` 保存工程数据、规则和验证逻辑；
-   `adapters/` 连接外部工具；
-   `apps/` 负责用户界面；
-   `knowledge-base/` 保存有来源的知识资料；
-   `rulepacks/` 保存经过结构化和审核的可执行规则。

`core/` 不应依赖 UI 或具体模型厂商。

------------------------------------------------------------------------

# 15. 测试、Benchmark 与评测体系

建议建立公开的：

**ChatElectra Hardware Engineering Benchmark v0.1**

初始样例规划：

  测试组         建议样例数 验证内容
  ------------ ------------ -------------------------------
  工程理解               10 器件、引脚、网络、层叠
  原理图生成              5 连接和电气规则
  器件选型                5 封装和引脚兼容性
  PCB 布局                5 锁定条件和几何约束
  PCB 布线                5 布通率、DRC、差分和等长
  DDR                     3 拓扑、分组和时序
  RF                      2 阻抗和模型参数
  工程交付                5 BOM、Gerber、贴片和版本一致性

这些是建议的起始规模，不是比赛硬性要求。

## 15.1 评测指标

-   工程理解准确率；
-   需求满足率；
-   布线完成率；
-   DRC / ERC 通过率；
-   高速约束通过率；
-   误修改率；
-   仿真与实测一致性；
-   任务耗时；
-   Token 和工具调用成本；
-   独立复现成功率。

## 15.2 三组对照实验

  组别   系统                                     目的
  ------ ---------------------------------------- ------------------
  A      基础模型 + 官方 EDA 工具                 基线
  B      基础模型 + 自研确定性工具                衡量工具贡献
  C      完整 ChatElectra Agent + Skills + 工具   衡量完整系统增益

使用相同模型版本、输入工程、工具预算和验收条件。

## 15.3 故障注入

故意注入：

-   错误引脚映射；
-   过期固件参数；
-   不兼容替代料；
-   差分网络不匹配；
-   违反锁定条件；
-   错误贴片坐标；
-   不连续参考平面；
-   错误阻抗假设；
-   DDR 时序超限。

系统应能发现问题，并在证据不足时明确报告无法判定。

------------------------------------------------------------------------

# 16. Solo 开发范围与九周比赛计划

开发资源只有一个人，必须优先实现完整的垂直业务链路，而不是先把所有模块的文件夹和空接口写完。

建议时间预算：

  模块                     时间占比
  ---------------------- ----------
  LCEDA 集成与工程解析          25%
  EIR 与工程验证                20%
  Agent / Skill                 20%
  布局布线                      15%
  高速与专业领域                10%
  测试、文档和展示              10%

## 第 1 周：12 月 6--12 日

目标：AI 真正连接 LCEDA。

-   建立 GitHub 仓库；
-   创建官方扩展；
-   调通 Run API Gateway；
-   建立 FastAPI 服务；
-   打通 Extension ↔ Backend；
-   读取当前工程；
-   获取原理图、PCB、器件和网络；
-   建立 EIR Schema。

验收：

-   LCEDA 内显示 AI 侧边栏；
-   能识别当前工程；
-   能回答器件数量、网络数量、层数；
-   能定位器件和网络；
-   后端断开时扩展能正确显示断线状态。

## 第 2 周：12 月 13--19 日

目标：工程理解。

-   EIR 基础模型；
-   原理图拓扑；
-   PCB 器件和焊盘；
-   Pin-Net-Pad 关系；
-   BOM；
-   工程快照；
-   工程问答 Agent。

验收：

-   随机抽取 20 个器件，核对位号、封装和网络；
-   随机抽取 20 条网络，核对连接关系；
-   能发现原理图与 PCB 不一致；
-   输出结构化工程报告。

## 第 3 周：12 月 20--26 日

目标：Agent 任务规划和审批。

-   Chief Engineer；
-   Task Planner；
-   Tool Registry；
-   Skill Loader；
-   Model Provider Adapter；
-   状态机；
-   操作审批；
-   工具日志。

验收：用户提出需求后，Agent
能分析、读取、规划、展示影响对象、等待批准、执行简单修改并回读验证。

## 第 4 周：12 月 27 日--1 月 2 日

目标：原理图和器件设计。

-   Component Agent；
-   器件选型；
-   Pin Mapping；
-   原理图生成；
-   网络连接；
-   ERC / DRC；
-   变更差异。

验收：生成一份可在 LCEDA 打开的真实小型 MCU
外围工程，故意引入的连接错误可以被发现。

## 第 5 周：1 月 3--9 日

目标：PCB 布局布线。

-   Placement Agent；
-   Net Classification；
-   Routing Orchestrator；
-   LCEDA Router Adapter；
-   FreeRouting Adapter；
-   结果导入和回读；
-   DRC。

验收：中等复杂度 PCB
上完成候选布局、自动路由、未布通识别、锁定器件保护和布线指标统计。

## 第 6 周：1 月 10--16 日

目标：高速工程基础。

-   Stackup Model；
-   Differential Pair；
-   Length Matching；
-   Impedance Adapter；
-   DDR Net Classifier；
-   DDR Constraint Engine；
-   SPICE Adapter。

验收：识别 DDR 参考工程中的一个 Byte
Lane，计算时延、发现故意违反的约束，并完成一个 SPICE 案例。

## 第 7 周：1 月 17--23 日

目标：RF 和闭环优化。

-   RF Agent；
-   传输线参数；
-   50 Ω 计算；
-   匹配网络分析；
-   多目标优化；
-   Revision；
-   Evidence Engine；
-   自动回归。

验收：分析 RF 参考工程，生成候选参数并通过独立计算或仿真验证。

如果 RF 流程不稳定，优先保证 DDR 和普通多层板的闭环质量。

## 第 8 周：1 月 24--30 日

目标：产品化。

-   UI 整合；
-   多任务；
-   操作审批；
-   回滚；
-   报告；
-   Benchmark；
-   模型适配；
-   安装脚本；
-   异常恢复。

验收：第三方按照 README 完成安装、连接、工程分析、任务执行和报告复核。

## 第 9 周：1 月 31 日--2 月 6 日

目标：比赛交付。

-   冻结功能；
-   修复 Bug；
-   完成测试；
-   冻结模型和工具版本；
-   多模型验证；
-   中文 README；
-   验收表；
-   演示视频；
-   三个运行案例；
-   许可证和仓库检查。

## 最后阶段：2 月 7--12 日

不再开发大型功能，只处理安装、兼容、复现、文档和提交问题。

比赛截止日期和具体要求应以官方赛事主页实时公告为准。

------------------------------------------------------------------------

# 17. 比赛演示与交付方案

建议用三个不同难度的工程证明产品能力。

## 案例 A：完整数字控制板

必须完成：

-   自然语言需求；
-   原理图；
-   器件选型；
-   PCB 布局；
-   自动布线；
-   DRC；
-   BOM。

这是证明产品基本能力的案例。

## 案例 B：复杂多层板优化

建议：

-   8 层 PCB；
-   差分对；
-   长度匹配；
-   BGA 扇出分析；
-   多路布线；
-   自动优化。

这是证明产品不是简单画板工具的案例。

## 案例 C：DDR 专业设计分析

建议：

-   DDR 网络识别；
-   Byte Lane 分组；
-   时序约束提取；
-   阻抗分析；
-   违规定位；
-   修改前后对比。

这是证明领域知识和工程推理能力的案例。

RF 可以作为第四个附加案例。

## 17.1 视频叙事

建议 4--5 分钟：

  时间         展示
  ------------ -----------------------------
  0:00--0:30   LCEDA 内的 ChatElectra
  0:30--1:15   自然语言需求和任务规划
  1:15--2:00   真实原理图和 PCB 生成
  2:00--2:45   多层布局布线和优化
  2:45--3:30   DDR 约束分析
  3:30--4:15   故意引入错误并自动发现
  4:15--5:00   Benchmark、证据链和开源仓库

最重要的演示不是聊天框中的长回答，而是 LCEDA
工程真实发生变化，并且每次变化都可以独立验证。

------------------------------------------------------------------------

# 18. 风险、约束与工程原则

  --------------------------------------------------------------------------------------
  风险                    影响                    解决方式
  ----------------------- ----------------------- --------------------------------------
  LCEDA API               无法执行部分工程修改    Adapter 隔离、版本探测、回退
  不支持某些复杂操作                              

  EIR 与原生工程不一致    可能产生错误判断        原生工程作为唯一事实来源，修改后回读

  自动布线质量不足        无法满足复杂设计        多引擎调度、失败分类、人工接管

  模型生成错误电路        电气风险                Datasheet、ERC、规则和仿真

  DDR/RF 参数缺失         结果不可信              缺少关键参数时禁止自动判定

  Skill 过于庞大          维护困难                按需加载、独立测试

  Solo 资源不足           计划失控                优先完成三条完整垂直切片

  客户端 API 变化         兼容问题                版本适配、契约测试

  模型成本高              运行效率低              缓存、分级模型、确定性工具优先
  --------------------------------------------------------------------------------------

## 必须坚持的工程原则

1.  不直接覆盖用户原工程；
2.  所有修改默认在独立副本执行；
3.  每次修改有审计记录和回滚能力；
4.  DRC 通过不代表设计完全合格；
5.  未验证的结果必须标为未验证；
6.  不编造器件参数、时序和材料参数；
7.  所有重要规则有来源和适用范围；
8.  模型、Skill、工具分别评测；
9.  高速和 RF 设计必须结合适当仿真或实测；
10. 任何自动操作都不能绕过用户的权限和审批策略。

------------------------------------------------------------------------

# 19. 第一阶段执行清单

第一阶段目标：先证明 ChatElectra 能真实连接 LCEDA、读取工程并生成 EIR。

-   [ ] 创建 `ai-native-lceda` GitHub 仓库
-   [ ] 克隆官方 `easyeda-api-sdk`
-   [ ] 阅读官方 API Skill
-   [ ] 安装目标版本 LCEDA Pro
-   [ ] 测试 Run API Gateway
-   [ ] 创建 Python FastAPI Backend
-   [ ] 建立 Extension ↔ Backend 通信
-   [ ] 实现 Project Inspector
-   [ ] 实现 EIR v0.1
-   [ ] 完成一个真实工程读取案例
-   [ ] 建立 pytest / Vitest
-   [ ] 发布架构文档

建议仓库初始化：

``` bash
mkdir ai-native-lceda
cd ai-native-lceda

git init

mkdir -p apps
mkdir -p core/eir
mkdir -p agents
mkdir -p skills
mkdir -p engines
mkdir -p adapters
mkdir -p protocols
mkdir -p evaluation
mkdir -p examples
mkdir -p tests
mkdir -p docs
mkdir -p scripts

git add .
git commit -m "chore: initialize ChatElectra architecture"
```

第一阶段只做三个模块：

-   `apps/lceda-extension`
-   `apps/backend`
-   `core/eir`

先完成一次真实工程读取和 EIR 转换，再开始复杂 Agent 开发。

------------------------------------------------------------------------

# 20. 官方资料与参考链接

以下为项目资料入口。部分资料为前期调研中确认的具体文档，部分为官方资源目录，需要按器件系列和版本继续检索。链接存在不代表文档已下载、全文解析或许可审核完成。

## AMD

-   UG583：https://docs.amd.com/r/en-US/ug583-ultrascale-pcb-design
-   UG863：https://docs.amd.com/r/en-US/ug863-versal-pcb-design
-   UG863 中文：https://docs.amd.com/r/zh-CN/ug863-versal-pcb-design
-   UG1099：https://docs.amd.com/r/en-US/ug1099-bga-device-design-rules
-   UG1506：https://docs.amd.com/r/en-US/ug1506-acap-board-system-design-methodology
-   UG1504：https://docs.amd.com/r/en-US/ug1504-acap-system-solution-planning-methodology
-   AMD 文档中心：https://docs.amd.com/

## Intel / Altera

-   Agilex 7 User
    Guide：https://cdrdv2-public.intel.com/814029/ug-814028-814029.pdf
-   AN
    886：https://cdrdv2-public.intel.com/773606/an886-683634-773606.pdf
-   Agilex SI
    Guide：https://www.intel.com/programmable/technical-pdfs/683864.pdf
-   Intel FPGA
    文档：https://www.intel.com/content/www/us/en/products/details/fpga.html

## Texas Instruments

-   SCAA082A：https://www.ti.com/lit/an/scaa082a/scaa082a.pdf
-   SPRACU1A：https://www.ti.com/lit/an/spracu1a/spracu1a.pdf
-   SWRA640H：https://www.ti.com/lit/an/swra640h/swra640h.pdf
-   SNVA021C：https://www.ti.com/lit/an/snva021c/snva021c.pdf
-   SLVA958B：https://www.ti.com/lit/an/slva958b/slva958b.pdf
-   TI Reference
    Designs：https://www.ti.com/reference-designs/index.html
-   TI Application Notes：https://www.ti.com/lit/

## Analog Devices

-   ADI Resources：https://www.analog.com/en/resources.html
-   MT-031：https://www.analog.com/media/en/training-seminars/tutorials/MT-031.pdf
-   MT-101：https://www.analog.com/media/jp/training-seminars/tutorials/MT-101.pdf
-   MT-094：https://www.analog.com/media/en/training-seminars/tutorials/MT-094.pdf
-   Circuits from the
    Lab：https://www.analog.com/en/resources/reference-designs/circuits-from-the-lab.html

## NXP

-   i.MX 8M Plus：https://www.nxp.com/products/i.MX-8M-Plus
-   i.MX 93：https://www.nxp.com/products/i.MX-93
-   NXP
    Processors：https://www.nxp.com/products/processors-and-microcontrollers

## ST

-   ST 官方文档：https://www.st.com/
-   AN4879、AN5373、AN1709、AN2867、AN5036 可按编号在 ST 官网检索。

## Infineon

-   Design Resources：https://www.infineon.com/design-resources
-   Application Notes：https://www.infineon.com/application-notes

## Microchip

-   Ethernet：https://www.microchip.com/en-us/products/high-speed-networking-and-video/ethernet
-   Application Notes：https://www.microchip.com/en-us/application-notes

## Espressif

-   Hardware Design
    Guidelines：https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/

## Nordic

-   Products and Documentation：https://www.nordicsemi.com/Products

## 行业标准

-   IPC：https://www.ipc.org/standards
-   JEDEC：https://www.jedec.org/standards-documents
-   JEDEC Memory：https://www.jedec.org/standards-documents/focus/memory
-   PCI-SIG：https://pcisig.com/specifications
-   USB-IF：https://www.usb.org/documents
-   MIPI：https://www.mipi.org/specifications
-   IBIS：https://ibis.org/

## LCEDA / 嘉立创 EDA

-   官方文档：https://prodocs.lceda.cn/
-   API SDK：https://github.com/easyeda/easyeda-api-sdk
-   CLI Skill：https://github.com/easyeda/easyeda-cli-skill
-   EPRJ3 Skill：https://github.com/easyeda/easyeda-eprj3-skill
-   官方自动化示例：https://github.com/easyeda/using-easyeda-cli-to-design-pcb-with-ai

## 第三方工具

-   FreeRouting：https://github.com/freerouting/freerouting
-   ngspice：https://ngspice.sourceforge.io/
-   OR-Tools：https://developers.google.com/optimization
-   NetworkX：https://networkx.org/
-   Shapely：https://shapely.readthedocs.io/
-   PyMuPDF：https://pymupdf.readthedocs.io/

------------------------------------------------------------------------

# 项目最终原则

ChatElectra 不应该成为一个"能生成 PCB 图片的 AI"。

它应该是一个能够理解工程、掌握专业规则、调用设计工具、执行修改、验证结果并承担工程过程可追溯性的
AI-Native EDA 平台。

短期目标是与 LCEDA 深度集成，完成真实可运行的工程闭环。

长期目标是建立独立的
EIR、硬件知识图谱、约束求解器、路由优化和验证系统，让 ChatElectra
能够扩展到不同 EDA、不同芯片厂商和不同复杂度的电子产品。

**Understand. Design. Route. Verify. Build.**

**ChatElectra --- Your AI Hardware Engineer.**
