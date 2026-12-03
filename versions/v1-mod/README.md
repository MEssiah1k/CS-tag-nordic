# CS-tag V1-mod 全程异频链路

这个独立工程把 Mode-0 同步也放到移频链路上，验证 tag 能否双向转发 `CS_SYNC`，以及这样设置后共同的 17 个异频 Mode-2 点是否更容易收到。使用 nRF54L15 DK、NCS v3.1.0 和 Nordic SoftDevice Controller 的公开 CS Test API。两版分别构建和烧录。

| Step | [V1 0.2.0](../v1_tag_link/README.md) | V1-mod |
| --- | --- | --- |
| Mode-0，3 步 | A、B 都用信道 `30,31,32` | A 用 `30,32,34`，B 用 `31,33,35` |
| Mode-2，前 3 步 | A、B 都用信道 `30,31,32` | A 用 `30,32,34`，B 用 `31,33,35` |
| Mode-2，后 17 步 | A 用 `43..59`，B 用 `44..60` | A 用 `43..59`，B 用 `44..60` |

V1-mod 首步 A 在 2432 MHz 收发，B 在 2433 MHz 收发。每一步默认都是 B 比 A 高 1 MHz。同一块板在同一步内用同一个频点收发。A→B 需要 tag 的 +1 MHz 分量，B→A 需要 −1 MHz 分量。带 tag 的同步待实测。[原 V1 与当前 V1-mod 的区别](V1-mod-0.2.0实验与交接说明.md)

## 构建和烧录

在本目录打开 PowerShell。预编译固件在 [`bin/merged.hex`](bin/merged.hex)，两端烧同一份镜像。重新构建使用仓库下的 `build/tag-v1-mod`。

```powershell
.\build.ps1
.\flash.ps1 -InitiatorSerial '001057777779' -ReflectorSerial '001057733221'
```

回到同频同步基线时，执行 `..\v1_tag_link\flash.ps1`，并使用 V1 目录自己的采集脚本。两块板都切换到同一个版本。默认板号和 COM 口来自历史记录，可以按实际连接覆盖。

## 采集

以下每条命令开始前，手动设置 tag 到对应状态。三次采集使用同一对板、同一摆位和相同功率。请按实际串口、tag 编号和摆位修改变量。

```powershell
$py = '..\..\ncs\toolchains\b8b84efebd\opt\bin\python.exe'
$setup = @('--initiator', 'COM12', '--reflector', 'COM10',
           '--sync-channels', '30,32,34',
           '--tag-hw-id', 'tag-01', '--placement', '填实际的 A/B/tag 摆位')
& $py host/experiment.py @setup --tag-state off --rounds 5
& $py host/experiment.py @setup --tag-state on  --rounds 5
& $py host/experiment.py @setup --tag-state off --rounds 5
& $py host/compare.py 'captures/<第一次OFF>' 'captures/<ON>' 'captures/<第二次OFF>'
```

`--rounds 0` 表示持续采集，Ctrl+C 等当前轮结束。OFF 阶段可能因为 `NO_CS_SYNC` 得不到完整轮次，采集脚本会保留报告和 UART 日志，并以非零退出码提示有轮次未完成。只要两端能回到空闲，脚本会继续采剩余轮次。`--sync-channels` 指定 A 的三个基础信道，B 自动整体加 1。

手动用 115200 串口测试时，A 输入 `role initiator`，B 输入 `role reflector`。两边用 `show` 确认 `profile=v1-mod`、各自的 `sync` 和完整 `CHANNELS`，然后先在 B、再在 A 输入 `run 1`。命令 `sync-base 30,32,34` 在两边输入相同参数，B 会自动加 1。配置只保存在当前上电会话内。

## 如何看结果

1. 先看 `tag-link.json` 的 `isolated_mode0_aa_ok`。它要求双方当轮的三个同步包均通过 AA 检查，且两张 Mode-0 信道表没有重叠。再看 `execution.json` 的 `execution_pass` 是否确认两端按计划完成 23 步。`controller` 里有 `NO_CS_SYNC`、`abort_step`、`ref_power` 和 `freq_comp_raw`。
2. 比较 OFF、ON、OFF 三段。两端只在 ON 时稳定收到同步包并完成轮次，支持同步依赖 tag。若 OFF 也能同步，检查其他接收路径。若 ON 仍无法同步，先核对 tag 在 2432–2437 MHz 内能否双向转发完整的 1M `CS_SYNC` 包。未进入 Mode-2 的轮次只用于判断同步。
3. 对比 V1 与 V1-mod 在 tag ON 时的 `tones.csv`，按两个方向分别比较 Step `6..22`。两版这一段频率相同。记录普通 tone 的质量码、IQ 和相位重复性，同时看 `ref_power`。这些用来检验换同步路径后接收是否改善。硬件 AGC 档位由 Controller 管理。

每轮保留两端 UART、原始 HCI Step BIN、解码 PCT/IQ、状态和 CSV。可以用 `host/replay.py <轮次目录> --output <新目录>` 重算。0.2.0 固件构建和主机测试已通过，发布镜像的上板验证待完成。[验证状态](evidence/verification.json)
