# CS Test Mode 异频 Mode-2 双节点实验（完整采集版）

本工程针对两块 nRF54L15 DK、nRF Connect SDK v3.1.0、Zephyr 和 Nordic SoftDevice Controller。
通过公开的 `bt_le_cs_start_test()` / `bt_le_cs_stop_test()` 执行无连接 CS。
同一固件可通过 UART 切换 Initiator / Reflector。
程序保存原始 Step 字节，解析 PCT 的有符号 IQ 与质量标志，由 PC 收集双端结果。
板上没有建立 ACL、GATT 或 RAS 的业务流程。

本版本替代此前仅输出 Step 元数据的精简实验固件。此前精简版及其验证记录保留在旧归档中。
官方源码和 SDK 不需要修改，也不直接访问 RADIO 寄存器。

## 1. 目录

```text
firmware/                 Zephyr 应用源码、CMakeLists.txt、prj.conf
host/experiment.py        UART 配置、双端启动、采集、校验、CSV/JSON/BIN 导出
host/cs_data.py           原始 Step / PCT / IQ 独立解析与同频 PBR 估计
host/replay.py            从一组 UART 日志重新生成数据与结果
host/audit.py             独立复核整个 captures 目录，生成汇总报告
host/test_cs_data.py      解析边界、配对防错、相位斜率等测试
bin/                      已编译 merged.hex、zephyr.elf
evidence/                 构建日志、配置、设备与版本记录、测试日志
captures/                 实际双板数据；每次运行脚本创建独立会话目录
build.ps1                 用本机 NCS v3.1.0 构建
flash.ps1                 烧录同一固件至两块板
实测报告.md                本次实际验证结果与限制
```

## 2. 本机路径与板卡

开发目录为 `D:\cs-test-mode\full`，SDK 为 `D:\cs-test-mode\ncs\v3.1.0`。
已经存在的官方参考仓库为 `D:\cs-test-mode\zephyr`。

| 默认逻辑角色 | J-Link 完整序列号 | 本机应用串口 |
|---|---|---|
| Initiator | 001057777779 | COM12 |
| Reflector | 001057733221 | COM10 |

UART 为 **115200，8N1，无流控**。本机两块板应用使用 VCOM1；COM13 / COM11 的 VCOM0 不是本应用控制台。
重新插拔或换电脑后端口号可能变化，请用 `--initiator` / `--reflector` 指定。
进行脚本采集前关闭占用这两个串口的其他终端。
固件上电默认角色均为 Initiator，必须配置一块为 Reflector，采集脚本自动完成。
UART 配置保存在 RAM 中，复位后恢复默认值。

## 3. 编译与烧录

本机 SDK、工具链和 nrfutil 已安装。使用 PowerShell：

```powershell
& D:\cs-test-mode\full\build.ps1
```

默认目标 `nrf54l15dk/nrf54l15/cpuapp`，通过 west sysbuild 构建，
产物为 `D:\cs-test-mode\build\mode2-full\merged.hex`。
源码目录相对 `build.ps1` 定位；`-Root` 参数指定含 `ncs` 和 `build` 的开发根目录。
也可进入 NCS v3.1.0 的 toolchain shell 手工执行：

```powershell
west build -b nrf54l15dk/nrf54l15/cpuapp -d D:\cs-test-mode\build\mode2-full D:\cs-test-mode\full\firmware
```

烧录本次提供的已编译版本：

```powershell
& D:\cs-test-mode\full\flash.ps1
```

烧录自己重新编译的版本：

```powershell
& D:\cs-test-mode\full\flash.ps1 -Hex D:\cs-test-mode\build\mode2-full\merged.hex
```

脚本使用 nrfutil 的标准编程命令，会覆盖两板当前应用。
本机早期固件的应用 Flash 备份在 `D:\cs-test-mode\backups`，不包含 UICR / 完整芯片状态。

## 4. 异频机制与固定配置

默认 20 个数组元素，公共前缀 3：

```text
Initiator Channel Array: 40,41,42,43,44,...,59
Reflector Channel Array: 40,41,42,43+k,44+k,...,59+k
```

这里 `Channel` 是 CS 信道索引，名义频率为 `2402 + Channel` MHz。
`k=0` 表示频差为零，不表示 0 MHz 的射频频段。

Mode-0 与 Mode-2 各自从同一 Channel Array 的开头独立取信道，
因此双方 Mode-0 的三个 Step 使用 40、41、42；Mode-2 的前三个 Step 也使用 40、41、42。
从第 4 个 Mode-2 Step（全局零起始 index=6）开始，Reflector 相对 Initiator 偏移 k MHz。
单设备的一个 Step 只有一个配置的信道，TX 与 RX 不做额外切换。
这些是 HCI 配置和 Controller 结果对应的信道；实际空中频率与精确时序仍需频谱仪 / SDR 验证。

