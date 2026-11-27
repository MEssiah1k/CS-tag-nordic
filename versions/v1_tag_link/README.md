# CS-tag V1 单天线移频链路

V1 以 A1_B1 重复采集固定 +1 MHz 异频扫描。每端每轮包含 3 个同频 Mode-0、3 个同频 Mode-2 公共前缀和 17 个异频 Mode-2 Step。B 端接收 A 经 tag 上移频的分量，A 端接收 B 经 tag 下移频的分量。

## 构建与烧录

在本目录运行 PowerShell。构建使用 NCS v3.1.0，输出到仓库的 `build/tag-v1` 并复制 HEX 和 ELF 到 `bin`。同一份 HEX 可烧录到两端，角色由 Host 配置。烧录脚本中的默认序列号取自历史设备记录，可用参数覆盖。

```powershell
.\build.ps1
.\flash.ps1 -InitiatorSerial 001057777779 -ReflectorSerial 001057733221
```

## 采集与对照

保持 A–B 直达链路足以完成 Mode-0 同步。按实物记录 tag 的接线、供电、移频源、增益、边带和位置，确认正向 +1 MHz 和反向 −1 MHz 分量。`--tag-state` 记录操作员设置的实际状态。

```powershell
$py = '..\..\ncs\toolchains\b8b84efebd\opt\bin\python.exe'
# 也可使用已安装 host/requirements.txt 的 Python 3.9 或更新版本。
$setup = @('--tag-hw-id', '<硬件编号>', '--placement', '<A/B/tag 位置及布置>', '--setup-notes', '<接线、供电、LO 和增益>')
& $py host/experiment.py @setup --tag-state off --rounds 20
& $py host/experiment.py @setup --tag-state on  --rounds 20
& $py host/experiment.py @setup --tag-state off --rounds 20
& $py host/compare.py captures/<第一次OFF> captures/<ON> captures/<第二次OFF>
```

每条命令前手动设置 tag 状态，并保持其余设置一致。用 `--initiator`、`--reflector` 和对应的 `--initiator-serial`、`--reflector-serial` 指定实际端口和板号。会话中的固件 SHA256 来自声明烧录的 HEX 文件。`--rounds 0`（默认）持续扫描，Ctrl+C 等待当前轮结束。失败时先保留两端 UART 日志，只有两端状态确认后才继续。

完成 OFF/ON/OFF 后，使用同一配置采集 100 轮 ON 稳定性记录。从另一 tag 位置或受控衰减条件重复采集，比较两个方向变化。异频普通 tone 的可用点使用质量码 0/1 且 IQ 非零的条件。IQ 幅度以原始数值单位表示。需要确认目标分量时，将频谱仪、SDR 或受控射频连接的记录与对应会话一起归档。接收统计和 Controller 执行状态分别记录，移频路径由双向对照和实测证据判定。

## 数据和回放

`captures/<session_id>/session.json` 记录板号、声明固件与源码哈希、有效配置、tag 信息和完成率所需计数。每轮保存配置、UART 文本、通过 CRC 与一致性检查的 BIN、Step、tone、`execution.json` 和 `tag-link.json`。频率为 Controller 名义值。Host 的时间戳记录采集过程，硬件时间戳登记为 unavailable。

```powershell
& $py host/replay.py captures/<会话>/round-000001 --output evidence/replay-round-000001
& $py -m unittest discover -s host -v
```

## 当前验收状态

独立构建、Host 测试及历史异频 UART 回放已完成。历史样本来自 `full/captures/20261127-054137-010758/k1-r1`，两端均执行完成，分别保留 17 个异频普通 tone，质量码均为 2。2026-11-27 已在两块 nRF54L15 DK 上完成真机烧录和复位，并通过 1 轮固定 +1 MHz 部署检查。两端各保存 23 个 Step 和通过 CRC 校验的 BIN，控制器结束状态正常。部署检查使用 `--tag-state unknown`。tag 电路及布置登记、双向 OFF/ON/OFF 和连续 100 轮硬件验收待执行。详见 `evidence/verification.json`。
