# Key-Gle 从工作台重铺配对布线副本

这项实测使用冻结的四层 Key-Gle 键盘和单段 KEY1 遮盖输入。工作台在独立本地工程内选择底层飞线、补回 5 mil 宽的直铜，并复制和保存有独立原理图的 Board。关闭 EDA 会话，打开同一路径下的已保存结果，再用工作台 `preview_route_copy_refill` 检查其工程归属、布线回执、真实铜线、底层母区和完整原生设计摘要。用 `apply_route_copy_refill` 在此副本重铺并保存。此前的 0.6.0 对照由验证器调用宿主 SDK 执行重铺。[0.6.0 对照](../paired-workbench-refill-3/README.md) · [正常工作台的工具说明](../../../.agents/skills/review-pour-clearance/SKILL.md)

工作台重铺预览列出三个底层母区，GND 的 `e29`、`e58` 和 VUSB 的 `e814`。缺少最后一个 ID 的写请求收到 `failed/POUR_SCOPE_MISMATCH`，`saved:false`。完整授权收到 `completed/saved:true`，并逐项报告这三个母区实际派生填充的条数。回放同一个请求和在 EDA 会话关闭后用原 PCB UUID 查询 SQLite，均取得同一份回执。重铺前后，所有被修改记录的类型都是 `POURED`。母区轮廓、规则、其他铜层和线路由独立读取原生记录复核。[原始请求、回执、规则及原版对照](report.json)

## 独立验收

冻结的产品及验收器来自 `08f1ed291fb7b62b298b68a81574bb03b70b1f9b`。独立本地 Git clone 以 npm 锁文件构建，ChatElectra 0.6.1 的扩展包 SHA-256 为 `03b283261580ba985fddd604355127c5390776698b4cd6a039d7f4d1a0f08fce`。复测使用 LCEDA Pro 4.1.128。一次重铺写回执的 `completed` 指当时对活动副本完成了写入、原生记录检查和保存，本表另外从关闭后重开的工程读取。

| 冷重开对象 | 原生记录 | 全板飞线 | 全板 DRC |
| --- | ---: | ---: | ---: |
| 遮盖源板，在所有操作结束后复查 | 659 | 1 | 14 |
| 已布线的配对副本，重铺之前 | 660 | 0 | 12 |
| 同一副本，底层重铺保存后 | 660 | 0 | 11 |
| 独立临时工程中的完整原版，相同层也重铺后 | 660 | 0 | 11 |

重铺后的副本与完整原版的 11 项 DRC 逐项一致，含 10 项既有间距提示和 1 项原理图导入提示。在实际结果板上使用 `review_pour_clearance` 重新光绘，KEY1 到 GND 与 VUSB 底层铺铜并集的边距为 **202519–202539 nm**，达到本板此对象组合的 **199999.6 nm** 门限。此处测量对象为这一整段直铜与列出的底层派生铜，板上其它间距提示保留在回执内。

结果 PCB 为 `0931a1ca6c6ad078`，新铜为 `a6a630015a37e2bf`。配对原理图为 `085ea63f21c8d742`、P1 图页为 `c00bef6a10d395c2`。源板和结果板均有 905 条图页绘图记录，25 个器件及 97 条引脚的电气签名相同。三个底层母区依上述次序返回 10、8、6 条派生填充。预览与独立冷重开均可用随附光绘复算。[补线前源板捕获](captures/be23879231024452be6603a5d35ce022/native.json) · [重开后实际铺铜与签名](captures/d0e51ffdb8d04b9882c12b589682b99d/native.json) · [底层全铜](captures/d0e51ffdb8d04b9882c12b589682b99d/bottom-full.gbl) · [仅底层铺铜](captures/d0e51ffdb8d04b9882c12b589682b99d/bottom-copperfilled.gbl)

本次 20 项验收均通过。单次分项墙钟时间为工作台布线预览 **4.263 秒**，补线含写前重测、复制及保存 **7.345 秒**，重铺预览 **0.861 秒**，重铺及保存 **1.956 秒**，冷重开后工作台制造图测量 **2.046 秒**。打开工程、独立导入完整原版、离线验收和模型推理各有独立时间边界。

## 本机复验

以下第一条命令用仓库留存的三套原生与制造采集复算。第二组在本机的已授权隔离缓存中取冻结遮盖包，使用相同的工作台步骤产生全新的原生工程、报告和制造采集。真实用户工程可从工作台使用相同的预览、应用和重开检查步骤。[遮盖输入与已登记的正式试次](../masked-r1.md)

```powershell
python evaluation/probe_keygle_paired_workbench.py evaluation/native-holdout/paired-workbench-refill-061

$trials = Join-Path $env:LOCALAPPDATA 'ChatElectra/native-trials/key-gle'
$masked = Join-Path $trials 'a84da78-v1/solver/key-gle-masked.epro'
$out = Join-Path $trials ('replay-' + [guid]::NewGuid().ToString('N'))
python evaluation/probe_keygle_paired_workbench.py $out --masked $masked
if ($LASTEXITCODE -ne 0) { throw '请检查输出目录的 report.json' }
$project = Get-ChildItem -LiteralPath (Join-Path $out 'project') -Recurse -Filter '*.eprj3' -File
lceda-pro open --path $project.FullName
```

派生工程和光绘源自 @clomads / vdbx.io 的 Key-Gle，按 CC BY-SA 4.0 发布。改动为单段遮盖与补线、Board 复制、底层重铺、宿主格式转换与制造测量。[固定版上游硬件](https://github.com/vdbxio/key-gle/tree/a84da78465f0fc2ee06b5334a71222cd4f0e09b6/hardware) · [许可证](https://github.com/vdbxio/key-gle/blob/a84da78465f0fc2ee06b5334a71222cd4f0e09b6/LICENSE) · [NOTICE](https://github.com/vdbxio/key-gle/blob/a84da78465f0fc2ee06b5334a71222cd4f0e09b6/NOTICE.md)
