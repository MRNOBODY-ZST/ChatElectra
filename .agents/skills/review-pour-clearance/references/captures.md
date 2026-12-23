# 底层铺铜与直线净距复算

要在终端操作，或要指定证据存放路径时，从当前工程运行。`$repo` 是工程接入器显示的 ChatElectra 安装根。`$capture` 指向当前工程下一个**未使用**的目录。

```powershell
$repo = 'D:/Tools/ChatElectra'
$capture = Join-Path (Get-Location) 'pour-clearance-01'
$line = '<直线图元ID>'
$signal = '<走线网名>'
$reference = '<参考铺铜网名>'
python "$repo/evaluation/capture_pour_clearance.py" $capture --session '<session>' --board-id '<PCB UUID>' --trace-id $line --trace-net $signal --pour-net $reference
```

程序保存底层全对象图、仅铺铜图和 `native.json`，之后可以随时复算。

**离线复算**：先核对 `native.json` 里的 `trace.id`、`trace.net`、`pourNet` 与请求一致。需要 Python 3.11+ 和 Node.js 22+（Node 用来按采集器相同的序列化规则重算图元摘要）。LCEDA 可以关着。

```powershell
$observed = Get-Content -Raw -Encoding utf8 (Join-Path $capture 'native.json') | ConvertFrom-Json
python "$repo/evaluation/review_pour_distance.py" $capture --trace-id $observed.trace.id --trace-net $observed.trace.net --pour-net $observed.pourNet
```

多个参考网时保留一个 `--pour-net`，其余每个网加一个 `--additional-pour-net`。

## 可重放的归档样本

**真实用户入口样例（BMP280）**：设 `$capture = "$repo/evaluation/rule-regression/bmp280-user-pour-entry/capture"`，执行上面的离线复算的两行。[实机采集与离线复算回执](../../../../evaluation/rule-regression/bmp280-user-pour-entry/live-entry-1.json)

**多参考网样本（Key-Gle）**：底层 GND 与 VUSB 共三个母区。

```powershell
python "$repo/evaluation/review_pour_distance.py" "$repo/evaluation/native-holdout/direct-gap-capture-2" --trace-id bd944c15aa589c90 --trace-net KEY1 --pour-net GND --additional-pour-net VUSB
```

**较早的研究包（`bmp280-copper-capture`）**：它用保存重开的回执作身份依据。下面两条分别给出制造图边距和已配准的 SDK 原生面边距，两者相差约 5 mil，原因见[实测说明](../../../../evaluation/rule-regression/bmp280-copper-capture/README.md)。

```powershell
$sample = "$repo/evaluation/rule-regression/bmp280-copper-capture"
python "$repo/evaluation/gerber_pour_distance.py" $sample
python "$repo/evaluation/pour_clearance_bounds.py" "$sample/native.json" "$sample/bottom-copperfilled.gbl" --net GND
```
