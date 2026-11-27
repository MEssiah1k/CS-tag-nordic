CS Test Mode 异频 Mode-2：本机实测与使用说明
实验日期：2026-11-27（Asia/Shanghai）

一、实测结论
两块 nRF54L15 DK 已完成官方 CS Test 例程基线和无 ACL 的纯 Mode-2 实验。
在 NCS v3.1.0 / Nordic SoftDevice Controller 下，k=0、1、2、3 MHz 各运行三次。
12 次双节点实验均通过；双方每次均上报 3 个 Mode-0 和 20 个 Mode-2 Step，
Procedure Status=0，Subevent Status=0，两个 Abort Reason 均为 0，abort_step=255。
启动返回、等待结果、停止返回、等待 Test End Complete 均成功。
此结果支持“在当前参数下，控制器可按不同 Channel Array 报告完整执行”的初步结论。

二、D 盘工程布局
D:\cs-test-mode\zephyr              原样克隆的官方仓库
D:\cs-test-mode\ncs\v3.1.0          完整 SDK / west workspace
D:\cs-test-mode\ncs\toolchains      v3.1.0 配套工具链
D:\cs-test-mode\cs_mode2            独立无连接实验工程
D:\cs-test-mode\scripts             构建、UART 采集及实验脚本
D:\cs-test-mode\build               四个工程的构建产物
D:\cs-test-mode\logs                构建和原始 UART 日志
D:\cs-test-mode\backups             刷写前两块板的应用存储区备份

官方仓库：https://github.com/nrfconnect/sdk-zephyr
分支/标签：ncs-v3.1.0
Zephyr 提交：1612683d4010b571be79f21d86edf683aac37679
SDK 内 Zephyr 与独立克隆仓库提交一致。官方例程源码未修改。
配套工具链：b8b84efebd；Python 3.12.4；GCC 12.2.0。
编译目标：nrf54l15dk/nrf54l15/cpuapp；使用 sysbuild。

三、板卡及串口
A / Initiator：J-Link 001057777779，控制台 COM12（VCOM1）。
B / Reflector：J-Link 001057733221，控制台 COM10（VCOM1）。
两块芯片均识别为 nRF54L15 Rev2，开发板 PCA10156。
COM13 / COM11 是 VCOM0，不是本次固件控制台。
串口参数：115200、8N1、无硬件流控；脚本使用 pyserial。
板上目前保留无连接 Mode-2 实验固件，等待 UART 命令。

四、实验参数及异频实现
Main Mode=2，Sub Mode=Unused，Mode-0 Steps=3，A1/B1 单天线路径。
DRBG Nonce=0x1234；T_IP1=T_IP2=145 us；T_FCS=150 us；T_PM=40 us；T_SW=0。
Override Config=BIT(0)|BIT(5)，指定 Channel Array 和双方固定 CS_SYNC AA。
Channel Map Repetition=1，Max Number of Subevents=1，Subevent Interval=0。

A 的 Channel Array：40,41,42,43,...,59。
B 的 Channel Array：40,41,42,43+k,...,59+k。
Mode-0 使用公共前缀 40,41,42；非 Mode-0 独立从列表开头取用。
实际日志确认：每次先有 3 个同频 Mode-0，再有 20 个 Mode-2。
其中前 3 个 Mode-2 同频，后 17 个 Mode-2 的信道编号相差 k。
所有 Step 时序配置和天线配置相同；每个设备自身每个 Step 使用一个信道。

k=3 的原始日志示例（全流程 Step index 从 0 开始）：
A：STEP run=10 index=6 mode=2 channel=43 freq_mhz=2445 len=9
B：STEP run=10 index=6 mode=2 channel=46 freq_mhz=2448 len=9
双方：RESULT ... steps=23 proc=0 sub=0 proc_abort=0 sub_abort=0 abort_step=255
双方：SUMMARY ... mode0=3 mode2=20 empty=0