固定参数：

| 项目 | 值 |
|---|---|
| Main / Sub mode | Mode-2 / UNUSED |
| Mode-0 Steps | 3 |
| Main mode repetition | 0 |
| DRBG nonce 默认值 | 0x1234，可通过 UART 修改 |
| Override Config | Bit 0 + Bit 5，即 33 |
| Channel map repetition | 1 |
| Max subevents / interval | 1 / 0 |
| Subevent length | 5000 μs |
| PHY / RTT type | 1M / AA_ONLY（纯 Mode-2 不输出 RTT 距离） |
| t_IP1 / t_IP2 / t_FCS / t_PM / t_SW | 145 / 145 / 150 / 40 / 0 μs |
| Tone antenna / CS sync antenna | A1_B1 / ONE |
| CS_SYNC AA：Initiator | 0x4D7B8A2F |
| CS_SYNC AA：Reflector | 0x96F93DB1 |
| TX power | API 的 MAXIMIZE_TX_POWER 选项 |
| SNR control | 双方 NOT_USED |

两端使用同一份固件和固定时序；脚本设置相同 nonce、信道数、前缀及 run ID。
`CONFIG_BT_CENTRAL` 是此 SDK 的 Host 配置依赖，会编入连接相关基础模块；
应用代码没有创建 ACL、发现 GATT、交换 RAS 的调用。

## 5. UART 命令

每条命令以回车结束，收到 `READY` 后才能发送下一条。

| 命令 | 行为 |
|---|---|
| `role initiator` | 切换角色，offset 同时归零 |
| `role reflector` | 切换角色，offset 同时归零 |
| `offset 0` / `offset 3` | 设置 Reflector 的数组尾部偏移，单位 MHz |
| `channels 20` | 设置数组长度，范围 15～35 |
| `prefix 3` | 公共前缀长度，范围 3～数组长度 |
| `nonce 0x1234` | 设置 0～65535 的 DRBG nonce，支持十六进制 |
| `show` | 输出生效配置及完整数组 |
| `run 1001` | 使用指定采集 ID 执行一次；不填 ID 则自增 |
| `dump` | 重放最近一次的原始结果和解析输出 |
| `stop` | 空闲命令循环中的停止 / 恢复命令 |

**本版本 `run` 后的数字是采集 ID，偏移必须用 `offset` 设置。**
Initiator 仅接受 offset=0。Reflector 接受有符号整数，但生成的每个信道必须属于 2～76 且避开 23、24、25。
例如 35 信道的尾部到 74，offset=3 会越界而被拒绝；k=0～3 的标准扫描使用 20 信道。
无效参数输出 `ERROR invalid`，不改变当前配置。
配置变化不覆盖最近一次采集的角色、nonce 等元数据；`dump` 使用采集时的配置。

手工实验：先配置两端，先在 Reflector 输入 `run 1001`，
约 200 ms 后在 Initiator 输入 `run 1001`。
Reflector 的等待窗口受 Controller 行为及应用 5 秒超时限制，应尽快启动另一端。
`run` 同步执行，期间不接收即时停止命令；5 秒结果超时后自动调用 stop，最多再等待 2 秒结束事件。
日志输出完成后返回 `READY`。`stop` 用于随后恢复；若恢复失败需复位。

板上保存最近一次采集到 RAM，容量为 4096 字节 / 8 个结果回调。
下一次 `run` 会覆盖它；掉电会丢失。长期保存在 PC 的文件中，不写板上 Flash。

## 6. 一键采集

本机工具链 Python 已有 pyserial：

```powershell
$py = 'D:\cs-test-mode\ncs\toolchains\b8b84efebd\opt\bin\python.exe'
& $py D:\cs-test-mode\full\host\experiment.py --reset --swap-test --offsets 0 1 2 3 --repeat 3 --output D:\cs-test-mode\full\captures
```

使用其他 Python 时先执行 `python -m pip install -r host\requirements.txt`。
脚本输出每组执行结果，创建带时间戳和微秒的会话目录。
`--reset` 使用 nrfutil 复位默认序列号两板；换板时用 `--serials` 修改，或省略该选项。
`--swap-test` 最后交换两个物理板的 UART 角色，执行一次 k=0，再恢复默认角色与 offset=0。
省略 `--swap-test` 时保留最后一组 offset。脚本不改固件。

35 信道同频采集：

```powershell
& $py D:\cs-test-mode\full\host\experiment.py --offsets 0 --repeat 10 --channels 35 --output D:\cs-test-mode\full\captures
```

会话内每一组包含：

