# CS-tag V2 双天线采集

V2 从 `../v1_tag_link` 独立复制。A 使用单天线，B 使用两阵元和外部 RF 开关。两端设置 A1_B2，持续重复固定 +1 MHz 扫描。默认每端每轮输出 3 个同频 Mode-0、3 个同频 Mode-2 公共前缀和 17 个异频 Mode-2 Step。

## 接线和固件

1. 保留足以完成 Mode-0 同步的 A–B 同频直达链路。在 B 的射频端接入开关公共端，按实物把两个 RF 支路接到 ANT1、ANT2。记录 DK 射频接入方式、开关型号、供电、逻辑电平、公共地和 ACT 状态。使用频谱仪、受控馈线或已知源分别核验两个支路，以及 tag 提供的正向 +1 MHz 和反向 −1 MHz 分量。
2. 根据开关数据表和实测填写 `firmware/boards/reflector.overlay.template`，另存为实际 `.overlay`。复用 SDK 的开关回调。复用模式 1 下，逻辑 0 对应 ANT1、逻辑 1 对应 ANT2，GPIO 极性映射到真实电平。模式 0 使用按 ANT1、ANT2 排列的独立选择线。测量从 GPIO 改变到射频稳定的时间。
3. 选择双方一致且能覆盖实际稳定时间的 `-SwitchUs`，候选为 1、2、4、10 μs，默认实验值 2 μs。控制器实际接受的 ACI、时序和完整 Step 数以真机记录为准。默认子事件预算为 24 ms，最多 35 个 Mode-2。以 10 μs 档计，每个 Mode-2 预留两组最多 3 个 50 μs 槽和 145 μs、150 μs 的间隔预算，Mode-0 和其他协议开销由剩余预算覆盖。应用单轮 35 信道的 HCI Step 净荷上界为 584 B，应用缓存 4096 B，SDK 子事件重组缓存 5600 B。

```powershell
.\build.ps1 -ReflectorOverlay .\firmware\boards\reflector.actual.overlay -SwitchUs 2
.\flash.ps1 -InitiatorSerial <A板号> -ReflectorSerial <B板号>
```

NCS 固定 v3.1.0。编译脚本默认使用本机项目内已安装的 SDK 工具链，支持 `-Role initiator` 或 `-Role reflector` 单独构建。两端制品分别落在 `bin/initiator` 和 `bin/reflector`。`.\build.ps1 -ReflectorCompileCheck` 使用 Zephyr 虚拟 GPIO 验证 B 的编译和链接，虚拟版只写到 `build/tag-v2-reflector-compile-check`。

## 校准与采集

从 `calibration/array.template.json` 复制实际标定文件。填写相对参考相位中心的阵元坐标、坐标轴和方向、开关状态到物理阵元的映射、实际接收频率处的相对增益和相位以及接线版本。记录时间、方法、适用频段和切换稳定时间。初始未测项使用 `null` 或 `unavailable`。

```powershell
$py = '..\..\ncs\toolchains\b8b84efebd\opt\bin\python.exe'
$setup = @('--initiator', 'COM12', '--reflector', 'COM10', '--initiator-serial', '<A板号>', '--reflector-serial', '<B板号>', '--tag-hw-id', '<tag编号>', '--placement', '<实际布置和方向>', '--calibration', '.\calibration\array.actual.json', '--switch-us', '2')
& $py host/experiment.py @setup --tag-state off --rounds 20
& $py host/experiment.py @setup --tag-state on  --rounds 20
& $py host/experiment.py @setup --tag-state off --rounds 20
& $py host/compare.py captures/<OFF1> captures/<ON> captures/<OFF2>
```

每个会话启动前手动设置 tag 状态。`--rounds 0` 持续扫描，Ctrl+C 等待本轮收尾。`session.json` 记录设备、配置、源码和声明的两份固件 SHA256，并保存标定文件的副本和哈希。失败轮保留 UART 日志，只有两端确认可恢复后才继续。

每轮的 `tones.csv` 包含原始 PCT、signed IQ、质量码、extension、N_AP、permutation、slot、两端天线编号与名义频率。像 `{1,2,2}` 和 `{2,1,1}` 这样的排列按 SDK 查表，最后一个位置是 extension。普通槽相对首槽起点按 `slot × (T_PM + T_SW)` 记录为协议名义时刻。硬件时间戳记录为 `unavailable`。Host 串口完成时间由 PC 时钟记录。通过 CRC 校验的原始 BIN 可用来复核解析失败轮。

`reference-pairs.csv` 按会话、轮次、Step、频率对和指定 B 参考路径对齐 A/B 普通槽，保留质量和可用性。`reflector-phase.csv` 保存 B 的另一阵元相对参考阵元的未校准相位和名义时差，可在已知方向重复采集时检查阵列响应。`tag-link.json` 按方向和路径统计可用点。执行失败轮的派生配对为空。

## 回放与验收

```powershell
& $py -m unittest discover -s host -v
& $py host/replay.py evidence/synthetic-replay-input --output evidence/replay-check
```

固定输入是合成 UART 样本，覆盖双排列、extension 和低质量槽。实测验收需在实物上确认两端 `N_AP=2` 和完整 Step、开关状态到阵元的一致性、双向 OFF/ON/OFF 接收，以及多个已知方向下可重复的相位变化。归档实物接线、标定结果和一轮通过验收的真实原始数据作为 V3 回放输入。tag 初相和顺序采样相位校正仍待标定。正式测距、AoA 和定位属于 V3。
