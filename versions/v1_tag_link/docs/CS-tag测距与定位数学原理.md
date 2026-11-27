# CS tag 测距与定位数学原理

本文建立三节点移频测量模型，说明各物理量携带的信息，以及从原始 IQ 到路径长度、夹角、两段距离和位置的处理步骤。项目用途和操作流程见同目录文档。[CS-tag项目介绍](CS-tag项目介绍.md)

主推导采用互逆移频。A 在一个双向交换内使用频率 \(f_k\)，B 使用 \(g_k=f_k+\Delta\)，tag 正向提供 \(f_k\rightarrow g_k\) 的分量，反向提供 \(g_k\rightarrow f_k\) 的分量。tag 的边带、附加相位与实际空中信号需要结合硬件核对。

A、B 的位置及 B 的方向参考作为已知量。一轮完整扫频提供总路径 \(S\) 和 tag 来波方向，进而解出两段距离与位置。每次完整扫描包含多次逐频点的双向交换，以下下标 \(k\) 表示扫描内的频点。

## 1. 几何量和信号量

### 1.1 几何量

| 符号 | 单位 | 物理意义 | 获取方式 |
| --- | --- | --- | --- |
| \(D\) | m | A 到 B 的直接距离 | 由已知位置计算，或使用已标定基线 |
| \(a\) | m | A 到 tag 的距离 | 最终解算 |
| \(b\) | m | B 到 tag 的距离 | 最终解算 |
| \(S=a+b\) | m | A 经 tag 到 B 的总路径长度 | 移频双向组合相位的跨频变化 |
| \(\theta\) | rad | B 处的三角形内角 \(\angle AB\,\mathrm{tag}\) | 已知 BA 方向与本轮 tag 方向的夹角 |
| \(\mathbf u_A,\mathbf u_T\) | 无量纲 | 从 B 指向 A、tag 的单位向量 | \(\mathbf u_A\) 为已知参考，\(\mathbf u_T\) 由本轮阵列测量获得 |
| \(\mathbf r_A,\mathbf r_B,\mathbf r_T\) | m | A、B、tag 在指定坐标系内的位置向量 | A、B 位置已知，tag 位置由定位解算获得 |
| \(R_B\) | 无量纲 | 从 B 阵列坐标系到上述位置坐标系的旋转矩阵 | 已知阵列朝向 |

距离以 B 阵列选定的参考相位中心为基准。整个测量期间，A、B 和 tag 的位置视为不变。三角形满足

$$
|a-b|\leq D\leq a+b
$$

### 1.2 信号量

| 符号 | 单位 | 物理意义 |
| --- | --- | --- |
| \(c=299\,792\,458\) | m/s | 本文采用的传播速度 |
| \(k\) | 无量纲 | 频率样本索引 |
| \(f_k,g_k\) | Hz | A、B 在第 \(k\) 次双向交换使用的名义射频频率 |
| \(\Delta=g_k-f_k\) | Hz | 固定的有符号频率差 |
| \(\alpha_k,\beta_k\) | rad | A、B 在该次交换内的本振参考初相 |
| \(p_k,q_k\) | rad | B 接收正向信号、A 接收反向信号所得的相位 |
| \(z_{+,k},z_{-,k}\) | 依 IQ 标度 | 对应正、反方向的复数测量 \(I+jQ\) |
| \(\gamma_{+,k},\gamma_{-,k}\) | rad | 两方向的 tag、硬件与未补偿时序附加相位 |
| \(\Gamma_k\) | rad | 两方向附加相位之和 |
| \(H_k\) | rad | 双向组合相位，按模 \(2\pi\) 测量 |
| \(m\) | rad/Hz | 组合相位对频率的拟合斜率 |

所有相位公式先忽略噪声，测得的相位均按模 \(2\pi\) 理解。复数约定为 \(e^{j2\pi ft}\)，距离 \(d\) 的传播贡献为 \(-2\pi fd/c\)。导入实际 IQ/PCT 时，应先核对其符号、共轭和时间参考约定。

