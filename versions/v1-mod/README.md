# CS-tag V1-mod 0.3.0 全程 3 MHz 异频

这个独立工程验证 tag 能否在 3 MHz 频差下双向转发 Mode-0 的 `CS_SYNC`，以及两端同步后能否执行完一轮 Mode-2。使用 nRF54L15 DK、NCS v3.1.0 和 Nordic SoftDevice Controller 的公开 CS Test API。

| Step | [原 V1](../v1/README.md) | V1-mod 0.3.0 |
| --- | --- | --- |
| Mode-0，3 步 | A、B 都用信道 `30,31,32` | A 用 `19,26,33`，B 用 `22,29,36` |
| Mode-2，前 3 步 | A、B 都用信道 `30,31,32` | A 用 `19,26,33`，B 用 `22,29,36` |
| Mode-2，后 17 步 | A 用 `43..59`，B 用 `44..60` | A 用 `43..59`，B 用 `46..62` |

同一步内 A 和 B 各自在自己的频率上收发。A→B 需要 tag 提供 +3 MHz 边带，B→A 需要 −3 MHz 边带。Mode-0 与 Mode-2 分别从 Channel Array 开头取值，所以前三对频点会在两个模式中各用一次。Mode-2 后 17 个点按 1 MHz 递增，A 与 B 的同一步频差始终为 3 MHz。受最高可用信道 76 限制，本版本可设置 15～34 个 Mode-2 点，默认 20。

## Mode-0 为什么选这一组

| 步 | A 信道（中心频率） | B 信道（中心频率） |
| --- | --- | --- |
| 1 | 19（2421 MHz） | 22（2424 MHz） |
| 2 | 26（2428 MHz） | 29（2431 MHz） |
| 3 | 33（2435 MHz） | 36（2438 MHz） |

下面每格为 B 的监听频率减去 A 的发送频率，单位 MHz。斜对角是希望收到的配对。反向收发时把符号取反。

| A 发 \ B 收 | B 第 1 步 | B 第 2 步 | B 第 3 步 |
| --- | ---: | ---: | ---: |
| A 第 1 步 | **+3** | +10 | +17 |
| A 第 2 步 | −4 | **+3** | +10 |
| A 第 3 步 | −11 | −4 | **+3** |

不同步号的频差绝对值只有 4、10、11、17 MHz，避开了同频、3 MHz 的整数倍，以及 1 MHz 方波从基波到九次谐波的精确频点碰撞。两端 Mode-0 频点也与各自后 17 个测量点分开。最接近目标移频的跨步组合是 −4 MHz，和 −3 MHz 边带仍只差 1 MHz。原先日志里的错步原因，以及新频点上的邻道干扰和接收裕量，都需要实测。

tag 若可调，首测建议直接设 3 MHz，并确认两个方向都有足够的目标边带。tag 若固定使用 1 MHz 方波，这版依赖落在 ±3 MHz 处的三次边带。建议先测它在三个配对上的输出功率，再做 CS，同步结果可能受这两路边带强度影响。手动换同步组时也按上表的方法检查跨步频差。

## 构建和烧录

在本目录打开 PowerShell。预编译固件在 [`bin/merged.hex`](bin/merged.hex)，两端烧同一份镜像。重新构建使用仓库下的 `build/tag-v1-mod`。

```powershell
.\build.ps1
.\flash.ps1 -InitiatorSerial '001057777779' -ReflectorSerial '001057733221'
```

回到同频同步基线时，执行 `..\v1\flash.ps1`，并使用 V1 目录自己的采集脚本。两块板都切换到同一个版本。默认板号和 COM 口来自历史记录，可以按实际连接覆盖。

## 采集

以下每条命令开始前，手动设置 tag 到对应状态。三次采集使用同一对板、同一摆位和相同功率。请按实际串口、tag 编号和摆位修改变量。

```powershell
$py = '..\..\ncs\toolchains\b8b84efebd\opt\bin\python.exe'
$setup = @('--initiator', 'COM12', '--reflector', 'COM10',
           '--sync-channels', '19,26,33',
           '--tag-hw-id', 'tag-01', '--placement', '填实际的 A/B/tag 摆位')
& $py host/experiment.py @setup --tag-state off --rounds 5
& $py host/experiment.py @setup --tag-state on  --rounds 5
& $py host/experiment.py @setup --tag-state off --rounds 5
& $py host/compare.py 'captures/<第一次OFF>' 'captures/<ON>' 'captures/<第二次OFF>'
```

`--rounds 0` 表示持续采集，Ctrl+C 等当前轮结束。OFF 阶段可能因为 `NO_CS_SYNC` 得不到完整轮次，采集脚本会保留报告和 UART 日志，并以非零退出码提示有轮次未完成。只要两端能回到空闲，脚本会继续采剩余轮次。`--sync-channels` 指定 A 的三个基础信道，B 自动整体加 3。可用 `--setup-notes` 记录 tag 实际驱动频率与射频连接。

手动用 115200 串口测试时，A 输入 `role initiator`，B 输入 `role reflector`。两边用 `show` 确认 `profile=v1-mod`、`pair_offset_mhz=3`、各自的 `sync` 和完整 `CHANNELS`，然后先在 B、再在 A 输入 `run 1`。命令 `sync-base 19,26,33` 在两边输入相同参数，B 会自动加 3。配置只保存在当前上电会话内。

## 如何看结果

1. 先看 `tag-link.json` 的 `isolated_mode0_aa_ok`。它要求双方当轮的三个同步包均通过 AA 检查，且两张 Mode-0 信道表没有重叠。再看 `execution.json` 的 `execution_pass` 是否确认两端按计划完成 23 步。两个结果分别记录。要确认实际对齐到了哪个收发窗口，需进一步看射频时序。
2. 比较 OFF、ON、OFF 三段。两端只在 ON 时稳定收到同步包并完成轮次，支持同步依赖 tag。若 OFF 也能同步，检查其他接收路径。若 ON 仍无法同步，先核对上述三对频点上的目标边带和 1M `CS_SYNC`，再按频点看 `mode0` 中的 `aa` 和 RSSI，以及 `controller` 中的 `NO_CS_SYNC` 和 `abort_step`。
3. 两端稳定完成之后，再看 `tones.csv` 中两个方向的普通 tone 质量码、IQ 和相位重复性。原 V1 与新版的 B 端测量频率不同，比较时要按实际频率对标记结果。

每轮保留两端 UART、原始 HCI Step BIN、解码 PCT/IQ、状态和 CSV。`host/replay.py <轮次目录> --output <新目录>` 按轮次记录的频差重算，也可用来回放历史 +1 MHz 采集。0.3.0 固件构建和主机测试已通过，带 tag 的同步和 Mode-2 采集待台架验证。采集流程使用本目录的 `host/experiment.py`。[验证状态](evidence/verification.json)
