# CS-tag V1 单天线移频链路

V1 以 A1_B1 重复采集固定 +1 MHz 异频扫描。每端每轮包含 3 个同频 Mode-0、3 个同频 Mode-2 公共前缀和 17 个异频 Mode-2 Step。B 端接收 A 经 tag 上移频的分量，A 端接收 B 经 tag 下移频的分量。

默认同步信道为 `30,31,32`（2432–2434 MHz）。CS Test 的两类 Step 都会从 Channel Array 开头取值，因此这也决定了前三个同频 Mode-2 点。17 个异频点仍是 A 2445–2461 MHz、B 2446–2462 MHz。同步频点和增益方案详见 [V1 同步信道与接收增益实验](docs/V1同步信道与接收增益实验.md)。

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

加 `--sync-channels 40,41,42` 可回到旧组 2442–2444 MHz。一次 OFF/ON/OFF 中的三条采集命令使用相同信道组，每个信道组分别做一次对照。手动串口可在两块板分别输入 `sync 30,31,32`，再用 `show` 核对 `CONFIG` 和完整 `CHANNELS`。主机脚本会设置并检查两端配置，联机采集使用本版本固件。

完成 OFF/ON/OFF 后，使用同一配置采集 100 轮 ON 稳定性记录。从另一 tag 位置或受控衰减条件重复采集，比较两个方向变化。异频普通 tone 的可用点使用质量码 0/1 且 IQ 非零的条件。IQ 幅度以原始数值单位表示。需要确认目标分量时，将频谱仪、SDR 或受控射频连接的记录与对应会话一起归档。接收统计和 Controller 执行状态分别记录，移频路径由双向对照和实测证据判定。

## 数据和回放

`captures/<session_id>/session.json` 记录板号、声明固件与源码哈希、有效配置、tag 信息和完成率所需计数。每轮保存配置、UART 文本、通过 CRC 与一致性检查的 BIN、Step、tone、`execution.json` 和 `tag-link.json`。频率为 Controller 名义值。Host 的时间戳记录采集过程，硬件时间戳登记为 unavailable。

`steps.csv` 保存 Mode-0 RSSI 和 AA 检查等原始解码字段。`tag-link.json` 保存两端逐点的 Mode-0 RSSI 和 AA 状态，`compare.py` 按接收端和信道汇总报告数、AA 成功数和有效 RSSI 中位数。未记录同步信道的旧日志回放仍按 `40,41,42` 校验。

```powershell
& $py host/replay.py captures/<会话>/round-000001 --output evidence/replay-round-000001
& $py -m unittest discover -s host -v
```

## 当前验收状态

0.2.0 已完成 NCS v3.1.0 构建、Host 测试及旧日志回放。2026-12-02 未枚举到调试器，当前镜像的烧录、同步新旧组和 tag 对照待验证。详见 [0.2.0 验证记录](evidence/verification-sync-channels.json)。2026-11-27 的 [0.1.0 部署记录](evidence/verification.json) 适用于旧镜像，当时以 `--tag-state unknown` 通过一轮固定 +1 MHz 扫描。