- `initiator.log` / `reflector.log`：完整 UART 文本，包括 start / wait / stop / end 返回码、结果头、原始字节、逐 Step 与逐 tone。
- `*-event0.bin`：未经数值转换的原始 Step 流；包含每个 Step 的 mode、channel、length 和 payload。
- `initiator.json` / `reflector.json`：结构化状态、Step、PCT、IQ、质量、扩展槽。
- `steps.csv` / `tones.csv`：方便直接分析，质量不佳的数据也保留。
- `result.json`：双端执行校验与 k=0 的距离拟合。
- 第一轮每个 k 额外包含 `*-dump.log`，验证板上保存后重放的一致性。

整个会话还有 `session.json`、`controls.json`、`results.json` 和 `summary.csv`。
程序错误会返回非零退出码，不将失败组视为通过。

## 7. 日志含义与正确性检查

`RESULT` 的 `proc=0 sub=0 proc_abort=0 sub_abort=0 abort_step=255` 表示本实验所需的正常完成状态。
结果头是在回调中保存的 Controller 状态，先于 Host 的 stop 命令，不把 Host stop 当作自然完成。
`WAIT_RESULT` / `STOP_RETURN` / `WAIT_END` 还应分别为 err=0。

`RAW` 包含字节数、IEEE CRC32 和完整十六进制 Step 流。
`STEP` 包含实际报告的 mode、channel、名义频率、长度及 payload 原文。
`MODE0` 输出 AA 检查、误码字段、RSSI、天线及频偏原始值；Reflector 的不可用频偏输出 65535。
`TONE` 包含每个 tone 的三字节 PCT，以及解析得到的 signed 12-bit `i` / `q`、
quality、extension、antenna permutation。

Quality：0=HIGH，1=MED，2=LOW，3=UNAVAILABLE。
Extension：0=普通槽，1=扩展槽且未预期扩展，2=扩展槽且预期扩展。
所有槽都保存。`quality_ok=1` 只表示 quality 属于 HIGH/MED，不保证测距有效；
扩展槽即使 quality=0，也不参与当前距离算法。
`SUMMARY` 中 empty、malformed、overflow 正常应全为零。

PC 独立检查：

1. CRC、字节数、帧边界、Controller 报告 Step 数、固件逐 Step 日志。
2. 每个 tone 的 PCT→IQ 符号扩展、quality、extension 与固件输出一致。
3. 双端 run ID、nonce、角色、偏移、信道数、前缀一致。
4. Step 序列严格为 3 个 Mode-0 + N 个 Mode-2，逐 Step 信道符合本实验数组。
5. Controller 状态与四个 API / 等待返回码均正常。

## 8. k=0 距离估计

在两端执行校验全部通过、offset 都为零时，PC 配对相同 index / channel 的普通 tone。
保留双方 quality 为 HIGH/MED、IQ 非零且 antenna permutation 一致的记录。
每个信道计算 `arg((I_A+jQ_A)*(I_B+jQ_B))`，按频率排序、相位展开并最小二乘拟合。
距离为 `-slope*c/(4*pi)`，slope 的频率单位为 Hz，与官方示例的相位乘积约定一致。
至少 8 个合格信道才输出估计，同时输出接收信道数、排除 Step、相位残差与 R²。

结果字段是有符号的 `signed_distance_m`，保留异常符号供诊断。
`available=true` 仅表示通过数据门槛并得到数值，不表示精度已验证。
算法没有做多径分离、校准或全局相位歧义消除；稀疏信道的展开也可能出错。
本次没有已知真实距离，不能用实测数值宣称定位或测距精度。
纯 Mode-2 没有 Mode-1 RTT 数据，因此不输出 RTT 距离。
**k≠0 时明确禁用距离拟合**，即使公共前缀仍有同频样本。

## 9. 离线复核与测试

```powershell
& $py -m unittest discover -s D:\cs-test-mode\full\host -v
& $py D:\cs-test-mode\full\host\replay.py D:\cs-test-mode\full\captures\<会话目录>\k0-r1
& $py D:\cs-test-mode\full\host\audit.py D:\cs-test-mode\full\captures
```

`replay.py` 会从日志重新写入该 case 的 BIN/JSON/CSV/result 文件；原始 UART 日志内容不变。
`audit.py` 只复核已有日志与 BIN，生成顶层 `audit.json`、`verified-summary.csv`。
不需要连接开发板即可重算已有数据。

## 10. 来源和当前范围

官方参考：Zephyr `ncs-v3.1.0`，commit `1612683d4010b571be79f21d86edf683aac37679`，
`samples/bluetooth/channel_sounding/cs_test`、共享 `cs_test_params.h`、
`distance_estimation.c`，以及 Host `cs.c` 的 Step / PCT API。
本工程保留公开 Test Mode 路径，重新实现 UART 配置、结果持有与 PC 数据链路。
许可为 Apache-2.0，随附 LICENSE。

已实现范围是双节点可执行性与完整采集。PAwR、多 Reflector 调度和精确空中时序验证属于后续阶段。
