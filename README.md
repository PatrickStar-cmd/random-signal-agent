<div align="center">

**简体中文**　[English](README.en.md)

[![谛听  Random Signal Agent  鲸鱼与 QPSK 星座](docs/images/diting-banner.png)](https://patrickstar-cmd.github.io/random-signal-agent/)

[![Release](https://img.shields.io/github/v/release/PatrickStar-cmd/random-signal-agent?style=flat-square)](https://github.com/PatrickStar-cmd/random-signal-agent/releases/latest)
[![Python 3.12–3.14](https://img.shields.io/badge/Python-3.12%E2%80%933.14-3776AB?style=flat-square&logo=python&logoColor=white)](RELEASE.md)
[![Deployment checks](https://github.com/PatrickStar-cmd/random-signal-agent/actions/workflows/validate-deployment.yml/badge.svg?branch=main)](https://github.com/PatrickStar-cmd/random-signal-agent/actions/workflows/validate-deployment.yml)
[![MIT License](https://img.shields.io/badge/License-MIT-22C55E?style=flat-square)](LICENSE)

</div>

# 谛听  随机信号分析与通信原理实验室

**用一句话生成带噪信号，拖动积木搭建收发链路，跟着鲸鱼找到出错的那一位。**

谛听面向电子科技大学（UESTC）随机信号与通信原理课程。你可以从一段实测数据开始，也可以从空白画布开始。保存实验参数和随机种子，方便同学复跑、教师演示和课后写报告。

[🌊 界面预览](https://patrickstar-cmd.github.io/random-signal-agent/)　[📦 下载 v0.7.1](https://github.com/PatrickStar-cmd/random-signal-agent/releases/download/v0.7.1/random-signal-agent-v0.7.1-deploy.zip)　[🚀 快速开始](#zh-quick-start)　[🧪 实验样例](https://github.com/PatrickStar-cmd/random-signal-agent/releases/download/v0.7.1/random-signal-agent-v0.7.1-lab-examples.zip)　[📖 实验指南](工程文件/代码/docs/communications-lab.md)　[更新日志](CHANGELOG.md)

[**254** 个积木](#zh-communications)　[**165** 个预设](#zh-experiments)　[**22** 台虚拟仪器](#zh-instruments)　[**12** 门实验课程](工程文件/代码/docs/communications-v0412.md#-12-个完整课程)　[**43** 个开发板预设](#zh-boards)

<a id="zh-interface"></a>

![用 2 dB 的 QPSK 链路追踪第 5 个信息位，查看鲸鱼探针、星座与判决采样](docs/images/communications-v062-trace.png)

**从第 5 位开始**　上图中，发送端发出 1，信宿收到 0。用[同一份工程](#zh-bit)复跑，看看差错最先出现在哪一级。

**🔬 v0.7.1 仿真与实物联合验证**  两次实验都是零误码，差异从哪里开始？用同一帧采样检查 QPSK 判决与 Hamming 纠错，复跑 C++ 和 MicroPython，再把前端模型带回 Scratch。 [联合验证实验](工程文件/代码/docs/joint-v071.md)

**🌊 v0.7.0 实测信号分析与水声通信实验室**  导入功放输入和输出，用独立数据检验模型，再把它放回 Scratch。用滚动预测比较 AR 阶数，分窗读取长录波，或在综合实验 04 用马里亚纳海沟实测信道回放 BPSK。 [操作手册和公开数据](工程文件/代码/docs/measurements-v070.md)

**🧭 v0.6.6 综合实验与实验室体验完善**  在海图上选择「02 信源编码与数字基带」，给海上浮标搭建收发链路。对比 QPSK 和 BPSK 的误码与吞吐率，沿联合仪器的游标追到出错的那一位。[六套综合设计与操作手册](工程文件/代码/docs/capstone-v066.md)

[![实验中心](docs/images/capstone-v066-center.png)](工程文件/代码/docs/capstone-v066.md)

**🐳 v0.6.5 实验知识库与智能研究助手**  在「知识库」搜索 `QPSK 误码率低于 1%`，从课件页和实验测点追溯证据。通过 [161 个知识节点和 12 个研究专题](工程文件/代码/docs/knowledge-v065.md)，把一个问题变成可重复测量、独立复验和分享的积木实验。

**🐙 v0.6.4 通信故障盲测与教学实训**  从「通信实验室 → 实训」领取[12 个排查任务](工程文件/代码/docs/communications-v064.md)。读眼图、标记异常帧，拖入均衡积木，在同一段采样上比较修复前后的星座。教师可以生成变式题包、复验和批量评阅。

**🧭 v0.6.3 智能通信分析与自主接收实验室**  打开「通信实验室 → 探究」，从 [12 个综合实验](工程文件/代码/docs/communications-v063.md) 开始。追查第 18 位误纠、测量双径信道、绘制可靠工作区域，或将一段 I/Q 采样恢复成可编辑的 Scratch 接收链。

<a id="zh-quick-start"></a><a id="从零复现"></a>
## 🚀 快速开始

解压[部署包](https://github.com/PatrickStar-cmd/random-signal-agent/releases/download/v0.7.1/random-signal-agent-v0.7.1-deploy.zip)，或用 `git clone https://github.com/PatrickStar-cmd/random-signal-agent.git` 获取源码。在项目的 `工程文件/代码` 目录打开终端。选择 Python 3.12 至 3.14 或 Docker Compose 启动。

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-repro.txt
.\.venv\Scripts\python.exe server.py --host 127.0.0.1 --port 8000
```

<details><summary><strong>Linux 与 macOS</strong></summary>

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-repro.txt
.venv/bin/python server.py --host 127.0.0.1 --port 8000
```

</details>

<details><summary><strong>Docker Compose</strong></summary>

首次部署时复制配置模板。PowerShell 用户可用 `Copy-Item .env.example .env` 完成第一步。

```bash
cp .env.example .env
docker compose up -d --build --wait --wait-timeout 120
```

用 `docker compose logs --tail 100` 查看日志，`docker compose down` 停止服务。[完整部署说明](工程文件/代码/DEPLOY.md)

</details>

启动后打开 [信号工作区](http://127.0.0.1:8000/) 或 [通信实验室](http://127.0.0.1:8000/#communicationsPanel)。仿真、分析和实验助手的本地规划都可直接使用。[模型接入](#zh-configuration)为可选项。

<a id="zh-features"></a><a id="zh-first-experiment"></a>
## 🌊 01  随机信号分析

在「信号工作区」选择「命令式交互」，依次发送下面两条指令。先从频谱上找到主峰，再放大时域波形，查看滤波前后的差别。

> 采集一段 8 秒、采样率 200Hz、主频 8Hz 的正弦信号加高斯噪声，随机种子 42

> 使用滑动平均预处理并分析时域和频域特征

![含噪正弦信号经过鲁棒滑动平均，左侧为实验对话，中间为波形与频谱，右侧为分析工具](docs/images/diting-signal.png)

- **换一段信号**　从 CSV、TXT 选择时间列与信号列，或用麦克风录制音频。用统计量、FFT、相关函数、Welch 功率谱和 AR 模型观察信号。
- **比较滤波方法**　Agent 模式可比较鲁棒滑动平均、中值、指数平滑、FFT 低通、混合增强与卡尔曼滤波。切换抑噪、波形保真或瞬态保留目标，查看评分分项。
- **找出异常**　在「诊断实验室」载入故障演示，沿 STFT 时频图定位异常区间，先做盲测，再揭晓并验证处理效果。
- **保留结果**　保存快照，叠加 2 至 4 组波形和频谱，导出 HTML 对比报告、[信号分析 PDF](docs/report-example.pdf) 或可重新导入的实验 ZIP。

<a id="zh-communications"></a>
## 🧩 02  Scratch 式积木编程

从工坊拖入「随机比特」，依次添加 QPSK 调制、高斯白噪声和 QPSK 解调。将发送端 Es/N₀ 设为 4 dB，点 **🔨 Build** 检查连接，再点 **▶ Run**。选中信道，鲸鱼探针就会显示带噪星座。

![从空白海底画布拖入信源，拼接 QPSK 链路，修改参数后构建运行并观察星座](docs/images/diting-build.gif)

**信源 → 发转换器 → 调制器 → 信道 → 解调器 → 收转换器 → 信宿**

| 工坊 | 数量 | 可以搭建的处理环节 |
| --- | ---: | --- |
| 🎲 信源 | 12 | 随机比特、PN 序列、文本、音频、灰度图像、文件、I/Q 录波 |
| 🔀 发转换器 | 53 | PCM、Huffman、线路码、纠错编码、交织、分包、扩频、预编码 |
| 📡 调制器 | 26 | AM、DSB-SC、SSB、VSB、FM、PM、PAM、PSK、QAM、OFDM |
| 🌊 信道 | 42 | 衰减、加性白噪声、码间干扰、频偏、时钟漂移、衰落、多径、目标回波 |
| 🎛️ 解调器 | 49 | 匹配滤波、同步、载波恢复、导频估计、均衡、软硬判决、录波自主接收 |
| 🔄 收转换器 | 72 | 解交织、译码、信源恢复、分集合并、MIMO 检测、测距测速 |

画布自带一个固定信宿。拖动 1 至 4 号探针并排观察各级输出，点起始积木的旗帜或按 `Ctrl+Enter` 可以一次完成构建与运行。

<details><summary>展开全部 254 个积木名称</summary>

在工坊按名称或缩写搜索。双击积木查看完整设置。[参数与取值](工程文件/代码/docs/communications-lab.md#积木与参数)

**信源 (12)**　随机比特，自定义比特，文本信源，正弦信号，方波信号，高斯随机信号，PN / m 序列，音频信源，灰度图像信源，文件信源，离散概率信源，I/Q 录波信源

**发转换器 (53)**　PCM 编码，重复码编码，Hamming (7,4) 编码，卷积码编码，块交织，单极性 NRZ 编码，双极性 NRZ 编码，单极性 RZ 编码，双极性 RZ 编码，差分 NRZI 编码，AMI 编码，Manchester 双相 编码，Miller 编码，CMI 编码，HDB3 / HDBn 编码，CRC 编码，同步扰码 编码，压扩 PCM 编码，DPCM 编码，增量调制 编码，LDPC (128,64) 编码，卷积码打孔，根升余弦成形，GPIO 按键触发，Huffman 编码，BCH (15,7) 编码，Reed–Solomon (255,223) 编码，IMA ADPCM 编码，数据分包，MIMO 周期正交导频，2×2 MIMO-OFDM 组帧，OFDMA 多用户资源调度，FHSS 跳频发射，均匀线阵训练帧，MRT 发射波束成形，SVD 双流预编码，DFT 扩展，SC-FDMA 子载波映射与 IFFT，功放回环训练采集，DPD 逆模型系数估计，数字预失真器，记忆多项式功放，辨识模型，OFDM 突发同步前导，MLSE 公共训练帧，自描述物理帧与连续分包，OFDM 通感组帧，DSSS 直接序列扩频，SIMO 分集训练帧，Alamouti 2×1 编码，2×2 MIMO 空间复用，Polar 编码，Turbo 并行级联编码

**调制器 (26)**　BPSK 调制，QPSK 调制，16-QAM 调制，AM 模拟调制，DSB-SC 模拟调制，SSB 模拟调制，VSB 模拟调制，FM 模拟调制，PM 模拟调制，基带波形形成，多电平 PAM，OOK / 2ASK 调制，2FSK 调制，DBPSK 调制，DQPSK 调制，MSK 调制，GMSK 调制，复基带 RRC 成形，公共前导组帧，周期导频插入，OFDM / IFFT / 循环前缀，8PSK 调制，64QAM 调制，256QAM 调制，功放非线性，OFDM 削峰与滤波

**信道 (42)**　理想信道，UART 实物回环，板间 UART，高斯白噪声，模拟白噪声，信道衰减，相位偏移，符号丢失，基带白噪声，带限低通信道，带限 AWGN 信道，带通信道，交流耦合信道，ISI 抽头信道，定时偏移信道，采样时钟漂移，载波频偏，载波相位噪声，未知帧延迟，复波形白噪声，复基带多径，Rayleigh 衰落，Rician 衰落，独立路径时变多径，Markov 突发噪声，I/Q 幅相不平衡，直流偏置，ADC 量化与饱和，窄带单音干扰，PWM 输出与 ADC 采集，移动与空间相关 MIMO，频率选择性 MIMO 多径，OFDMA 独立用户信道，阵列角度多径信道，定向空间干扰，突发延迟与采样频偏，3GPP TDL-A / B / C，连续流间隔、噪声与截断，单目标延迟与多普勒，多目标延迟与多普勒，码片延迟与多径，多天线衰落与噪声

**解调器 (49)**　BPSK 解调，QPSK 解调，16-QAM 解调，AM 模拟解调，DSB-SC 模拟解调，SSB 模拟解调，VSB 模拟解调，FM 模拟解调，PM 模拟解调，基带抽样判决，多电平 PAM 接收，BPSK 软解调，QPSK 软解调，QAM16 软解调，OOK / 2ASK 解调，2FSK 解调，DBPSK 解调，DQPSK 解调，MSK 解调，GMSK 解调，复基带匹配滤波，复基带符号同步，相关帧同步，粗频偏估计，Costas / PLL 载波恢复，复基带自适应均衡，CMA 盲均衡，LS 导频信道估计，OFDM / FFT / 频域均衡，完整复基带接收器，AGC 自动增益控制，接收噪声方差估计，通用有理重采样，T/2 分数间隔均衡，OFDM 频偏估计与补偿，OFDM 导频跟踪接收，8PSK 硬解调，8PSK 软解调，64QAM 硬解调，64QAM 软解调，256QAM 硬解调，256QAM 软解调，I/Q 训练校正，直流消除，复基带陷波，录波选频与载波补偿，录波定时与符号恢复，录波盲均衡与判决反馈，模拟录波解调

**收转换器 (72)**　重复码译码，Hamming (7,4) 译码，指定位置翻转比特，Viterbi 译码，解交织，PCM 译码，单极性 NRZ 译码，双极性 NRZ 译码，单极性 RZ 译码，双极性 RZ 译码，差分 NRZI 译码，AMI 译码，Manchester 双相 译码，Miller 译码，CMI 译码，HDB3 / HDBn 译码，CRC 译码，同步扰码 译码，压扩 PCM 译码，DPCM 译码，增量调制 译码，LDPC 软译码，软判决 Viterbi，软信息解打孔，板端自动帧同步，采样时钟校正，直流偏置消除，板端自动增益，I/Q 失衡补偿，FIR 低通滤波，接收匹配滤波，板端符号同步，板端载波恢复，板端自适应均衡，GPIO 结果指示灯，随机与突发误码，Huffman 译码，BCH (15,7) 译码，Reed–Solomon (255,223) 译码，IMA ADPCM 译码，数据重组，2×2 MIMO ZF-SIC，2×2 MIMO MMSE-SIC，MIMO 导频跟踪检测，MIMO-OFDM 矩阵估计检测，OFDMA 分用户恢复，跳频码与帧同步，FHSS 解跳与积分，LMMSE 信道估计检测，Kalman 复信道跟踪，MIMO 软输出检测，常规波束合并，MVDR 自适应零陷，预编码双流接收，SC-FDMA FFT 均衡与解映射，IDFT 解扩，突发捕获与采样时钟恢复，MLSE 序列均衡，MUSIC 到达角估计，MUSIC 引导 MVDR，连续物理帧捕获与业务重组，OFDM 通信与测距测速，扩频码相位捕获，DSSS 相关解扩，RAKE 多径合并，选择合并 SC，最大比合并 MRC，Alamouti 合并，2×2 MIMO ZF 检测，2×2 MIMO MMSE 检测，Polar SC / CRC-SCL 译码，Turbo BCJR 迭代译码

</details>

<a id="zh-experiments"></a>
## 🔬 03  先进通信实验

打开「实验库」，从 165 个预设中选择起点。每次改一个参数，观察同一段数据在两种设置下的差别。

| 想验证的问题 | 建议操作 |
| --- | --- |
| 眼图为什么会闭合？ | 改变[基带信道](工程文件/代码/docs/baseband-coding.md)的带宽和码间干扰，比较成形、匹配滤波与抽样位置。 |
| 两个接收机谁恢复得更好？ | 让 [NLMS 与 DFE](工程文件/代码/docs/communications-v0411.md) 共用发送端和信道，比较收敛过程。可接入 Gardner 同步、LMS、RLS 或 MLSE。 |
| 编码要付出多少速率代价？ | 对照 Hamming、BCH、卷积码、LDPC、Polar 与 Turbo，联合查看误码率和有效吞吐率。 |
| 多载波如何抵抗多径？ | 改变 OFDM 循环前缀和导频间隔，检查[子载波误差和资源栅格](工程文件/代码/docs/communications-v045.md)。 |
| 多天线如何分离数据流？ | 比较[空间复用与分集](工程文件/代码/docs/communications-v048-wireless.md)、MIMO-OFDM 和阵列处理，观察 MUSIC 测角与 MVDR 零陷。 |
| 丢帧后怎样恢复？ | 在[闭环链路](工程文件/代码/docs/communications-v048-closedloop.md)中改变丢包与反馈条件，对照 ARQ、HARQ 和自适应调制编码。 |
| 通信波形还能测量什么？ | 从[通感实验](工程文件/代码/docs/communications-v0411.md)的距离与多普勒图读取回波，用二维 CA-CFAR 定位多个目标。 |

[按主题查找更多实验](工程文件/代码/docs/communications-lab.md#按实验主题查找指南)　[课程与工程交付](工程文件/代码/docs/communications-v0412.md)　[单步调试与断点](工程文件/代码/docs/communications-v049-experiments.md)

## 🐳 04  谛听实验助手

打开「实验助手」，选择「本地规划」。试着发送下面这条指令，核对积木顺序和参数，再点「应用并运行」。

> 搭建一个采用 Hamming 编码和 QPSK 调制的通信系统，经过高斯白噪声信道，信噪比设置为 2 dB。

![助手收到中文指令，生成七块积木的预览，应用运行后显示误码率与星座](docs/images/diting-assistant.gif)

继续发送 **追踪误码** 查看出错的信息位，或发送 **验证故障原因**，固定信源检查噪声影响。导入[样例包](https://github.com/PatrickStar-cmd/random-signal-agent/releases/download/v0.7.1/random-signal-agent-v0.7.1-lab-examples.zip)中的 `projects/05-phase-noise.json` 还可以对照相移和噪声的组合影响。每项调整都能对照误码、吞吐率、帧时长和数组开销。

在「优化」页选择参数范围、约束和目标。可以收藏 Pareto 候选，用共同种子比较两套工程，再用独立种子复验。

<a id="zh-instruments"></a>
## 📟 05  四通道虚拟仪器

将接收信号接入 A，发送参考接入 B。下图使用 4096 Hz 采样率和 1024 个采样点，同时观察 16-QAM 的波形、功率谱、星座、眼图、时频图和噪声分布。

![四通道仪器台显示 16-QAM 的六种同步测量视图](docs/images/diting-instruments.png)

| 任务 | 仪器 |
| --- | --- |
| 生成与采集 | 信号发生器、数字示波器、逻辑分析仪 |
| 观察频率与时间 | 频谱分析仪、时频分析仪、相关分析仪、滤波器分析仪 |
| 检查接收质量 | 星座分析仪、眼图分析仪、调制分析仪、误码率测试仪 |
| 定位链路损伤 | 信道分析仪、同步分析仪、噪声分析仪 |
| 测量矢量和信道 | 矢量信号分析仪、网络分析仪、信道探测仪、相位噪声分析仪 |
| 检查时序与线性度 | 抖动分析仪、失真分析仪、频率计、协议分析仪 |

按电平边沿、判决差错或同步失锁触发，拖动双游标测量间隔。冻结采样后可切换仪器，或将当前窗口记入手册。[仪器操作示例](工程文件/代码/docs/communications-v063-instruments.md)

<a id="zh-boards"></a>
## 🔌 06  开发板与实物通信

实验库的 165 个预设中有 **43 个开发板示例**。工作台支持 49 类板端积木，含信宿。选择板型和语言，点击积木定位生成的源码，先检查电脑参考，再按接线图部署和回读。

![Pico 的 32 位 PRBS9 信源、BPSK 与 PWM 输出和 ADC 采集，右侧为电脑参考波形](docs/images/diting-board.png)

| 开发板 | 生成语言 | 实验方式 |
| --- | --- | --- |
| Raspberry Pi Pico | C++、MicroPython | 单板、UART 回环、双板 UART、PWM 与 ADC、外接透传模块 |
| Pico W、ESP32-S3 | C++、MicroPython | 上述实验，以及 Wi-Fi UDP、BLE |
| STM32 Nucleo F446RE、Arduino Nano ESP32 | C++ | 单板、双板 UART、外接透传模块 |

v0.7.1 已验证 43 个示例的源码生成、构建与桌面运行。另完成五种板型的 C++ 固件构建和三种板型的 MicroPython 字节码编译。真板烧录、接线与采集待实测。

[逐位回读](工程文件/代码/docs/communications-v051.md)　[双板连续传输](工程文件/代码/docs/communications-v053.md)　[波形收发](工程文件/代码/docs/communications-v055.md)　[独立运行与工作台](工程文件/代码/docs/communications-v056.md)

## 📖 07  实验手册与报告

把 **2 dB** 和 **10 dB** 两次运行记入手册。勾选两页后，对照星座和 BER，在可疑的判决点上画圈或加箭头。双击图表可以回到当时的工程与观测位置。

![实验手册双页对照，左页为圈选的星座点，右页为故障对照与调整代价](docs/images/communications-v062-notebook.png)

- **复验**　从配对实验的直方图、箱线图和累计分布选出最差帧，按原种子复跑。
- **成稿**　勾选 1 至 12 份记录，向谛听询问实验结论。点击回答中的图号回看原始记录。
- **导出**　按需编辑目的、原理、系统、参数、过程、结果、误差分析和结论，导出 PDF、Word、Markdown 或 HTML。

<a id="zh-results"></a>
## 🧪 08  三个可复现实验

### 用 7 点窗口能提高多少信噪比？

[混合噪声实验](docs/README.md)使用主频 8 Hz 的随机过程，采样率 200 Hz，时长 8 秒，种子 42。7 点鲁棒滑动平均将 SNR 从 **2.859 dB 提高到 4.781 dB**，提升 1.922 dB。在代码目录运行 `.\.venv\Scripts\python.exe scripts/build_showcase.py` 重建实验数据与预览页。Linux 和 macOS 使用 `.venv/bin/python scripts/build_showcase.py`。

![前一秒的混合噪声观测值、干净参考与七点鲁棒滑动平均结果](docs/images/diting-denoising.svg)

[原始采样](docs/data/sample.csv)　[干净参考与处理结果](docs/data/reference.csv)　[分析数据](docs/data/result.json)　[实验配置](工程文件/代码/config/showcase.json)

<a id="zh-bit"></a>
### 512 位里，哪一位先出错？

解压[实验样例](https://github.com/PatrickStar-cmd/random-signal-agent/releases/download/v0.7.1/random-signal-agent-v0.7.1-lab-examples.zip)，在「工程」中导入 `projects/02-low-snr.json`。点击 **Build → Run → 追踪**。本例种子为 42，发送端 Es/N₀ 为 2 dB，QPSK 调制器直接连接高斯白噪声信道。

![鲸鱼跟随第 5 个信息位，从信源逐级走到信宿，再回到 QPSK 解调器检查判决](docs/images/diting-trace.gif)

512 个信息位经 Hamming (7,4) 编码得到 896 个码位，映射到 448 个 QPSK 符号。解调后有 **87 个码位**出错，译码后有 **29 个信息位**出错。第一个误码是第 5 位，对应第 5 个 QPSK 符号的第 2 位。逐级记录见样例包内的 `analysis/03-bit-trace.json`。

### 达到相同误码率，编码能节省多少能量？

导入 `projects/04-uncoded-qpsk.json`，在「自适应实验」选择「工程 A 计算编码增益」。选择 Eb/N₀，扫描 0 至 10 dB，目标 BER 为 0.01，种子 42。总预算 120 次，其中 10 次用于独立复验，其余参数沿用默认值。逐点数据见 `analysis/02-adaptive.json`。

| 编码方案 | 达到目标的 Eb/N₀ 门限 | 相对未编码的估计增益 |
| --- | ---: | ---: |
| 未编码 | 4.75 dB | 基准 |
| Hamming (7,4) | 4.16 dB | 0.59 dB |
| 卷积码 | 3.63 dB | 1.12 dB |

[查看仿真曲线](工程文件/代码/docs/v062-adaptive.png)　[配对统计与复验步骤](工程文件/代码/docs/communications-v062.md)　[下载工程与逐点数据](https://github.com/PatrickStar-cmd/random-signal-agent/releases/download/v0.7.1/random-signal-agent-v0.7.1-lab-examples.zip)

<a id="zh-workflow"></a>
## 🏗️ 项目架构

```mermaid
flowchart TD
    UI["谛听 Web 工作区"] --> API["FastAPI 服务"]
    API --> S["信号分析与滤波"]
    API --> C["积木构建与链路仿真"]
    C --> I["探针与虚拟仪器"]
    C --> B["板端代码生成与回读"]
    S --> R["实验快照与分析报告"]
    I --> N["观测档案与实验手册"]
    B --> N
```

<a id="zh-configuration"></a><a id="zh-troubleshooting"></a>

<details><summary><strong>配置模型、导入数据与常见问题</strong></summary>

- **模型**　在「模型与设置」选择服务与模型并点「测试并应用」。默认使用本地工具。勾选「记住配置」后，密钥会以明文保存在 `data/model-settings.sqlite3`。[配置说明](工程文件/代码/docs/model-api-setup.md)
- **数据**　用 UTF-8 CSV 或 TXT 导入观测值。以干净参考信号为基准计算 SNR，可用[配套数据](docs/data/reference.csv)核对。录音请在 localhost 或 HTTPS 页面授权麦克风。
- **端口**　遇到端口占用，可改用 `--port 8001` 并打开 [8001 端口](http://127.0.0.1:8001/)。在线预览提供已保存的结果与截图，交互实验请启动本地服务。

</details>

<a id="zh-documentation"></a>
## 📚 文档与版本演进

[开发者入口](工程文件/代码/README.md)　[配置与日志](工程文件/代码/docs/exec.md)　[算法原理](工程文件/代码/docs/principle.md)　[功能验收](工程文件/代码/docs/review.md)　[安装与升级](RELEASE.md)

从 [v0.4 的积木拼接](工程文件/代码/docs/communications-v0412.md)，到 [v0.5 的板端通信](工程文件/代码/docs/communications-v056.md)，再到 [v0.6 的智能实验与自主接收](工程文件/代码/docs/communications-v063.md)。[完整更新日志](CHANGELOG.md)记录各版本的功能与迁移说明。

<a id="zh-contributing"></a>
## 🤝 参与改进

欢迎提交 [Issue](https://github.com/PatrickStar-cmd/random-signal-agent/issues) 或 [Pull Request](https://github.com/PatrickStar-cmd/random-signal-agent/pulls)。反馈实验问题时请附上工程、随机种子、复现步骤与预期结果。贡献新算法时，可附一组同输入的对照数据。

项目采用 [MIT 许可证](LICENSE)。
