# 🌊 v0.5.5 波形收发与多平台通信实验

从一个可直接运行的实验开始。在 **通信原理实验室 → 开发板 → 积木与源码** 选择「双板完整基带接收机」，点击 **Build** 和 **Run**。在 **在线实验** 中选择 **电脑参考**，再到 **数据观察** 比较 I/Q 波形、同步位置和均衡前后的星座。选中积木可跳到生成的源码，双板项目分别提供发送端和接收端文件。

## 🧩 十个实验

| 示例 | 默认配置 | 观察与操作 |
| --- | --- | --- |
| 单板 PWM 与 ADC 回环 | Pico，BPSK | 对照发送与采集的 I/Q 曲线，改变 PWM 摆幅，查看削顶采样数 |
| 双板 QPSK 符号同步 | Pico → Pico W，每符号 6 点 | 查看训练序列的相关峰、锁定阈值和同步采样序号 |
| 板端频偏与载波恢复 | 相偏 66°，频偏 0.75 Hz | 对比恢复前后的星座和频偏估计 |
| 回波与自适应均衡 | 回波系数 0.35，5 抽头 | 扫描回波系数，对比均衡前后误差矢量幅度 EVM |
| 双板完整基带接收机 | Pico → Pico W，QPSK | 沿同步、载波恢复、均衡、判决、Hamming 译码、CRC 校验逐步查看 |
| Wi-Fi UDP 无线收发 | Pico W → ESP32-S3，端口 49550 | 看每帧数据报的交付和确认 |
| 蓝牙 BLE 分片与确认 | ESP32-S3 → Pico W，实验组 1 | 选择丢失确认，观察超时、重传与重复帧去重 |
| 外置无线模块透传 | Pico → ESP32-S3 | 核对串口参数、模块信道和双向探测结果 |
| STM32 与 Pico 交叉收发 | Nucleo F446RE → Pico W | 对照 C++ 和 MicroPython 的帧序号、业务数据和 CRC |
| Arduino 与 STM32 双板传输 | Nano ESP32 → Nucleo F446RE | 分别构建两个 C++ 工程，核对收发角色与确认帧 |

## 〰️ 从电压到符号

| 板型 | 发送 PWM I / Q | 接收 ADC I / Q | 语言 |
| --- | --- | --- | --- |
| Pico、Pico W | GP14 / GP15 | GP26 / GP27 | C++、MicroPython |
| ESP32-S3 N8 | GPIO4 / GPIO5 | GPIO1 / GPIO2 | C++、MicroPython |

每路 PWM 串联一个 1 kΩ 电阻再接对应的 ADC，采样端用 100 nF 电容接地。I、Q 各用一组元件，双板共地。单板回环使用同一块板的输出和采样引脚。两路空闲占空比为 50%。引脚和接口可查阅 [RP2 PWM 与 ADC](https://docs.micropython.org/en/latest/rp2/quickref.html)、[ESP32 PWM 与 ADC](https://docs.micropython.org/en/latest/esp32/quickref.html) 和 [ESP32-S3 引脚表](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/peripherals/gpio.html)。

- **PWM 输出与 ADC 采集** 选择单板或双板，符号速率 20 至 100 Baud，每符号 4、6 或 8 点，摆幅 20% 至 75%。帧长为（数据符号数 + 35）乘每符号采样点数，最多 800 个复数采样点。电脑参考模拟占空比量化、RC 低通和 ADC 量化。板端以 ADC 输入作为接收数据。相偏、频偏、单符号回波和加噪都在采集后按参数施加，60 dB 关闭加噪。
- **板端符号同步** 比较已知训练符号与各候选起点的差分相关度。调节 20% 至 95% 的锁定阈值，观察本帧是否锁定。
- **板端载波恢复** 用两段重复的 16 符号训练序列估计频偏，再补偿相位与增益。设置频偏绝对值小于符号速率的 1/32。
- **板端自适应均衡** 选择 3、5 或 7 个抽头，步长 0.05 至 1。用归一化最小均方算法训练滤波器，再用固定系数恢复数据符号。

「双板完整基带接收机」默认从 32 位 PN 序列开始，附加 16 位 CRC 后得到 48 位，Hamming(7,4) 编码输出 84 位，QPSK 映射为 42 个数据符号。加上训练和保护区，50 Baud、每符号 4 点时共 308 点。默认电脑参考的均衡前 EVM 为 40.26%，均衡后为 4.73%，32 个信息位全部恢复。修改信噪比后可用相同信源复跑。

## 📶 无线链路

在板间传输积木中选择介质。两块板各保留一条 USB 控制连接，用于配置、启动和结果回读。连接自检先配置接收端，再连接发送端。电脑参考比较帧交付、差错和重传，吞吐率和确认往返时间在板端运行后读取。

- **Wi-Fi UDP** 两端选择 Pico W 或 ESP32-S3 的 MicroPython，接入同一局域网。在下载的每端工程中把 `rs_wifi.example.json` 复制到个人目录，填写 `ssid`、`password` 和对端 IPv4 地址 `peer`。安装 `python -m pip install mpremote`，在各端目录执行类似 `python upload_wifi.py COM5 D:\private\tx.json` 的命令，再部署 `main.py`。分享工程时使用空白模板。详见随工程导出的 `RADIO.md` 和 [MicroPython 无线网络接口](https://docs.micropython.org/en/latest/library/network.WLAN.html)。
- **BLE GATT** 两端同样选用上述 MicroPython 无线板。接收端广播，发送端按 1 至 255 的组号连接，每片携带至多 17 字节数据。接收端重组并验证完整帧，再回传确认。可对照 [MicroPython 蓝牙接口](https://docs.micropython.org/en/latest/library/bluetooth.html)。
- **外置无线模块** 各端串口 TX 接本侧模块 RX，RX 接模块 TX，并共地。两模块使用相同的无线信道、空中速率和透传模式。串口速率与积木配置一致。

## 🔌 新增 C++ 目标

在运行工作台的环境安装 PlatformIO Core，确保 `platformio --version` 可用。在 **积木与源码** 选择目标，生成源码后可在工作台构建，也可解压工程后分别在含 `platformio.ini` 的目录执行 `platformio run`。首次构建会下载相应工具链。

| 板型 | 板间 TX / RX | USB 控制与写入 |
| --- | --- | --- |
| STM32 Nucleo F446RE | D8 (PA9) / D2 (PA10) | ST-LINK 虚拟串口，921600，OpenOCD |
| Arduino Nano ESP32 | D8 (GPIO17) / D9 (GPIO18) | USB CDC，115200，DFU |
| Pico、Pico W | GP0 / GP1 | 沿用 Pico SDK 或 MicroPython |
| ESP32-S3 N8 | GPIO17 / GPIO18 | 沿用 ESP-IDF 或 MicroPython |

新目标支持单板在线数字基带、双板 UART 和外置串口透传。双板直连时两组 TX 与 RX 交叉接线，双板共地。依次核对目标、端口和工程标识，写入对应角色的固件，运行连接自检，再观察数据交付和反向确认。Windows 下建议将 STM32 工具链放在英文路径。板型配置见 [Nucleo F446RE](https://docs.platformio.org/en/latest/boards/ststm32/nucleo_f446re.html) 和 [Arduino Nano ESP32](https://docs.platformio.org/en/latest/boards/espressif32/arduino_nano_esp32.html)。

## 🧪 验收

软件验证覆盖浏览器操作、电脑参考、生成程序联测、无线分片与丢包重传。固件验证包括交叉编译和使用模拟外设运行 MicroPython 程序。实体板接线、烧录、模拟波形质量、无线距离及吞吐率留待真板验收。
