# Changelog

## v0.7.1 仿真与实物联合验证 2026-12-31

- 在开发板工作台加入[联合验证](工程文件/代码/docs/joint-v071.md)，逐级核对采样、判决、纠错和交付。支持桌面跨语言复跑、板端输入回放和连续采集。
- 增加时钟漂移估计、ADC 标定和三批模型复验，冻结前端模型后可直接回到 Scratch 仿真。
- 增加六项实验、批量回归、手册恢复和 SigMF 分段录波。真板接线与物理测量待验收。

## v0.7.0 实测信号分析与水声通信实验室 2026-12-31

- 修复多采样率测量中的降采样混叠。支持配对 CSV、OpenDPD 和仪器测点，独立验证 FIR 与记忆多项式，将辨识模型放回 Scratch。
- 新增随机信号滚动预测、留出测试、单音与宽带激励对照、实验手册恢复。
- 长 I/Q 录波按窗读取，支持多段 SigMF、标注、缺采断点与换频。自主接收默认独立盲测，增加覆盖率、缺失位和帧统计。
- 综合实验 04 支持浅海、近岸仿真与 UWA Black 实测信道回放，逐帧对照直接判决与冻结的 NLMS 均衡器。
- [实验指南与公开数据](工程文件/代码/docs/measurements-v070.md)


## v0.6.6 综合实验与实验室体验完善 2026-12-29

- 实验中心以海图和实验手册对页呈现 7 个学习阶段与 219 项资源，支持按站筛选、收藏、快捷检索和自定义实验。
- 6 套综合实验提供 18 套起始方案与 3 种工况。保留 Scratch 画布，增加五阶段任务、参数合并、检查点、四种指导模式与独立工况复验。
- 6 套联合仪器联动测点、基线和原始读数。项目手册支持日志、答辩、证据引用、9 项提交检查、4 种报告与项目 ZIP 往返。
- 课堂管理支持任务发放、教师独立复验、六项评分、批注、重交对照与成绩 CSV。日航和夜航均覆盖桌面与手机。

[综合设计实验手册](工程文件/代码/docs/capstone-v066.md)　[部署与升级](RELEASE.md)

## v0.6.5 实验知识库与智能研究助手 2026-12-29

- 研究档案自动收录信号实验、观测手册、积木版本和扫描优化，支持课题、层级标签、全文和测点条件检索。
- 10 个领域的 161 个知识节点联通 253 种积木、165 套示例与 15 类故障。PDF、Word、Markdown 和文本资料可按页段定位与批注。
- 研究助手从证据中核对条件和分歧，12 个专题可生成计划、自动补测、独立复验和回到原工程。
- 跨实验分析支持 8 类图表、配对统计、带引用的结论、4 种报告及可再导入的研究成果包。

[知识库操作与研究示例](工程文件/代码/docs/knowledge-v065.md)　[下载与部署](RELEASE.md)

## v0.6.4 通信故障盲测与教学实训 2026-12-29

- 🐙 12 套实训与 15 类故障支持随机强度、分段注入、组合故障和正常对照。
- 🧩 在海底画布用 10 种接收积木维修，切换 8 种仪器、记录证据、保存方案，按相同采样对照并独立复验。
- 📖 实训手册支持三级提示、诊断假设、时间线回放、错题重练和 HTML 报告。
- 🎓 从 BPSK / QPSK 工程出题，分开导出学生题包和教师答案，批量评阅最多 64 份提交，复核成绩与故障混淆矩阵。

[实训手册](工程文件/代码/docs/communications-v064.md)　[下载与部署](RELEASE.md)

## v0.6.3 智能通信分析与自主接收实验室 2026-12-29

### 🧬 从整帧误码定位到译码过程

在海底画布打开「探究」，从 12 个综合实验开始。沿信息位追踪交织、判决和译码，检查误纠、突发差错与低置信度符号，回放 Viterbi、LDPC 和 Polar，比较同一信道下的接收分支。

### 🗺️ 智能实验研究

从研究目标制定六类可编辑实验方案，比较多因素敏感度、交互作用、响应面和可靠工作范围。临界区域支持追加测点和独立种子复验。点击最差工况即可回到积木画布。

### 📟 22 台虚拟仪器和自主接收

新增矢量信号、网络、相位噪声、抖动、失真、信道探测、频率与协议测量。支持分屏、参考波形、余辉、数学通道及测量标注。从 I/Q 采样生成接收机候选，比较同步和均衡结果，使用 4 个新增录波积木搭建可编辑的接收链。观测与手册支持回放和四种格式的报告导出。