本振可以在每次跳频后产生新的随机初相。要求同一次双向交换内，A 的收发参考之间、B 的收发参考之间具有确定的相位关系，或者已经补偿相应变化。独立本振引入的相对相位和双向组合的作用，可参见标准距离估计模型。[1]

## 2. 由已知位置确定基线与参考方向

已知 A、B 的位置，可以计算

$$
D=\|\mathbf r_A-\mathbf r_B\|
$$

若 \(R_B\) 将 B 阵列坐标系中的向量转换到上述位置坐标系，且 \(D>0\)，则阵列坐标系中的 BA 方向为

$$
\mathbf u_A=R_B^\mathsf T
\frac{\mathbf r_A-\mathbf r_B}{D}
$$

这里的阵列朝向 \(R_B\) 需要已知，或通过预先标定直接给出 \(\mathbf u_A\)。后续 tag 方向也表达在同一阵列坐标系中。

### 2.1 可选的同频基线测量

正常同频 CS 可用于建立或核验 \(D\)。A、B 在相同频率 \(f_k\) 上直接交换信号，并提取直接路径。

将已补偿硬件与时序项后的正、反向相位记为 \(p_{0,k}\)、\(q_{0,k}\)，则

$$
p_{0,k}=\alpha_{0,k}-\beta_{0,k}
-\frac{2\pi f_kD}{c}
$$

$$
q_{0,k}=\beta_{0,k}-\alpha_{0,k}
-\frac{2\pi f_kD}{c}
$$

逐频点相加

$$
H_{0,k}=p_{0,k}+q_{0,k}
=-\frac{4\pi f_kD}{c}
$$

因此

$$
\boxed{D=-\frac{c}{4\pi}\frac{\mathrm dH_0}{\mathrm df}}
$$

每个频点内部先消除随机初相，再跨频处理。该测量可在建立基线时执行，单轮 tag 定位使用第 2 节给出的已知基线与方向参考。CS 提供的复数 PCT 和多频测量为这类计算提供输入。[1][2]

## 3. 单轮扫频中的互逆移频时序

第 \(k\) 个测量点使用以下安排。

| 阶段 | A | tag | B |
| --- | --- | --- | --- |
| 正向 | 在 \(f_k\) 发射 | 从 \(f_k\) 移到 \(g_k\) | 在 \(g_k\) 接收并记录 \(z_{+,k}\) |
| 反向 | 在 \(f_k\) 接收并记录 \(z_{-,k}\) | 从 \(g_k\) 移回 \(f_k\) | 在 \(g_k\) 发射 |

例如，\(\Delta=-1\,\mathrm{MHz}\) 时

$$
g_k=f_k-10^6\,\mathrm{Hz}
$$

正向降频 \(1\,\mathrm{MHz}\)，反向升频 \(1\,\mathrm{MHz}\)。

A 的相位参考记为 \(\alpha_k\)，B 的相位参考记为 \(\beta_k\)。时间演化、频偏和采样参考需在形成下面的测量相位时补偿。双向交换中的相位测量和天线切换时序应结合控制器配置处理。[2]

### 3.1 tag 同时提供上下移频分量的实现

“互逆”对应正反路径各自选中的频率转换。若 tag 用实数周期信号混频，上、下移频分量可以同时存在。

令 \(\Omega=|\Delta|>0\)，理想混频函数为

$$
M(t)=\cos(2\pi\Omega t+\psi)
=\frac12e^{j(2\pi\Omega t+\psi)}
+\frac12e^{-j(2\pi\Omega t+\psi)}
$$

输入频率 \(F\) 时，输出含有 \(F+\Omega\) 和 \(F-\Omega\) 两个分量。例如，取 \(\Delta=+\Omega\) 并令 \(g_k=f_k+\Omega\)，则