freq_mhz 是由上报的 channel 按 2402+channel 推算的标称值，未经射频仪器测量。
代码仅通过官方 bt_le_cs_start_test()/bt_le_cs_stop_test() 与结果回调执行实验。
实验应用不建立 ACL、不使用 GATT/RAS、不计算距离；未修改 SoftDevice Controller，
未直接操作 RADIO 寄存器。Host 的连接能力配置用于 CS API 依赖，不代表运行时建连。

五、重新编译（PowerShell）
& D:\cs-test-mode\scripts\build.ps1 -Target official-initiator
& D:\cs-test-mode\scripts\build.ps1 -Target official-reflector
& D:\cs-test-mode\scripts\build.ps1 -Target mode2-initiator
& D:\cs-test-mode\scripts\build.ps1 -Target mode2-reflector

四个目标均已编译成功。merged.hex 位于各自 build\<target> 下。
实验工程源代码共用；CS_ROLE=0 编译为 Initiator，CS_ROLE=1 编译为 Reflector。
CMake 使用 zephyr_get(CS_ROLE) 从 sysbuild 读取角色；构建日志打印实际角色。
当前角色通过两份固件区分，偏移 k 通过 UART 配置；尚未实现 UART 动态切换角色。

六、重新烧录实验固件
C:\nrfutil\nrfutil.exe device program --serial-number 001057777779 --firmware D:\cs-test-mode\build\mode2-initiator\merged.hex
C:\nrfutil\nrfutil.exe device program --serial-number 001057733221 --firmware D:\cs-test-mode\build\mode2-reflector\merged.hex
C:\nrfutil\nrfutil.exe device reset --serial-number 001057777779,001057733221

烧录会覆盖对应板卡当前程序。backups 中保留刷写前应用存储区 0x000000..0x17CFFF
的 HEX 备份；该备份不包含 UICR 等配置区，不称为整片备份。

七、手工执行
1. 关闭占用 COM12/COM10 的其他串口工具，复位后等待两端 READY。
2. 在 Reflector COM10 输入 run 3 并回车。
3. 随后在 Initiator COM12 输入 run 0 并回车。
4. 检查 RESULT / STEP / SUMMARY / READY；正常每端 23 个 Step。
其他偏移测试将 Reflector 的 run 参数改为 0、1、2；Initiator 保持 run 0。
单次测试最多等待结果 5 秒，再发 stop，并最多等待结束回调 2 秒。
当前仅接受 run 0 到 run 3。需要其他范围时修改命令校验和脚本，并检查合法信道。

八、自动执行
& D:\cs-test-mode\ncs\toolchains\b8b84efebd\opt\bin\python.exe -u D:\cs-test-mode\scripts\sweep.py
脚本先复位两端，等待 READY；先向 Reflector 发送命令，约 200 ms 后启动 Initiator。
每个 k 重复三次；原始日志写入 logs\sweep-k*-r*-<role>.log。
logs\sweep-results.json 包含每个 Step 的解析数据与 execution_pass。
验证条件包括完整状态、23 个非空结果、模式序列，以及配对 Step 的信道偏移。
脚本固定本次板卡序列号、COM12/COM10 和 D 盘路径；更换板卡需修改对应配置。
再次运行会覆盖同名 sweep 日志；本次日志另保存在交付压缩包中。

九、证据与范围
official-baseline-COM12.log / COM10.log：官方样例正常反复运行。
该官方例程仍使用 ACL/GATT 交换测距结果，用于确认官方基线。
sweep-k*-r*-initiator.log / reflector.log：独立无连接实验的原始 UART。
sweep-results.json、verified-summary.csv：结构化结果与复核表。
build-*.log：四份固件的构建记录。

测试仅覆盖当前 20 信道、单天线、单 subevent、两节点及 k=0..3 的配置，
每种偏移仅三次，不能据此推断所有配置和长时间运行都可行。
Procedure Complete、非空 Step 数据不代表 PCT 有效，也不证明接收信号来自对端。
未验证测距有效性、实际空中频率、精确 TX/RX 时序、长期稳定性和一对多调度。
尚未加入 PAwR，也未实现 UART 动态切换角色。后续可在该工程上继续扩展。