[实验指南](工程文件/代码/docs/communications-v063.md)　[下载样例包](https://github.com/PatrickStar-cmd/random-signal-agent/releases/download/v0.6.3/random-signal-agent-v0.6.3-lab-examples.zip)　[识别验证](工程文件/代码/docs/communications-v063-receiver.md)

## v0.6.2 智能实验分析与误码追踪 2026-12-27

### 🐋 从信宿追到判决采样

选择信息位，查看 Hamming 码字、交织位置、调制符号、判决区域与译码结果。鲸鱼支持逐级播放、变速和四路编号探针。诊断可单独调整信道因素，再对主要因素做组合复跑，按差错降幅比较吞吐率、帧时长和数组开销。

### 📈 可复现的实验分析

两套工程共享种子，直方图、箱线图与累计分布支持定位最差帧。自适应实验按 BER 门限细分测点，计算编码增益和敏感区间，在多项约束与时间预算内独立复验。新增调制、信道、同步、噪声、逻辑与滤波器分析，共 14 台虚拟仪器，支持联动游标、事件触发和冻结回放。

### 📖 观测档案与报告

手册汇集运行、探针、仪器、诊断、追踪、扫描、优化和板端记录。双页对照支持书签、圈选、箭头和手绘批注。谛听从所选记录引用图号，八章草稿可逐段编辑并导出 PDF、Word、Markdown 和 HTML。

[实验指南](工程文件/代码/docs/communications-v062.md)   [下载样例包](https://github.com/PatrickStar-cmd/random-signal-agent/releases/download/v0.6.2/random-signal-agent-v0.6.2-lab-examples.zip)

## v0.6.1 海洋实验室视觉重构与实验体验完善 2026-12-27

### 🐳 海底画布

保留 Scratch 拼接、并行接收和开发板实验。按环节找积木，点击起始积木上的旗帜即可构建并运行。拖动鲸鱼探针，舷窗随所选积木显示波形、星座或比特流。日航、夜航配色覆盖工作区、模板、数据导入、诊断与设置。

### 📖 实验手册

六页手册串起结果总览、信号观察、射频测量、性能对照、业务与教学、空间与工程。支持从链路定位观测点、翻页、打印、编排 PDF 报告和跨快照对比。

### 🧪 八项实验改进

1. 选中积木自动取样，诊断证据可以将信号和参考接到仪器 A/B 通道。
2. 多通道 CSV 保留时间、实部和虚部，支持采样窗口回读。
3. 实验和优化记录保留原工程、设置、种子与测量，支持 JSON 导入和恢复。
4. 同输入对照修复前后的 BER、EVM、净速率、吞吐、帧时长与数据量，支持应用和撤销。
5. Pareto 双目标散点支持选择、收藏、对照、独立复验和预览候选工程。
6. 扫描和优化保存测量进度，停止或重启后可从记录继续。
7. 实验助手按需展开，画布上可直接解释积木、调整参数和诊断。
8. 统一构建、运行、保存、撤销、搜索、仪器与助手快捷键。

## v0.6.0 通信实验智能体与多通道虚拟仪器 2026-12-20

- 🐳 用中文创建、修改和讲解 Scratch 链路，Build 校验后预览，可应用、运行、撤销与重做。
- 🔍 对照逐级信号、接收分支和开发板回读，定位错误积木，同输入复跑修复方案。
- 🧪 支持单因素、多因素、消融、蒙特卡洛及 BPSK、QPSK、16QAM 理论对照，导出 JSON 和 CSV。
- 🎯 用贝叶斯、遗传、粒子群和 Pareto 搜索参数，支持误码上限、早停和独立种子复验。
- 📟 八台虚拟仪器同步分析最多四路信号，支持积木节点、板端样本、信号工作区、音频和表格数据。

[实验指南](工程文件/代码/docs/communications-v060.md)   [下载样例包](https://github.com/PatrickStar-cmd/random-signal-agent/releases/download/v0.6.0/random-signal-agent-v0.6.0-lab-examples.zip)

## v0.5.6 板端独立运行与实验工作台升级 2026-12-19

- 🔌 上电、周期和按键触发单板数字基带与双板 UART，LED 提示交付结果，通过 USB 读回最近 8 批摘要。
- 🧩 加入 10 类板端积木与 10 个示例。板端共 49 类积木（含信宿），覆盖 43 个示例。全实验室共有 249 个可添加积木与 165 个示例。
- 🌊 工作台按任务分为五页，提供接线图、资源预检、源码联动与差异、双板部署与重试、波形连续采集、触发冻结、双游标、A/B 对比和 HTML 报告。
- 📶 Pico W 和 ESP32-S3 支持 C++ 与 MicroPython 混合无线收发，按组发现、重连与统计。真板验收待完成。[实验指南](工程文件/代码/docs/communications-v056.md)

## v0.5.5 波形收发与多平台通信实验 2026-12-19

- 〰️ 增加 PWM 输出与 ADC 采集、板端符号同步、载波恢复和自适应均衡。观察单板和双板波形，比较均衡前后的 EVM。
- 📶 增加 Wi-Fi UDP、BLE GATT 分片和外置模块串口透传。沿用双向探测、帧校验、停等确认与重传。
- 🔌 新增 STM32 Nucleo F446RE 和 Arduino Nano ESP32 的 PlatformIO C++ 工程。加入 10 个示例，开发板共支持 39 类积木，含固定信宿。真板验收待完成。[实验指南](工程文件/代码/docs/communications-v055.md)

## v0.5.4 双板数字基带通信与在线实验增强 2026-12-19

- 🌊 12 个新示例覆盖比特、浮点与定点 I/Q、差分调制、16-QAM、信道损伤、卷积码与 Viterbi、交织和扰码。开发板支持 35 类积木，含固定信宿。
- 🔁 接收端先验 UART 帧，再解调、纠错和检查业务 CRC，按交付结果回送 ACK。可独立注入传输故障与判决误码。
- 🎛️ 增加固件握手、双向探测、在线调参、逐帧探针、信噪比和量化扫描、CSV 导出与 JSON 回放。保留旧版单板和双板工程。
- 🔌 Pico、Pico W 与 ESP32-S3 均可选 C++ 和 MicroPython。实体板接线、烧录和实测待验收。[实验指南](工程文件/代码/docs/communications-v054.md)

## v0.5.3 双板连续传输与自动重传实验 2026-12-12

- 🔁 板间 UART 支持连续 1 至 100 帧、连续 PN 信源、按指定帧与发送次数注错，以及通过反向 UART 回送 ACK 的停等重传。
- 📊 新增百帧直发与停等对照示例、逐帧时间线和 CSV，可比较首次交付率、最终交付率、有效吞吐率和已交付比特的 BER。
- 🔌 收发端独立选择 Pico、Pico W 或 ESP32-S3，以及 C++ 或 MicroPython。实体板接线与烧录验收待完成。[实验指南](工程文件/代码/docs/communications-v053.md)

## v0.5.2 ESP32 接入与双板 UART 收发实验 2026-11-23

- 增加 ESP32-S3-DevKitC-1-N8 目标，支持 ESP-IDF C++ 固件与 MicroPython 工程。
- 「板间 UART」从一张 Scratch 链路图生成两端工程，可混用 Pico、Pico W、ESP32-S3 及两种语言。
- 新增跨板中文、127 位 PN 和 Hamming 单错纠正三个示例，工作台按帧号对照收发数据和 CRC。实体板验收待完成。[实验指南](工程文件/代码/docs/communications-v052.md)

## v0.5.1 板端信源、纠错编码与 QPSK 实验 2026-11-22

- Pico 和 Pico W 的 C++、MicroPython 工程支持 UTF-8 文本、PRBS7/9/15、Hamming(7,4) 编译码、指定位置翻转及 QPSK 调制解调。
- UART 电脑参考链路保留有效位数，并独立记录软件注错。开发板面板展示逐码字综合征、恢复文字、QPSK 星座和 I/Q 实际回读。
- 增加文字回环、PN 回环、Hamming 单错纠正和 QPSK 四象限四个示例。[版本指南](工程文件/代码/docs/communications-v051.md)

## v0.5.0 积木代码生成与开发板实测 2026-11-21

- 🔌 从线性积木工程生成 Pico / Pico W 的 C++ 或 MicroPython，代码与积木双向定位，支持下载完整源码。
- 🧩 增加板端 BPSK 和 UART 跳线回环两个预设。UART 在电脑上提供字节回环参考，在开发板上通过 GP0 和 GP1 传输有效载荷。
- 📊 本地工作台支持 UF2 构建、写入、脚本上传和串口回读。板端样本与电脑参考逐块并列，收帧、丢帧与有效比特误码分别展示。
- 🧪 本次交付按软件和固件验证发布。Pico 与 Pico W 四种语言板型组合的上电、接线及拔线验收待完成。

## v0.4.12 积木编程最终完善版 2026-11-14

- 🧩 Scratch 式积木拼接与并行接收容器，提供块内参数、复制剪切粘贴、组合折叠和注释；保留海洋风格、原有算法和工程功能。
- 🔬 新增观察探针、参考对照、指标汇总与验收条件四类工具；完整图参与扫描、多种子批量、约束选参和课程验收。
- ▶️ 完整工程检查、定位诊断、逐块调试、执行高亮与真实分段复用；每次测量保存分支与汇合结果、实际种子和输入摘要。
- 📒 命名基线保存完整工程，比较参数、接线和实测指标，按记录实际种子恢复复跑。
- 📚 12 个课程覆盖模拟、数字调制、编码、同步、均衡、OFDM、射频、MIMO、协议、I/Q、分支和通感，包含完整学习流程与三种子验收。
- 📦 成果 ZIP 集合工程 JSON、可执行 Python、实测 CSV/JSON、导入数据、SVG、PDF、依赖与 SHA-256 清单，支持校验导入和独立目录复现。
- 📄 报告增加 CFAR 功率/门限/噪声图、检测峰和有效区域、分支对照、课程记录与素材排序；浏览器直接预览最终 PDF。
- 🌊 统一展示间隔符为空格，保留 231 个信号积木、固定信宿与 122 个示例。

## v0.4.11   可视接线与分支实验   2026-11-06

- 🪸 新增统一图工程：共享前段、2–4 条接收分支、双输入复符号 / LLR 汇合、公共尾段和独立分析端口。
- 🔌 新增端口接线、断开重连、节点删除、自动布局、位置保存与撤销重做；桌面和窄屏共用海洋风格控件。
- ⚡ 新增真实分段执行与冻结快照：发送与信道执行一次，保存随机数、编码、训练和接收状态；局部重跑复用未改动分支，显示执行记录和输入 SHA-256。
- 🛰️ 新增多目标延迟 / 多普勒信道；通感接收输出线性距离—速度功率，二维 CA-CFAR 提供训练 / 保护窗、直达排除、邻峰聚类、门限、噪声及检测清单。
- 📦 完整工程 JSON、Python 复现和 PDF 同步包含拓扑、分支、汇合及分析；保留原线性工程、算法和实验功能。
- 🧪 新增一个线性预设及两个可视实验入口；目录合计 231 个可添加积木、固定信宿和 122 个线性预设，图编辑器另含汇合及 CFAR 节点。

## v0.4.10   自主接收与实验分析增强   2026-10-28

- 🧵 新增公开训练驱动的 MLSE 序列均衡，展示真实状态度量、幸存路径与分支计算量。
- 📐 新增 MUSIC 到达角估计、空间平滑与自动 MVDR；新增 3GPP TDL-A/B/C 标准功率时延谱、分数延迟与连续时变衰落。
- 📦 新增自描述物理帧、连续流噪声/截断信道与多包捕获重组；保护帧头实际传输长度、MCS 和业务偏移，支持 I/Q 录波回放。
- 🌀 新增 Turbo RSC 并行级联编码、Log-MAP / Max-log BCJR 迭代译码；新增卷积母码 IR-HARQ、母码 LLR 缓冲与同预算 Chase 对照。
- 🔬 新增本次算法回放、测量诊断和逐块耗时、受约束 Pareto 选参、教师批量评阅、帧级事件与恢复时间，接入工程保存和报告素材。
- 🔱 新增共享信道的两路复符号 / LLR 加权或选择汇合；新增 OFDM 单目标通感，联合观察通信 BER、距离—速度谱与目标测量。
- 🌊 海洋工作区按主题子页聚合分析内容，保留既有功能。新增 13 个积木、12 个预设，总计 230 个可添加积木、固定信宿和 121 个预设。

## v0.4.9   先进收发算法与实验调试增强   2026-10-26

- 🔍 新增 LMMSE 信道估计、Kalman 复信道跟踪、按流有效噪声 MIMO 软检测，接入 LDPC、软 Viterbi 与实际 HARQ。
- 🌊 新增 DFT-s-OFDM / SC-FDMA 的 DFT 扩展、连续/交织映射、FFT 均衡与 IDFT 解扩；新增记忆多项式功放、回环训练、逆模型拟合和数字预失真。
- ⏱️ 新增 Schmidl–Cox / Zadoff–Chu 突发同步、帧延迟与采样频偏信道、频偏和采样时钟恢复，支持 I/Q 录波回放。
- 🛡️ 新增 Polar 编码、SC / CRC 辅助 SCL 译码，开放码长、码率、冻结位构造参数和列表宽度。
- 🧭 新增均匀线阵、角度多径、定向干扰、MRT / SVD 预编码、常规 / MVDR 合并，展示导频 CSI、方向图与有效噪声。
- 🧰 新增条件断点、指定积木断点、批量/二维/目标搜索检查点续跑、统计图、同种子差值和单条记录复跑。
- 🎓 新增学生模式、阶段独立提交、尝试与提示记录、作业包；空间观察联动资源/用户/队列/矩阵/星座/SIC，报告支持素材选择、图注与结论。
- 🌊 保留海洋风格和原有功能；新增 24 个积木、19 个预设，总计 217 个可添加积木、固定信宿与 109 个预设。

## v0.4.8   闭环链路与空间通信增强   2026-10-25

- 🔁 自建物理链路接入 ARQ、Chase HARQ 与 AMC，实际执行调制、信道、同步、检测及译码，展示软合并、反馈延迟、重传和空口吞吐。
- 🧩 新增版本化子工程：类型端口、公开参数、多实例独立状态、展开编辑、更新版本和 JSON 分享。
- 🛰️ 新增 ZF-SIC/MMSE-SIC、动态空间相关 MIMO、周期导频跟踪、MIMO-OFDM、独立用户 OFDMA 与 FHSS，共 14 个无线积木与 11 个预设。
- 📡 新增 I/Q 录波信源与回放预设，支持 SigMF、cf32/cf64/ci16 原始复采样、当前观测导出及接收积木回放。
- 📊 新增天线波形、空间流星座、信道幅相矩阵、条件数、SIC 逐层残差、Alamouti 时隙、OFDMA 资源与队列、FHSS 时频图。
- 🎓 新增教学任务编辑器、开放参数与分阶段验收、实验包分享、跨工程多种子批量队列和最低信噪比目标搜索。
- 🌊 保留海洋风格、原有功能及工程格式，新增模块沿用统一控件、分析标签和窄屏布局；共 193 个可添加积木、固定信宿与 90 个预设。

## v0.4.7   业务传输与教学实验增强   2026-10-23

- 🎙️ 新增音频、图像、文件和离散概率信源；信宿播放音频、重建图像、下载文件，显示 RMSE / SNR / PSNR 与 SHA256。
- 🗜️ 新增 Huffman、IMA ADPCM、BCH (15,7)、RS (255,223) 编译码及分包 / 组包，连接真实收发链路与业务字节。
- 📡 新增 DSSS、码捕获、相关解扩、RAKE、SIMO SC/MRC、Alamouti 2×1、2×2 MIMO ZF/MMSE；公共训练估计接收参数，完整保留多天线数组。
- 🧮 新增工程变量与参数公式、二维扫描与网格点恢复、算法逐步演示、9 项教学挑战、工程 / 结果差异、可运行 Python 与 JSON / SVG 输出。
- 📦 新增 ARQ / Chase HARQ 包级反馈和五档 AMC 实验，观察 ACK/NACK、超时、软合并、反馈延迟、切换滞回及 goodput。
- 🌊 保留海洋风格、原有算法和工程体验；共 178 个可添加积木、固定信宿与 78 个示例。升级时保留 data/、uploads/、outputs/，更新源码并重启服务或重建 Docker，刷新浏览器。

## v0.4.6   界面布局与交互优化更新   2026-10-18

- 🧭 合并工程工具栏，新增可搜索与按主题筛选的实验库，集中工程、调试和实验参数入口。
- 🎛️ 桌面优先显示选中积木参数，信宿观察可切换；窄屏提供四个工作区入口和底部参数抽屉。
- 📊 统一结果总览、信号观察、射频测量和性能对照，支持收起、大图和集中数据导出。
- 🧾 修正旧工程任务选择恢复，结果注明任务、时间、种子及参数，切换待运行任务时保留明确归属。
- 🧱 批量选择独立开启，次要按钮随选中、悬停和聚焦显示；保留海洋风格、全部模块和旧工程功能。
- 升级时保留 data/、uploads/、outputs/，更新源码并重启服务或重建 Docker，再刷新浏览器；无新增生产依赖。

## v0.4.5   真实收发链路与实验分析更新   2026-10-18

- 新增 20 个积木：8PSK/64QAM/256QAM 硬软调制解调、I/Q 失真与训练校正、DC 偏置/消除、Rapp/Saleh 功放、ADC、OFDM 削峰、窄带干扰/陷波及卷积码打孔/解打孔。
- OFDM 开放有效子载波数与导频间隔，新增资源栅格、逐子载波信道/EVM；完整帧 Welch、CCDF、PAPR、99% 占用带宽与可配置 ACLR。
- 新增 A/B 互相关时延对齐、净信息速率与频谱效率、AWGN 高阶调制理论近似、7 项任务对照；扫描与 JSON/CSV/PDF 同步支持新指标。
- 保留海洋视觉、现有功能与 schema 1/2 工程；150 个可添加模块、64 个示例。增加物理/数学独立检验，旧套件与 540 组算法基准继续验证。
- 升级：保留 data/、uploads/、outputs/，替换源码并重启服务或重建 Docker，再刷新浏览器；无新增生产依赖。

## v0.4.4   积木编程体验更新   2026-10-17

- 🧩 工坊增加搜索、收藏和最近使用，共 130 个可添加积木、1 个固定信宿和 54 个示例。
- 🔎 构建时定位出错积木，运行时支持暂停、单步、A/B 对照和检查点。工程保存格式升级到 schema 2，支持导入 schema 1 工程。
- [工坊、调试与工程操作](工程文件/代码/docs/communications-v044.md)

## v0.4.3   积木功能更新   2026-10-13

- 📡 新增 50 个积木和 20 个预设，共 122 个可添加积木、1 个固定信宿和 49 个预设。
- 📈 补充信道编码、衰落信道、软解调与接收端处理，支持搭建 OFDM 链路和扫描误码率。
- [算法与搭建顺序](工程文件/代码/docs/communications-v043.md)

## v0.4.2   积木编程视图更新   2026-10-12

- 采用统一海洋配色、4 px 外框、六类表情积木工坊和 3 px 未选中积木边框；Build / Run 增加表情。
- 编程区使用紧凑拼接积木、参数摘要和选中高亮，完整参数移到独立面板；符号同步、均衡和高级参数分组展开。
- 保留全部模块与 29 个示例、拖放/排序、撤销重做、Build/Run、草稿恢复、工程 JSON 和完整 CSV/结果 JSON；保留波形、频谱、眼图、时钟及收敛分析。
- 参数变化使旧 Build 失效，未选中或折叠的非法参数自动定位；工程替换确认支持键盘取消，去除页面中的防御性描述。
- 更新真实截图、双语文档、静态预览和部署 ZIP。依赖、通信工程 schema 1、已有数据与数值算法保持兼容。

Upgrade from v0.4.1 by retaining data/, replacing source and restarting the service or rebuilding Docker, then refreshing the browser. No new runtime dependencies or migration are needed.

## v0.4.1   传输环节模块补充   2026-10-12

补充第三、四章传输环节：细分发/收转换器与调制/解调器，新增模拟调制、线路编译码、实基带信道、符号同步和固定/自适应均衡。提供 29 个示例、波形/频谱/眼图/时钟/收敛观测，保留旧工程与实验数据兼容性。由 v0.4.0 升级时保留 data/、替换源码并重启服务或重建 Docker，再刷新页面；无新增生产依赖。

- Add nonlinear clock acquisition, early/late and Gardner PI timing loops, sample clock drift, fixed-response DFE and public-preamble-trained linear/DFE equalizers with LMS/NLMS/RLS and optional decision-directed tracking. Include actual preamble transmission/overhead, clock/convergence plots, seven presets and 12 numerical cases; all 22 previous preset results and Build tokens remain identical. Document coarse-frame assumptions and feedback error propagation.
- Add ten course line-code encoder/decoder pairs (NRZ/RZ polarities, differential, AMI, Manchester, Miller, CMI and HDB3/HDBn), sampled real baseband and 2–256-PAM transmission, six pulse shapes, real sample-SNR and band-limited AWGN, low-pass/band-pass/AC-coupled/FIR ISI/timing channels, matched/low-pass receivers and finite ZF/regularized MMSE equalization. Include eye diagrams, 12 presets and 13 numerical/API cases with independent course vectors; retain all ten previous preset results.
- Add the course's six analog modulation/demodulation pairs: AM, DSB-SC, SSB, VSB, FM and PM; include AM envelope/coherent detection, SSB Hilbert/filter implementations and selectable sidebands, complementary VSB filtering, full angle modulation and a narrowband FM preset. Add analog sample-SNR noise, waveform/spectrum views, recovery metrics and 10 numerical acceptance cases while preserving existing digital results.
- Split the communication block palette into sources, transmit converters, modulators, channels, demodulators and receive converters; distinguish each category by color and show the full processing order. Existing project JSON, drafts and simulation behavior remain compatible.

## v0.4.0   通信原理积木编程   2026-10-12

- Add a Scratch-inspired communication lab with an editable block pipeline and a fixed sink, separate Build/Run steps, and default TV snow until a simulation completes.
- Combine analog/digital sources, PCM, repetition/Hamming/convolutional coding and interleaving; BPSK/QPSK/16-QAM; AWGN, attenuation, phase rotation and symbol erasures; paired hard-decision receivers.
- Show full-frame BER, effective coding rate, EVM and analog RMSE; inspect sink windows, decision-input constellations and pre-compensation channel I/Q. Preserve reproducible seeds, draft recovery, undo/redo, portable project JSON and full sink CSV/result JSON.
- Validate pipeline types, pairing, bounds and compiled configuration; limit simultaneous runs and release capacity on failure. Add 14 numerical/API cases and deployment coverage, with desktop/mobile browser checks.
- Ship bilingual documentation, actual screenshots, static preview and a verified deployment ZIP. Keep existing signal experiments, report history, dependencies, experiment schema 1 and algorithm 0.2.0 compatible.

新增通信原理积木实验室，随 v0.4.0 部署包交付。由 v0.3.4 升级时保留 data/，替换源码并重启服务或重建 Docker，再刷新浏览器。


## v0.3.4   2026-10-10

- Add cyan, lavender and coral-pink gradients, local SVG waves and subtle bubbles throughout the ocean interface.
- Use 4 px outer frames and 2 px inner cards across all six views and the static showcase.
- Use STZhongsong for Chinese text and Times New Roman for Latin text and numbers, including Canvas labels, with local serif fallbacks.
- Enlarge and bold the live clock; place the local-computing badge below it.
- Structure complete Agent method comparisons into conclusions, recommendations, measured metrics and next steps. Preserve every method and parameter in expandable details, historical measurements, Markdown fallback and HTML escaping.
- Refresh bilingual documentation, screenshots, deployment assets and release checks. Runtime dependencies, experiment schema 1 and algorithm 0.2.0 remain unchanged.

丰富海洋渐变、加粗分层框线、调整中英文字体与时钟，改善 Agent 回复排版。由 v0.3.3 升级时保留 data/，替换源码并重启服务，再刷新页面。


## v0.3.3   2026-10-10

- Use consistent 2 px blue-lilac borders across all six views, including chart frames, report selections, diagnosis cards, API settings, tasks and storage.
- Shorten repeated and defensive UI explanations. Keep result-specific reference/score information, validation errors, deletion confirmations and API persistence/billing details at their relevant controls.
- Collapse PDF preview data notes by default; preserve the full report and recent-50-result export workflow.
- Refresh bilingual README screenshots and GitHub Pages styles/copy. Keep the static-preview generator aligned with current wording and release links.
- Existing runtime dependencies, experiment schema 1 and algorithm 0.2.0 stay unchanged.

加粗模块框线、精简界面说明，报告数据说明按需展开；同步截图与静态演示。由 v0.3.2 升级时保留 data/，替换源码并重启服务，刷新浏览器。


## v0.3.2   2026-10-09

- Select 1–50 recent processing results, with waveform thumbnails, chronological ordering and saved snapshot supplements, for one Chinese PDF report.
- Retain immutable per-session processing evidence across restarts; commit autosave, history retention and task completion together. Retries, ordinary questions, failed/cancelled tasks and snapshot opening do not create duplicate processing records.
- Shared cover and summary, clickable contents/bookmarks, independent full-sample metrics/vector plots and continuous page numbers. Preserve blind-test restrictions and reject deleted/evicted selections; storage cleanup protects all referenced history arrays.
- Fix simulation source labels and include actual simulation parameters/seeds. Add 15 acceptance cases, browser checks and deployment/restart coverage.
- Initialize acceptance output directories in fresh installations so deployment verification does not depend on local debug files.

新增最近 50 次处理结果选择与多组合并 PDF，已包含在 v0.3.2 部署包中。升级前停止服务并备份 data/，已有快照可继续选择，升级前未保存的处理结果无法补回。

## v0.3.1   2026-10-08

- Single-experiment Chinese PDF reports: title, author, purpose and units; preview the measured summary/sections, then download a brief or standard edition.
- A4 ocean cover, embedded searchable Chinese font, vector waveform/FFT/Welch PSD/autocorrelation plots, available method comparisons and diagnostics, full-sample metrics and reproduction hashes/parameters.
- Evidence-based wording for absent references, degraded processing, constant/short/nonuniform data; blind experiments require reveal. Reports exclude model keys, chat history and server paths.
- Frozen-state calculation and content tokens reject stale previews; bounded concurrent rendering and page/input limits. Fix diagnostic heatmap layout and retain actual filter parameters.
- 14 PDF acceptance tests plus desktop/mobile download checks and page-by-page visual inspection. Fresh-package validation now covers font/license and live PDF download; pinned ReportLab/Pillow/charset-normalizer ship with an OFL Chinese font.
- Bilingual README, current screenshots, PDF example and static preview updated. Experiment schema 1 and algorithm 0.2.0 are unchanged.

新增无需模型 Key 的中文 PDF 报告，支持简版/标准版、预览与下载。升级 v0.3.0 后重新安装固定依赖；中文字体随包交付。旧实验继续可读，升级前停止服务并备份数据。

## v0.3.0   2026-10-06

- Model API setup in the browser: OpenAI, DeepSeek and custom Chat Completions-compatible providers, dynamic model lists, text connection tests and immediate per-session application without restarting. Optional restart persistence, local-mode switching and configuration removal.
- API keys stay out of browser storage, experiment snapshots, exports and task history. Endpoint changes never reuse a saved key automatically; compatible token parameters and redacted errors support different providers. Opt-in persistence stores keys in plaintext on the server.
- Cute ocean interface with six persistent views, blue/lilac/mint/pink gradients, rounded cards, keyboard and history navigation, desktop/tablet/mobile layouts and reduced-motion support.
- AI-generated 3D whale/starfish artwork delivered as a transparent 143 KiB WebP; preview, artwork documentation and bilingual README stay in sync. All assets ship locally in the deployment package.
- Fix wrapped chart legends, preserve diagnostic trial plots across view changes and show completed tasks correctly. Example prompts fill the input for review before sending.
- Release smoke checks now verify the application version, packaged ocean/model-settings assets and model configuration endpoint alongside existing experiment, diagnostic and restart checks. Schema 1 and algorithm 0.2.0 remain unchanged.

新增页面内模型 API 配置，统一发布海洋 UI、AI 鲸鱼插画与图表/任务提示修复。升级前停止服务并备份整个 `data/`；若启用“记住配置”，备份包含明文 Key，需妥善保护。本地工具链仍无需 Key。

## v0.2.6   2026-10-06

- Diagnostic laboratory with relative-time STFT/PSD, linked waveform and interval selection, explicit resolution, edge padding and bounded display grids.
- Six seeded fault types, editable intervals, blind truth protection and reveal-only typed interval precision/recall/F1. Detectors use observations only.
- Evidence cards with alternative interpretations; local notch, median, detrend and interpolation trials show interval energy/error and preserve raw observations. Stale trials cannot be adopted.
- Durable diagnostic tasks, chat diagnosis, snapshot/package round trips and standalone diagnostic HTML reports. Old schema 1 / algorithm 0.2.0 snapshots remain readable.
- 16 diagnostic acceptance tests, SciPy PSD reference checks, maximum-size input, browser flow and deployment/restart coverage.

新增“信号诊断实验室”：时频定位、故障盲测和可验证处理建议。检测为启发式特征提示；频带能量降低不等于真实信号恢复。升级前备份整个 data/。

## v0.2.5   2026-10-05

- CSV/TXT import wizard with preview, selectable time/signal columns, time-unit conversion, source provenance, and row/column diagnostics. Invalid rows are never silently discarded by the wizard.
- Read-only comparison of 2–4 saved results with shared-axis waveform/spectrum plots, full-sample metrics, parameters and portable HTML reports. Scores are only compared for matching inputs, references, goals and scoring versions.
- Task history, queue state and cooperative cancellation with current-state rollback. Fair per-session dispatch prevents blocked sessions from occupying all workers.
- Automatic idle-session eviction and reload, storage usage, and confirmed cleanup of unreferenced sample arrays with preview revalidation and save/load locking.
- Three-step navigation, collapsible management panels, compact numeric inputs and improved mobile spacing.
- Existing experiment schema and algorithm version remain unchanged. Task database migration preserves results; downgrades require restoring a pre-upgrade backup.

新增数据导入向导、跨实验对比、任务取消和存储管理。旧快照和 ZIP 可继续使用；升级前备份整个 data/。

## v0.2.1   2026-10-05

- Search saved experiments by name; rename or delete a selected snapshot with deletion confirmation. Current data and other snapshots remain intact.
- Preserve complete names containing `   `, validate duplicate/rename names consistently, and clear stale chat when restoring an empty history.
- Reuse the current signal after running/restoring; generation parameters are disabled in comparison-only mode to prevent accidental regeneration.
- Keep progress streaming after the 256-event replay buffer wraps and drain final tool events before completion.
- Allow retries to switch synchronous/asynchronous transport without duplicate execution; preserve v0.2.0 task replay and protect the internal operation identifier.
- Separate application and algorithm versions: existing v0.2.0 snapshots, autosaves and ZIPs remain readable without resetting the database.
- Release verification selects its archive from configuration instead of a hard-coded version.

新增快照搜索、重命名和删除，修复名称截断、旧聊天残留、比较时误生成信号及长任务进度中断。应用版本更新为 0.2.1，保存格式仍为 schema 1 / algorithm 0.2.0；升级前备份整个 data/。

## v0.2.0   2026-10-02

- Persistent experiment workbench with named snapshots, duplication, automatic recovery, and portable ZIP import/export.
- Full-resolution CSV, standalone HTML reports and versioned parameter/data manifests with SHA-256 validation.
- Sine, impulsive-noise and AR(1) templates, a parameter panel and three comparison goals.
- Method-neutral score breakdowns, search timings and explicit no-reference diagnostics; removed the hybrid-only score bonus.
- FastAPI/Uvicorn replaces the legacy `cgi` server. Bounded tasks, durable request IDs, per-session serialization and actual execution progress prevent duplicate retry work.
- Extrema-preserving plotting, split frontend assets, input/resource limits and bounded parameter searches.
- Windows/Linux Python 3.12–3.14 clean-install matrix, Docker restart persistence checks and 540 fixed-seed numerical benchmark cases.

实验从一次性对话升级为可保存、可恢复、可导出的工作台。保存格式为 schema 1 / algorithm 0.2.0；旧版尚无持久化实验格式。

## v0.1.0   2026-09-30

First public release of Diting, the Random Signal Agent for the UESTC Random Signals course.

- Conversational Web interface with simulated signals, CSV/TXT upload, and microphone audio processing.
- Six preprocessing methods, automatic parameter comparison, time/frequency features, AR models, Welch spectra, and residual analysis.
- Fixed-seed experiment data and a static online preview.
- English and Chinese README, screenshots, walkthrough, and MIT License.
- Input validation fixes for malformed requests, invalid samples, CSV time axes, and encoded file paths; corrected spectrum and shared-axis rendering.
- Python 3.12 deployment package with pinned NumPy, checksums, clean-install checks, and Docker Compose health checks.

首个公开版本，包含完整信号分析工具链、双语说明与部署材料。支持本地 Python 服务和 Docker Compose；GitHub Pages 提供实验预览。