| 方向 | tag 输入 | 混频产生的两个频率 | 接收端选取 |
| --- | --- | --- | --- |
| A → tag → B | \(f_k\) | \(f_k+\Omega,\ f_k-\Omega\) | B 选取 \(g_k=f_k+\Omega\) |
| B → tag → A | \(g_k=f_k+\Omega\) | \(f_k+2\Omega,\ f_k\) | A 选取 \(f_k\) |

因此，同一个持续工作的双边带混频器可以提供正文需要的两条路径。每次接收由接收机调谐到的频率选择相应分量。边带的常幅度因子影响接收幅度，上下边带的 \(\pm\psi\) 以及采样时序影响包含在后文的附加相位中。

本段给出一种可行电路模型。若实际 tag 同时输出原频分量与单个移频分量，或使用其他边带组合，应先核对正向的 \(g_k\) 与反向的 \(f_k\) 是否都能产生，再使用正文的方程。

### 3.2 单轮数据提供的信息

在一轮扫频内，各频点依次完成正向和反向交换。A 在该频点的 TX/RX 都使用 \(f_k\)，B 都使用 \(g_k\)。

配对的双端复数测量提供组合相位，用于估计 \(S\)。B 在本轮采集的阵列数据提供 \(\mathbf u_T\)。结合已知的 \(D\) 和 \(\mathbf u_A\)，即可完成后续解算。

## 4. 正向传播相位的推导

为便于阅读，本节省略下标 \(k\)，令 \(g=f+\Delta\)。

A 发射

$$
s_A(t)=e^{j(2\pi ft+\alpha)}
$$

传播到 tag 的时间为 \(a/c\)，tag 输入为

$$
s_{\mathrm{in}}(t)
=e^{j[2\pi f(t-a/c)+\alpha]}
$$

用理想相干混频器表示 tag 的移频

$$
M_+(t)=e^{j(2\pi\Delta t+\psi_+)}
$$

tag 输出

$$
s_{\mathrm{out}}(t)
=e^{j[2\pi gt+\alpha+\psi_+-2\pi fa/c]}
$$

再传播 \(b/c\) 到 B

$$
s_B(t)
=e^{j[2\pi gt+\alpha+\psi_+
-2\pi(fa+gb)/c]}
$$

B 用相位为 \(2\pi gt+\beta\) 的参考进行测量，得到

$$
p=\alpha-\beta+\psi_+
-\frac{2\pi}{c}(fa+gb)
$$

将 tag 实际电路、接收链与时序补偿的剩余项统一写入 \(\gamma_+\)，恢复频点下标

$$
\boxed{
p_k=\alpha_k-\beta_k+\gamma_{+,k}
-\frac{2\pi}{c}(f_ka+g_kb)
}
$$

其中 \(f_ka\) 表示信号在 A–tag 段以 \(f_k\) 传播，\(g_kb\) 表示信号在 tag–B 段以 \(g_k\) 传播。

## 5. 反向传播相位与随机初相抵消

反向由 B 在 \(g_k\) 发射，先经过距离 \(b\)，tag 将频率移回 \(f_k\)，再经过距离 \(a\) 到 A。

依照同样的延时和混频推导

$$
\boxed{
q_k=\beta_k-\alpha_k+\gamma_{-,k}
-\frac{2\pi}{c}(g_kb+f_ka)
}
$$

将同一测量点的两个方向相加

$$
H_k=p_k+q_k
$$

定义

$$
\Gamma_k=\gamma_{+,k}+\gamma_{-,k}
$$

得到

$$
\boxed{
H_k=-\frac{4\pi}{c}(f_ka+g_kb)+\Gamma_k
}
$$

\(\alpha_k\)、\(\beta_k\) 已在本频点内消掉。下一个频点可以有完全不同的随机初相，仍按相同方式组合。

两个单向相位各自含有随机初相差，单独对 \(p_k\) 或 \(q_k\) 跨频拟合，通常无法提取距离。相减则得到

$$
p_k-q_k
=2(\alpha_k-\beta_k)
+\gamma_{+,k}-\gamma_{-,k}
$$

传播项在这里消失。本项目使用双向组合求 \(S\)，再结合角度解几何。

