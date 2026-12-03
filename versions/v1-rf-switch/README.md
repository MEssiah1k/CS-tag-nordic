# V1-rf-switch 0.1.0

基于 V1 的独立实验工程，验证 A 端能否在同一轮 CS Test 里让 **Mode‑0 走衰减路，Mode‑2 走直通路**。A 是 Initiator，B 是 Reflector。默认保留 V1 的信道计划，3 步 Mode‑0 同频，Mode‑2 前 3 步同频、后 17 步相差 1 MHz。每端的 Mode‑2 都使用 `A1_B1`。

| 工程 | Mode‑0 | Mode‑2 |
| --- | --- | --- |
| V1 | 两端同频，使用各自原天线 | 前 3 步同频，后 17 步异频 |
| V1-mod | A `30,32,34`，B `31,33,35`，设计为经 tag 同步 | 20 步都异频 |
| V1-rf-switch | 两端同频。A 默认选择衰减路，B 使用原天线 | 沿用 V1 信道。A 是否在首个 tone 前切到直通路是本实验的判据 |

## 接线和构建

A 板的 J1 经射频测试探头接外置 SPDT，开关的两条支路分别对应直通和衰减。示例 overlay 使用 DK 的 `P1.11`，低电平选直通，高电平选衰减。B 板使用自身天线。控制流程、端口真值表、电平要求和上板判据见 [射频开关控制与硬件接线](docs/射频开关控制与硬件接线.md)。

在本目录打开 PowerShell，用 NCS v3.1.0 构建两端，并按实际 J-Link 序号烧录。

```powershell
.\build.ps1 -InitiatorOverlay .\firmware\boards\initiator-p1-11.overlay
.\flash.ps1 -InitiatorSerial '001057777779' -ReflectorSerial '001057733221'
```

`build.ps1` 分别生成 `bin/initiator/merged.hex` 和 `bin/reflector/merged.hex`。A 端的构建目录会带上开关配置，发布目录同时保存所用 overlay。`.\build.ps1 -Role initiator -CompileCheck` 可用模拟 GPIO 检查编译，产物保留在仓库的 `build` 目录。

## 首测与采集

先不接 tag，设置 `--offset-mhz 0` 做同频检查。同一份固件可用 `--sync-ant 1` 做直通同步对照，再用 `--sync-ant 2` 让 Mode‑0 走衰减路。用示波器同时捕捉 A 的 `SELECT` 和射频包络，判断 Mode‑0 是否选中指定支路，以及第一个 Mode‑2 tone 开始前是否已经切到直通。波形和每轮 `captures` 一起保留。

```powershell
$py = '..\..\ncs\toolchains\b8b84efebd\opt\bin\python.exe'
$setup = @('--initiator', 'COM12', '--reflector', 'COM10',
           '--tag-hw-id', 'none', '--placement', '填实际 A/B 摆位',
           '--setup-notes', '填开关、衰减档和示波器记录')
& $py host/experiment.py @setup --tag-state off --offset-mhz 0 --sync-ant 1 --rounds 5
& $py host/experiment.py @setup --tag-state off --offset-mhz 0 --sync-ant 2 --rounds 5
```

手动串口为 115200。A 输入 `role initiator`、`sync-ant 2`，B 输入 `role reflector`、`offset 0`，两端 `show` 后先 B 后 A 输入同一个 `run 1`。A 的 `sync-ant 1` 是对照，B 只用 1。`CONFIG` 和 `CAPTURE` 的 `sync_ant` 记录实际请求值，`MODE0` 另有控制器报告的天线字段。

确认开关时序后，换 `--offset-mhz 1` 和实际 tag 编号，固定摆位和发射设定，对 `--sync-ant 1`、`--sync-ant 2` 分别采 `OFF → ON → OFF`。`host/compare.py` 一次读取同一档的三份采集目录。比较双端 Mode‑0 AA、RSSI 和后 17 个普通 Mode‑2 tone 的质量、可用点数与 IQ。UART 输出保留原始 Step、PCT/IQ 和 Controller 状态。`execution_pass` 表示程序和 Step 校验通过，实际射频路由以波形为准。

[对照方案与判据](docs/V1外置射频开关试探方案.md) · [配置](configs/default.json)
