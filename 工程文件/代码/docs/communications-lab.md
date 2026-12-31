# 🐳 谛听  通信原理实验室

[项目首页](../../../README.md)　[启动服务](../README.md#快速运行)　[下载 v0.7.0 实验样例](https://github.com/PatrickStar-cmd/random-signal-agent/releases/download/v0.7.0/random-signal-agent-v0.7.0-lab-examples.zip)　[积木目录](#积木与参数)　[实验导航](#按实验主题查找指南)　[接口与验证](#配置接口与验证)

[实测信号与水声通信](measurements-v070.md)　从辨识功放、预测随机过程、分窗接收或水下信道回放开始。

在海底画布拼接一条收发链路，跟随鲸鱼探针查看每级信号。打开实验手册，将调整前后的星座、误码和吞吐率放在两页对照。

**v0.7.0** 提供 254 个可添加积木、1 个固定信宿、4 类实验工具、165 个实验示例和 12 门课程。开发板工作台的 43 个示例计入这 165 个示例。

打开[实验中心](http://127.0.0.1:8000/#capstonePanel)，按七个学习阶段选课，或按 `Ctrl+K` 检索实验。按[综合实验指南](capstone-v066.md)选择引导学习、自主实验、综合设计或考核模式。六套项目共 24 学时，覆盖环境监测、浮标短报文、探测器遥测、水下多径、高速数据传输和科考通信网络。

**先试浮标链路**　选择「海上浮标短报文通信」，固定种子 42、512 个信息位、1000 Baud 和 Es/N₀ 为 2 dB。测量 QPSK 汉明码方案，再载入 BPSK 汉明码方案测量。错误位从 29 个降至 3 个，有效吞吐率从 1078.13 降至 568.08 bit/s。用「独立复验」判断方案能否同时满足 BER ≤ 1% 和吞吐率 ≥ 500 bit/s。把[联合仪器](capstone-rigs.md)测点记入手册，补充图注，导出报告或完整项目 ZIP。

从「📚 知识库」进入[研究手册](knowledge-v065.md)，查询 161 个知识节点和 12 个研究专题。实验助手的「原理」按当前积木定位，观测档案的「知识库」按当前记录定位。

打开「🐙 实训」进入[通信故障盲测与教学实训](communications-v064.md)，在 12 套实训中测量、定位和维修。教师可编排 15 类故障，并对每批最多 64 份提交进行复验。

从「🧭 探究」打开 [12 个综合实验](communications-v063.md)，查看 [整帧误码](communications-v063-depth.md)、[自主接收](communications-v063-receiver.md) 或 [22 台虚拟仪器](communications-v063-instruments.md)。在智能研究中绘制可靠工作区域，选取测点回放。

## 第一个实验

**从 512 个信息位中找到第一个误码。** [启动谛听](../README.md#快速运行)后，打开[通信实验室](http://127.0.0.1:8000/#communicationsPanel)。

1. 解压样例包，在「工程」中导入 `projects/02-low-snr.json`。也可以在「实验助手」选择本地规划，输入下方指令并预览链路。
2. 核对信源为 512 个随机比特、种子 42、符号率 1000 Baud。调制器之后直接接高斯白噪声，发送端 Es/N₀ 为 2 dB。
3. 点击 **🔨 Build** 查看逐级信号类型、长度和参数检查，再点 **▶️ Run**。也可用起始积木的旗帜或 `Ctrl+Enter` 一次完成构建和运行。
4. 点「追踪」定位第 5 个信息位。选择 QPSK 解调器看第 5 个符号的判决输入，再选择 Hamming 译码器看第 2 个码字的综合征、纠正位置与残留差错。
5. 点「记入手册」，将 Es/N₀ 改为 10 dB 并重新运行。在「观测档案」中勾选两次记录，打开「双页对照」。

> 搭建一个采用 Hamming 编码和 QPSK 调制的通信系统，经过高斯白噪声信道，信噪比设置为 2 dB。

| 观察位置 | 样例 02 的结果 | 读法 |
| --- | --- | --- |
| 发转换器 | 128 个 Hamming (7,4) 码字，共 896 位 | 每 4 位信息生成 7 位码字 |
| 调制器 | 448 个 QPSK 符号 | 每个符号承载两个编码位 |
| 解调器 | 编码位差错 87 / 896 | 将硬判决结果与编码后的发送序列比较 |
| 信宿 | 信息位差错 29 / 512，BER 约 5.66% | 将译码结果与原始信息位比较 |

「实验库」中的「数字通信」示例另含 3 dB 衰减。做对照时保留这块积木，观察相同 Es/N₀ 下判决点和误码数的变化。

![海底画布追踪第 5 个信息位，查看星座与判决区域](../../../docs/images/communications-v062-trace.png)

## 自己搭建

**信源 → 发转换器 → 调制器 → 信道 → 解调器 → 收转换器 → 信宿**

从工坊搜索积木，拖到拼接位置，按信号类型选择需要的处理环节。试搭「随机比特 → BPSK 调制 → 高斯白噪声 → BPSK 解调 → 信宿」。要观察纠错效果，在调制前加 Hamming 编码，在解调后加 Hamming 译码。连续数字信源按顺序拼接，连续模拟信源逐点相加。

- **整理工程**  勾选积木后可复制、剪切、编组、折叠和添加注释。用「补齐接收链路」生成匹配的接收积木。
- **检查中间信号**  将 1 至 4 号探针分别放在调制器、信道、解调器和译码器。点击缩略波形接入虚拟仪器，或用「逐级演示」播放链路。
- **添加实验工具**  「观察探针」保存指定输出，「参考对照」比较两级样本，「指标汇总」收集测量值，「验收条件」按目标判定结果。

### 选中积木与完整参数

积木内可直接编辑常用参数。双击积木或点击「参数」打开完整设置。「端口」显示类型、点数和采样率。修改参数或接线后重新 Build，构建提示可定位到具体积木。运行后选择「探针」查看本级输出，切到「信宿」浏览接收数据。

### 可视接线与分支实验

在[分支实验](communications-v0411.md)加载 NLMS / DFE 示例。2–4 条接收分支可共用发送与信道前段，双输入汇合后接公共译码尾段。完整运行一次，修改某条接收分支并局部重跑，查看共享输入与其他分支的复用记录。比较两种均衡器时，先核对各自输入标识和抽样点。

## 积木与参数

| 工坊分类 | 数量 | 代表性技术 |
| --- | ---: | --- |
| 🎲 信源 | 12 | 随机与自定义比特、文本、PN 序列、正弦、方波、高斯过程、音频、灰度图像、文件、离散概率信源、I/Q 录波 |
| 🔀 发转换器 | 53 | PCM、DPCM、ADPCM、Huffman、线路码、Hamming、BCH、RS、卷积码、LDPC、Polar、Turbo、交织、分包、扩频、MIMO 预编码、辨识模型 |
| 📡 调制器 | 26 | AM、DSB-SC、SSB、VSB、FM、PM、PAM、PSK、QAM、OOK、2FSK、MSK、GMSK、RRC、导频、OFDM |
| 🌊 信道 | 42 | 理想信道、衰减、相偏、白噪声、带限、ISI、频偏、时钟漂移、时变多径、Rayleigh、Rician、TDL、阵列信道、目标回波、板间 UART |
| 🎛️ 解调器 | 49 | 硬判决与软解调、匹配滤波、符号同步、帧同步、载波恢复、导频估计、AGC、CMA、分数间隔均衡、OFDM 频域均衡、录波自主接收 |
| 🔄 收转换器 | 72 | 解交织、Viterbi、LDPC、Polar、Turbo、信源重构、RAKE、MRC、MIMO 检测、MUSIC、MVDR、MLSE、测距测速与板端接收 |

固定信宿显示比特、文本、模拟波形等接收结果。业务实验还可播放音频、比较图像 PSNR 或下载文件核对 SHA-256。

<details>
<summary>常用参数与取值</summary>

| 参数 | 范围与作用 |
| --- | --- |
| 数字信源 | 随机比特 8–32768 位，自定义比特最多 32768 位。文本最多 256 个字符，按 UTF-8 编码，字节内高位在前。 |
| 模拟信源 | 正弦与方波幅值 0–8，频率 0–24000 Hz 且低于采样率一半。高斯信号标准差 0–4。 |
| PCM | 量化位数 2–12，满量程 0.1–32，编码与译码使用相同量程。 |
| 编码与交织 | 重复码选 3、5 或 7 次。Hamming (7,4) 可纠正单个码字中的一位差错。块交织列数 2–64，按行写入、按列读出。 |
| 基带形成 | 每码元 4、8、16 或 32 点，脉冲可选矩形、三角、高斯、截断 sinc、RC 或 RRC。 |
| 复符号信道 | 高斯白噪声 Es/N₀ 为 −10 至 60 dB，单块衰减 0–60 dB，相位偏移 −180° 至 180°。信道按拼接顺序执行。 |

</details>

## 按实验主题查找指南

下表按实验目的组织。各专题文档中的版本号对应功能引入时的版本，当前积木数量和参数范围见[运行时目录](http://127.0.0.1:8000/api/communications/catalog)。

| 想验证的问题 | 推荐实验与指南 |
| --- | --- |
| 如何取舍可靠性、速率和时延？ | [六套综合设计](capstone-missions.md)提供 18 套起始方案，结合[联合仪器](capstone-rigs.md)复核关键测点。 |
| 如何组织一次课程设计？ | 按[课堂操作](capstone-classroom.md)编排任务、发放题包、批量复验和评阅学生的修改。 |
| 如何分辨上下边带和角调制？ | [模拟调制](analog-modulation.md) 比较 SSB、VSB、FM 和 PM 的频谱与恢复波形。 |
| 哪些因素会让眼图闭合？ | [线路码与基带信道](baseband-coding.md) 改变带宽和码间干扰，再按[同步与均衡](receiver-recovery.md)比较 Gardner、ZF、MMSE、DFE、LMS、NLMS 和 RLS。 |
| 如何接收带频偏和相噪的信号？ | [数字收发](communications-v043.md) 搭建复基带链路，按[先进接收算法](communications-v049-receiver.md)和[自主接收](communications-v0410-receiver.md)观察同步、估计与检测。 |
| 射频损伤如何改变调制质量？ | [射频测量](communications-v045.md) 比较 I/Q、ADC 和功放影响，按[波形实验](communications-v049-waveform.md)查看 PAPR 与数字预失真。 |
| 文本、图像和音频如何跨帧传输？ | [业务传输](communications-v047.md) 练习信源编码与分包，[自描述帧](communications-v0410-framing.md) 观察捕获和重组。 |
| 重传怎样影响吞吐率？ | [闭环链路](communications-v048-closedloop.md) 对照 ARQ、Chase HARQ、AMC 和实际反馈。 |
| 多天线与多用户有什么差别？ | [空间通信](communications-v048-wireless.md) 比较 MIMO、MIMO-OFDM、OFDMA 和 FHSS。外部数据可通过 [SigMF 与原始 I/Q](communications-v048-iq.md) 回放。 |
| 如何用通信波形同时感知目标？ | [通感一体化](communications-v0410.md) 观察距离与多普勒，[多目标实验](communications-v0411.md) 比较二维 CA-CFAR 门限与检测结果。 |
| 如何调试和复验工程？ | [单步调试与扫描续跑](communications-v044.md)、[断点与实验对照](communications-v049-experiments.md)、[课程与交付](communications-v0412.md)。 |
| 如何让谛听规划实验？ | [实验助手](communications-v060.md) 用中文搭建、调整与优化链路。[海底画布](communications-v061.md) 复跑同输入对照，[统计实验](communications-v062.md) 比较配对差值、最差帧与编码增益。 |

## 开发板实验

打开「开发板」，载入示例，选择板型和语言。点击积木定位源码，选择带积木标记的源码行回到画布。先核对电脑参考，再按接线图部署。板端支持 **49 类积木，含信宿**。

| 板卡 | 语言 | 链路 |
| --- | --- | --- |
| Raspberry Pi Pico | C++、MicroPython | 单板、UART 回环、双板 UART、PWM 与 ADC、外接透传模块 |
| Pico W、ESP32-S3 | C++、MicroPython | 上述链路及 Wi-Fi、BLE |
| STM32 Nucleo F446RE、Arduino Nano ESP32 | C++ | 单板、双板 UART、外接透传模块 |

- **入门**  [源码与回环](communications-v050.md) → [文本、PN、Hamming、QPSK](communications-v051.md) → [双板 UART](communications-v052.md)。
- **连续收发**  [多帧与重传](communications-v053.md) → [在线数字基带](communications-v054.md) → [波形与多平台](communications-v055.md) → [独立运行与采集](communications-v056.md)。

v0.7.0 已完成 43 个板端示例的源码生成、构建和桌面运行验证，真板烧录、接线与采集留待实测。

## 如何理解结果

### 噪声和补偿

- **复符号链路**  BPSK、QPSK、16-QAM 的基本示例每符号取一个复样本。星座按等概率平均符号能量 `Es = 1` 归一化。发送端白噪声积木按 `N₀ = 10^(−EsN₀_dB/10)` 设置噪声，I、Q 两路各有 `N₀/2` 的方差。先加噪再衰减会同时缩小信号与噪声，先衰减再加噪则会降低接收端信噪比。
- **均衡与判决**  已知增益和相位补偿将接收样本除以信道总复增益。对照「信道 I/Q」和「接收星座图」，分别观察信道输出与补偿后的判决输入。实基带眼图取自接收滤波后、抽样偏移与均衡前。
- **波形链路**  实基带采样率为码元率乘每码元采样点数。采样 SNR 采用发送有效段均方功率与噪声方差的比值。模拟调制使用采样复包络，时间轴由模拟采样率决定。
- **对照编码增益**  比较不同码率时优先固定每信息位能量。有效码率为 R，每个符号携带 k 个编码位时，平均模型有 `Es/N₀ (dB) = Eb/N₀ (dB) + 10 log₁₀(Rk)`。短帧可按实际信息位数与发送符号数换算，计入填充与尾位。[AWGN 参考](https://www.mathworks.com/help/comm/ug/awgn-channel.html)

### 指标

| 指标 | 对照方法 |
| --- | --- |
| BER、SER、FER | 分别统计出错的比特、符号、帧占对应总数的比例。核对 BER 时标明使用编码位或信息位。 |
| Hamming 非零综合征 | 统计触发纠错的码字，再对照原码字与译码结果检查多位差错引起的误纠。 |
| 判决前 EVM | 取判决输入与发送参考之差的均方根，除以发送参考的均方根，以百分数表示。 |
| RMSE | 比较信宿恢复波形与原始信源，或比较均衡前后的电平误差。PCM 链路还可核对量化误差与饱和样本数。 |
| 有效吞吐率 | 统计单位传输时间内正确接收的信息位数。联合查看 BER 和帧时长，比较纠错、调制阶数与速率的取舍。 |

### 虚拟仪器与统计实验

打开「虚拟仪器」，用 A 路接待测信号、B 路接发送参考。C、D 可接入其他观测点。点击「同步测量」，在同一窗口使用游标、事件触发、同步放大与冻结。

| 目标 | 仪器 |
| --- | --- |
| 产生与查看波形 | 信号发生器、数字示波器、频谱分析仪、时频分析仪 |
| 检查调制与判决 | 调制分析仪、星座分析仪、眼图分析仪、误码率测试仪 |
| 查找失真和失锁 | 相关分析仪、信道分析仪、同步分析仪、噪声分析仪 |
| 查看串口与滤波器 | 逻辑分析仪、滤波器分析仪 |
| 矢量、信道与频响 | 矢量信号分析仪、网络分析仪、相位噪声分析仪、信道探测仪 |
| 时钟、失真与帧结构 | 抖动分析仪、失真分析仪、频率计、协议分析仪 |

用「诊断 → 验证故障原因」固定信源，先单独改变一个因素，再查看组合结果。选「多种子复验」对照两套工程，核对输入标识、差值分布和 95% 配对区间。用「自适应实验」在 BER 门限附近补测，再用独立种子复验。详见[操作步骤与实测图](communications-v062.md)。

## 保存与复现

| 目的 | 保存方式 |
| --- | --- |
| 继续编辑 | 保存工程快照或导出工程 JSON，保留积木顺序、参数、时钟、分支和随机种子。 |
| 分析单帧 | 在「导出实验数据」下载信宿 CSV、结果 JSON 或扫描曲线。CSV 包含全帧接收数据，图表按显示窗口绘制。 |
| 比较观测 | 在「观测档案」搜索记录、添加书签、圈选图表并保存批注。双击图表或点「回到实验」恢复对应观测。 |
| 编写报告 | 勾选 1–12 份记录，在「分析与成稿」编辑八章草稿，导出 PDF、Word、Markdown 或 HTML。 |
| 提交课程 | [课程与实验记录](communications-v0412.md)支持命名基线、恢复复跑和成果 ZIP，包含工程、Python、数据及校验清单。 |

![双页对照运行星座与诊断记录](../../../docs/images/communications-v062-notebook.png)

## 配置、接口与验证

综合实验的项目定义见 [capstone-missions.json](../config/capstone-missions.json)，实验中心使用 `/api/capstone/` 下的独立接口。详见[启动、接口与测试](exec.md)。

[通信配置](../config/communications.json)默认单条线性程序最多 32 块积木，合并数字信源最多 32768 位，模拟信源最多 8192 点，中间数据与波形上限均为 262144 点或位，仿真并发数为 2。

接口前缀为 `/api/communications/`。POST 请求发送 JSON，工作台和手册请求使用 `session_id` 关联当前会话。完整路由见 [server.py](../server.py)。

| 接口 | 用途 |
| --- | --- |
| `GET catalog` | 读取积木定义、参数范围、示例、板卡能力与运行上限。 |
| `POST validate`、`build`、`run` | 依次规范化线性程序、生成构建令牌和逐级计划、运行匹配该令牌的配置。 |
| `POST workbench-build`、`job-start`、`job-status` | 检查完整工程、提交任务并读取进度。 |
| `POST bit-trace`、`link-causes`、`lab-analysis` | 追踪信息位、验证故障因素、执行配对或自适应实验。 |
| `POST lab-notes`、`lab-report` | 保存和读取观测，按所选记录和章节导出报告。 |

<details>
<summary>用 Python 复现第 5 位误码</summary>

保持服务运行，在解压后的实验样例目录中执行以下代码。输出为 `87 29 5`，依次是解调差错数、译码差错数、首个错误信息位的位置。

```python
import json
from pathlib import Path
from urllib.request import Request, urlopen

def call(action, **payload):
    url = "http://127.0.0.1:8000/api/communications/" + action
    request = Request(url, data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
    with urlopen(request) as response:
        return json.load(response)

doc = json.loads(Path("projects/02-low-snr.json").read_bytes())
built = call("build", program=doc["program"])
result = call("run", program=built["program"], token=built["token"])
trace = call("bit-trace", document=doc, token=built["token"])
metrics = result["metrics"]
print(metrics["coded_bit_errors"], metrics["bit_errors"], trace["bit"])
```

</details>

在 `工程文件/代码` 运行 `python scripts/test_communications.py` 验证基础链路，运行 `python scripts/test_communication_bit_trace.py` 验证逐位追踪。更多命令见[运行参数与日志](exec.md)。