### 5.1 tag 附加相位如何处理

双向组合消除了端点的随机初相，\(\Gamma_k\) 仍需要处理。

若正、反向移频使用同一个相干振荡器和互逆混频，移频初相可以以相反符号进入两次测量。两次采样的时间参考、电路相位与转发延迟仍需一并解释，不能仅由“移频互逆”推定全部附加项为零。

允许用于下面斜率计算的条件为以下任一种。

- \(\Gamma_k\) 已逐频点标定并扣除。
- 经时序与电路校正后，\(\Gamma_k=\Gamma_0\)，在本次扫频内为常数。

常数相位只改变截距。随频率线性变化的附加相位会改变距离估计。若剩余项为

$$
\Gamma(f)=\Gamma_0-2\pi f\tau_\Sigma
$$

其中 \(\tau_\Sigma\) 是双向组合中的等效附加延迟，则估计值将包含

$$
\widehat S=S+\frac{c\tau_\Sigma}{2}
$$

所以校准时应覆盖硬件群延迟。以上均由本测量模型直接得到。

## 6. 从组合相位计算 S

固定移频量 \(\Delta\)，代入 \(g_k=f_k+\Delta\)

$$
H_k=-\frac{4\pi}{c}
\left[f_k(a+b)+\Delta b\right]+\Gamma_k
$$

校正后若附加项为常数，令截距为 \(\beta_H\)

$$
H_k=-\frac{4\pi S}{c}f_k+\beta_H
$$

其中

$$
\beta_H=-\frac{4\pi\Delta b}{c}+\Gamma_0
$$

所以

$$
\boxed{
S=-\frac{c}{4\pi}m
}
$$

斜率携带总路径 \(S\)。截距同时包含 \(\Delta b\)、附加常相位和相位分支，本文的解算使用阵列夹角提供另外一条几何约束。

### 6.1 从 IQ 形成组合相位

正向 IQ 在 B 记录，反向 IQ 在 A 记录

$$
z_{+,k}=I_{B,k}+jQ_{B,k},\qquad
z_{-,k}=I_{A,k}+jQ_{A,k}
$$

对质量合格且幅度有效的样本，归一化并相乘

$$
Z_k=
\frac{z_{+,k}}{|z_{+,k}|}
\frac{z_{-,k}}{|z_{-,k}|}
$$

$$
\arg Z_k=p_k+q_k\pmod{2\pi}
$$

若已知校准相位 \(\widehat\Gamma_k\)，使用

$$
Z'_k=Z_ke^{-j\widehat\Gamma_k}
$$

这里使用普通乘积。后文阵列方向估计使用阵元间的共轭乘积，两者由各自测量方程确定。

### 6.2 排序、解缠与拟合

