# CS-tag Nordic

基于 Nordic nRF54L15 DK 和 nRF Connect SDK v3.1.0 的 Bluetooth Channel Sounding 移频 tag 实验项目。

| 目录 | 内容 |
| --- | --- |
| [`full`](full/README.md) | 异频 CS Test 基线、构建工具和历史实测记录 |
| [`V1`](versions/v1/README.md) | 固定 +1 MHz 单天线双向链路采集 |
| [`V1-mod`](versions/v1-mod/README.md) | Mode‑0 与 Mode‑2 每一步均为 B 比 A 高 3 MHz |
| [`V1-rf-switch`](versions/v1-rf-switch/README.md) | 外置射频开关、硬件接线和切换时序实验 |
| [`V2`](versions/v2_array_capture/README.md) | A1_B2 双阵元采集、参考路径配对和回放 |
| [`V3`](versions/v3_tag_localization/) | 本地开发中的定位工程 |

设计资料见 [`full/docs`](full/docs/)，包括项目介绍、测距与定位数学原理及分版本开发方案。各版本的 README 或验证记录说明了对应的构建步骤和验收状态。SDK 与工具链由本机单独安装。