1. 按会话、测量轮次、Step、实际频率和天线路径配对双端数据。
2. 剔除无效、低质量或幅度不足的样本。总路径测量固定使用 B 的参考相位中心，或先进行相位中心校正。
3. 仅对满足固定频差 \(g_k-f_k=\Delta\) 的样本组应用本节公式。
4. 将 \(Z'_k\) 按 \(f_k\) 递增排序，计算相位并解缠为 \(\widetilde H_k\)。
5. 拟合 \(\widetilde H_k=mf_k+\beta_H\)，然后换算为 \(S\)。

加权直线拟合可写为

$$
\bar f=\frac{\sum_kw_kf_k}{\sum_kw_k},\qquad
\bar H=\frac{\sum_kw_k\widetilde H_k}{\sum_kw_k}
$$

$$
m=
\frac{\sum_kw_k(f_k-\bar f)(\widetilde H_k-\bar H)}
{\sum_kw_k(f_k-\bar f)^2}
$$

权重 \(w_k\geq0\) 根据样本质量设定。频率单位为 Hz，斜率单位为 rad/Hz。

### 6.3 相位模糊与缺失信道

对等间隔频率，间隔为 \(h\) 时

$$
H_{k+1}-H_k=-\frac{4\pi hS}{c}
$$

在允许未知常截距的斜率模型中，总路径的模糊周期为

$$
S_{\mathrm{amb}}=\frac{c}{2h}
$$

\(h=1\,\mathrm{MHz}\) 时约为 \(149.90\,\mathrm m\)。仅依靠相邻相位差选取 \((-\pi,\pi]\) 的普通解缠，通常还要求

$$
S<\frac{c}{4h}\approx74.95\,\mathrm m
$$

若有缺失信道，应按实际相邻频率间隔检查解缠条件。更大的频率间隔可能使普通解缠失效。

也可以在已知实验距离范围内搜索

$$
\widehat S=
\underset{S\in\mathcal R}{\arg\max}
\left|
\sum_kw_kZ'_k
e^{j4\pi f_kS/c}
\right|
$$

其中 \(\mathcal R\) 是允许的总路径范围。绝对值消除了未知常相位，搜索仍需结合频率采样的模糊性选择正确候选。

## 7. B 的阵列怎样测出 A 和 tag 的方向

### 7.1 空间相位模型

设 B 的第 0 个阵元为参考，第 \(m\) 个阵元相对参考的位置为

$$
\mathbf d_m=\mathbf r_m-\mathbf r_0
$$

目标相对 B 的方向单位向量为 \(\mathbf u\)，接收频率为 \(f_r\)。在远场单径近似下，阵元距离满足

$$
L_m-L_0\approx-\mathbf d_m^\mathsf T\mathbf u
$$

因此，经通道校准后的接收信号为

$$
x_m=C
e^{j(2\pi f_r/c)\mathbf d_m^\mathsf T\mathbf u}
$$

共轭乘积给出

$$
\boxed{
\arg(x_mx_0^*)=
\frac{2\pi f_r}{c}\mathbf d_m^\mathsf T\mathbf u
\pmod{2\pi}
}
$$

共同复系数 \(C\) 在阵元相位差中抵消。利用已知阵列几何和多个阵元的测量，可以估计 \(\mathbf u\)。单天线发射、接收端通过阵列空间相位差估计 AoA 的原理见官方模型。[3]

以间距为 \(d_{\mathrm{ant}}\) 的双阵元线阵为例，若 \(\varphi\) 从阵列轴线计起

$$
\delta\phi=
\frac{2\pi d_{\mathrm{ant}}}{\lambda_r}\cos\varphi,\qquad
\lambda_r=\frac{c}{f_r}
$$

\(\varphi\) 是相对阵列轴的角度，三角形内角 \(\theta\) 则需要由两个目标方向计算。

### 7.2 已知参考方向与本轮测得的 tag 方向

\(\mathbf u_A\) 由第 2 节的已知位置和阵列朝向计算，或使用预先标定值。

本轮中，B 接收 tag 转发的信号，使用 \(f_r=g_k\) 求

$$
\mathbf u_T
$$

理想单径下，A 到 tag 的传播相位、tag 混频相位和 B 的共同接收初相，都包含在阵列公共项 \(C\) 中。阵列的空间相位变化由最后一段 tag 到 B 的传播决定。

若各阵元顺序采样，公共信号相位会随采样时间变化，需要校正频偏、切换时刻与通道相位。CS 对 tone 期间的天线切换和有效测量时段有相应定义。[2]

### 7.3 计算三角形内角

两个方向都表达在 B 的同一坐标系后

$$
\boxed{
\theta=\arccos\left(\mathbf u_A^\mathsf T\mathbf u_T\right)
}
$$

数值实现应将内积限幅到 \([-1,1]\)，避免浮点误差导致反余弦无定义。

阵列方向估计可能存在相位模糊、前后模糊或镜像候选。仅有线阵轴向投影时，通常还需要场景约束或更多阵列方向信息才能选择完整方向。三维位置输出需要足够的方位、俯仰信息。

## 8. 三角形解算

B 处内角为 \(\theta\)，它的两条邻边为 \(D\)、\(b\)，对边为 \(a\)。余弦定理为

$$
a^2=D^2+b^2-2Db\cos\theta
$$

使用 \(a=S-b\)

$$
(S-b)^2=D^2+b^2-2Db\cos\theta
$$

消去 \(b^2\) 并整理

$$
S^2-D^2=2b(S-D\cos\theta)
$$

因此

$$
\boxed{
b=\frac{S^2-D^2}{2(S-D\cos\theta)}
}
$$

$$
\boxed{a=S-b}
$$

数值计算也可以将分子写成 \((S-D)(S+D)\)。当 \(S>D>0\) 时，分母为正，该几何分支下得到唯一的正距离解。

### 8.1 距离与坐标之间的关系

将 B 阵列坐标系中的 tag 方向转换到位置坐标系，得到

$$
\boxed{\mathbf r_T=\mathbf r_B+bR_B\mathbf u_T}
$$

二维示例中，取

$$
B=(0,0),\qquad A=(D,0)
$$

若 tag 的有符号方向角相对 BA 为 \(\eta\)，则

$$
\mathbf r_T=(b\cos\eta,\ b\sin\eta)
$$

仅保存无符号内角 \(\theta\) 会保留关于 AB 的镜像候选。三维中，仅给定与 BA 的夹角会保留一组绕 BA 的方向候选。因此应保留阵列输出的实际方向。

### 8.2 解算检查与退化情况

解算前后检查

$$
S\geq D,\qquad a\geq0,\qquad b\geq0,\qquad
|a-b|\leq D\leq a+b
$$

噪声可能导致这些约束轻微违反，应结合测量不确定度标记结果，避免直接输出无效距离。

tag 位于 AB 线段内部时

$$
S=D,\qquad\theta=0
$$

上式分子、分母均为零，多个位置产生相同观测。接近该几何关系时，小的测距或测角误差会明显影响结果。

本模型还要求测距使用的路径与测角使用的来波对应同一个 tag 传播路径。多径叠加时，单一直线相位和单一方向假设可能失效。

## 9. 完整数值例子

构造真实几何

$$
B=(0,0),\qquad A=(4,0),\qquad
\mathrm{tag}=(4.625,\sqrt{3.609375})
$$

由此可得

$$
D=4\,\mathrm m,\qquad
a=2\,\mathrm m,\qquad b=5\,\mathrm m
$$

选择固定 \(\Delta=-1\,\mathrm{MHz}\)，校正附加相位后，本轮的组合相位满足

$$
H(f)=-\frac{4\pi}{c}
\left(7f-5\times10^6\right)
\pmod{2\pi}
$$

斜率为

$$
m=-\frac{4\pi\times7}{c}
$$

从而得到

$$
S=-\frac{c}{4\pi}m=7\,\mathrm m
$$

频率增加 \(1\,\mathrm{MHz}\) 时，组合相位变化约为 \(-16.81^\circ\)。

BA 参考方向已知，B 阵列测得 tag 方向

$$
\mathbf u_A=(1,0),\qquad
\mathbf u_T=\left(0.925,\frac{\sqrt{3.609375}}{5}\right)
$$

因此

$$
\cos\theta=0.925,\qquad
\theta\approx22.33^\circ
$$

代入几何公式

$$
b=\frac{49-16}{2(7-4\times0.925)}
=5\,\mathrm m
$$

$$
a=7-5=2\,\mathrm m
$$

本例取 B 阵列坐标轴与位置坐标轴一致，最后 \(\mathbf r_T=b\mathbf u_T\)，恢复构造的位置。该例验证理想模型的计算关系。

## 10. 实际数据的处理顺序

| 阶段 | 输入 | 处理 | 输出 |
| --- | --- | --- | --- |
| 已知基线 | A、B 的位置或已标定基线 | 计算或读取距离 | \(D\) |
| 已知 A 方向 | A、B 的位置与 B 阵列朝向，或已标定方向 | 转换到 B 阵列坐标系 | \(\mathbf u_A\) |
| tag 路径 | 本轮各频点的双端 IQ | 按 Step 和频率配对、双向相乘、校正、解缠拟合 | \(S\) |
| tag 方向 | 本轮 B 接收移频信号的阵列 IQ | 使用实际接收波长、空间相位差估计 | \(\mathbf u_T\) |
| 三角形内角 | 两个单位方向向量 | 内积、限幅、反余弦 | \(\theta\) |
| 两段距离 | \(D,S,\theta\) | 三角形解算与有效性检查 | \(a,b\) |
| 位置 | \(b,\mathbf u_T,\mathbf r_B,R_B\) | 坐标变换 | \(\mathbf r_T\) |

应保留采集会话、轮次、Step、双方实际频率、天线路径、采样时刻、IQ/PCT、质量与校准版本。报告结果时同时保留有效频点数、频率跨度、相位拟合残差和方向候选信息。

使用固定 \(\Delta\) 的移频模型时，参与同一条直线拟合的样本应满足相同的频差。具体同步与采集配置需要根据硬件实现解释。

## 附录 A. 两个方向都同向移频时的条件

如果实际方案要求 tag 在正反两个方向都从 \(f_k\) 移到 \(g_k=f_k+\Delta\)，则需要补充接收相位参考的定义。

### A.1 两端使用相干的偏频接收参考

假设 A、B 发射均为 \(f_k\)，接收 \(g_k\) 时仍保留与各自发射参考相干的关系，并已补偿数字频移和采样时刻。

例如，可以用 \(f_k\) 的本振接收偏移 \(\Delta\) 的基带分量。这要求接收带宽和数字处理支持，需以实际硬件验证。

在此条件下

$$
p_k=\alpha_k-\beta_k+\gamma_{+,k}
-\frac{2\pi}{c}(f_ka+g_kb)
$$

$$
q_k=\beta_k-\alpha_k+\gamma_{-,k}
-\frac{2\pi}{c}(f_kb+g_ka)
$$

相加后

$$
H_k=-\frac{2\pi}{c}(2f_k+\Delta)S+\Gamma_k
$$

固定 \(\Delta\)，校准附加项后仍有

$$
\boxed{S=-\frac{c}{4\pi}\frac{\mathrm dH}{\mathrm df}}
$$

因此，同向移频在上述相干接收条件下也可以提供总路径。

### A.2 接收端在新频率上产生独立随机初相

如果 A、B 从 \(f_k\) 切到 \(g_k\) 后分别产生无关的新初相，则正反测量中的本振项为

$$
p_k\supset\alpha(f_k)-\beta(g_k)
$$

$$
q_k\supset\beta(f_k)-\alpha(g_k)
$$

相加仍有

$$
\alpha(f_k)+\beta(f_k)
-\alpha(g_k)-\beta(g_k)
$$

这个未知项妨碍上述跨频斜率计算。需要额外相位参考或改变收发时序。

本附录与正文的区别在于设备的收发频率及本振参考关系。应根据实际时序选择对应测量方程。

## 参考资料与推导范围

标准 PBR、复数 PCT 和阵列空间相位差采用以下官方资料中的基本模型。本文的移频 tag 方程、总路径提取及三角形解算是在已列出条件下的推导。

[1] Bluetooth Core Specification 6.0，Vol 1 Part A §9.2，Distance estimation based on phase and amplitude information。

```text
https://www.bluetooth.com/wp-content/uploads/Files/Specification/HTML/Core-60/out/en/architecture%2C-change-history%2C-and-conventions/architecture.html
```

[2] Bluetooth Core Specification 6.0，Vol 6 Part H，Channel Sounding，尤其是相位测量、PCT 和 §4.7 天线切换。

```text
https://www.bluetooth.com/wp-content/uploads/Files/Specification/HTML/Core-60/out/en/low-energy-controller/channel-sounding.html
```

[3] Bluetooth Core Specification 6.0，Vol 1 Part A §8.1，Angle of arrival method。链接与 [1] 相同。
