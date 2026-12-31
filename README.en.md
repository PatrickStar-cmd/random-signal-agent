<div align="center">

[简体中文](README.md)　**English**

[![Diting  Random Signal Agent  Whale probe and QPSK constellation](docs/images/diting-banner.png)](https://patrickstar-cmd.github.io/random-signal-agent/)

[![Release](https://img.shields.io/github/v/release/PatrickStar-cmd/random-signal-agent?style=flat-square)](https://github.com/PatrickStar-cmd/random-signal-agent/releases/latest)
[![Python 3.12–3.14](https://img.shields.io/badge/Python-3.12%E2%80%933.14-3776AB?style=flat-square&logo=python&logoColor=white)](RELEASE.md)
[![Deployment checks](https://github.com/PatrickStar-cmd/random-signal-agent/actions/workflows/validate-deployment.yml/badge.svg?branch=main)](https://github.com/PatrickStar-cmd/random-signal-agent/actions/workflows/validate-deployment.yml)
[![MIT License](https://img.shields.io/badge/License-MIT-22C55E?style=flat-square)](LICENSE)

</div>

# Diting  Random Signals and Communications Lab

**Describe a noisy signal, snap blocks together to build a receiver, and follow the whale to the first bit error.**

Diting brings the Random Signals and Communication Principles courses at UESTC into one workspace. Start with a recording or a blank canvas. Save your parameters and random seed so a classmate can repeat the experiment, inspect a decision, or test a different receiver.

[🌊 Preview](https://patrickstar-cmd.github.io/random-signal-agent/)　[📦 Download v0.7.1](https://github.com/PatrickStar-cmd/random-signal-agent/releases/download/v0.7.1/random-signal-agent-v0.7.1-deploy.zip)　[🚀 Quick start](#en-quick-start)　[🧪 Lab examples](https://github.com/PatrickStar-cmd/random-signal-agent/releases/download/v0.7.1/random-signal-agent-v0.7.1-lab-examples.zip)　[📖 Lab guide](工程文件/代码/docs/communications-lab.md)　[Changelog](CHANGELOG.md)

[**254** blocks](#en-communications)　[**165** presets](#en-experiments)　[**22** instruments](#en-instruments)　[**12** courses](工程文件/代码/docs/communications-v0412.md#-12-个完整课程)　[**43** board presets](#en-boards)

<a id="en-interface"></a>

![The whale probe follows bit 5 through a 2 dB QPSK link to the decision sample on the constellation](docs/images/communications-v062-trace.png)

**Start with bit 5.** The transmitter sent a 1. The receiver delivered a 0. [Run the same project](#en-bit) and find the first stage where the bit changed.

**🔬 v0.7.1 Simulation and hardware verification**  Both runs deliver all 32 bits correctly. Where do the signals first diverge? Replay one ADC trace through C++ and MicroPython, inspect QPSK decisions and Hamming correction, then bring a measured front-end model into Scratch. [Verification guide](工程文件/代码/docs/joint-v071.md)

**🌊 v0.7.0 Measured signals and underwater acoustics**  Fit a model to measured amplifier data, test it on a held-out trace and run it in Scratch. Compare rolling AR forecasts, inspect long I/Q captures or replay BPSK through a measured Mariana Trench channel in project 04. [Lab guide and public data](工程文件/代码/docs/measurements-v070.md)

**🧭 v0.6.6 Integrated experiments and lab workspace**  Open the buoy experiment at station 02. Compare QPSK with BPSK at the same symbol energy and follow the instrument cursor from a bit error to the received waveform. [Six design projects and lab guide](工程文件/代码/docs/capstone-v066.md)

[![Diting lab chart and experiment index](docs/images/capstone-v066-center.png)](工程文件/代码/docs/capstone-v066.md)

**🐳 v0.6.5 Experiment library and research assistant**  Open **知识库** and search for `QPSK BER < 1%` to find matching runs. Follow a citation to its lecture page or measurement. Explore [161 knowledge nodes and 12 research topics](工程文件/代码/docs/knowledge-v065.md), run a paired comparison and replay it from the saved seeds.

**🐙 v0.6.4 Blind fault diagnosis and classroom training**  Open **通信实验室 → 实训** for [12 troubleshooting exercises](工程文件/代码/docs/communications-v064.md). Mark an abnormal frame, add an equalizer and compare both constellations on the same recording. Instructors can publish variants and grade submissions against held-out samples.

**🧭 v0.6.3 Intelligent link analysis and autonomous reception**  In the communication lab, open **探究** to try [12 guided experiments](工程文件/代码/docs/communications-v063.md). Trace a miscorrection at bit 18, measure a two-path channel, map operating regions or turn an I/Q recording into an editable Scratch receiver.

<a id="en-quick-start"></a>
## 🚀 Quick start

Extract the [deployment ZIP](https://github.com/PatrickStar-cmd/random-signal-agent/releases/download/v0.7.1/random-signal-agent-v0.7.1-deploy.zip) or run `git clone https://github.com/PatrickStar-cmd/random-signal-agent.git`. Open a terminal in `工程文件/代码` inside the project directory. Use Python 3.12 through 3.14 or Docker Compose.

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-repro.txt
.\.venv\Scripts\python.exe server.py --host 127.0.0.1 --port 8000
```

<details><summary><strong>Linux and macOS</strong></summary>

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-repro.txt
.venv/bin/python server.py --host 127.0.0.1 --port 8000
```

</details>

<details><summary><strong>Docker Compose</strong></summary>

Copy the environment template on first use. In PowerShell, use `Copy-Item .env.example .env` for the first step.

```bash
cp .env.example .env
docker compose up -d --build --wait --wait-timeout 120
```

View logs with `docker compose logs --tail 100` and stop the service with `docker compose down`. See the [deployment guide](工程文件/代码/DEPLOY.md).

</details>

Open the [signal workspace](http://127.0.0.1:8000/) or [communications lab](http://127.0.0.1:8000/#communicationsPanel). Simulation, analysis and the lab planner run locally. [External model access](#en-configuration) is optional.

<a id="en-features"></a><a id="en-first-experiment"></a>
## 🌊 01  Analyze random signals

In the signal workspace (信号工作区), select command mode (命令式交互). Send these two prompts separately. The first generates eight seconds of an 8 Hz sine wave with Gaussian noise at 200 Hz and seed 42. The second applies a moving average and analyzes the waveform and spectrum. Find the spectral peak, then zoom in to compare the input and filtered waveforms.

> 采集一段 8 秒、采样率 200Hz、主频 8Hz 的正弦信号加高斯噪声，随机种子 42

> 使用滑动平均预处理并分析时域和频域特征

![The signal workspace shows the conversation, a noisy sine wave, a robust moving average and the spectrum](docs/images/diting-signal.png)

- **Bring your own samples.** Select time and signal columns in CSV or TXT files, or record audio. Inspect statistics, FFT peaks, correlations, Welch spectra and autoregressive models.
- **Compare six filters.** Agent mode evaluates a robust moving average, median filter, exponential smoothing, FFT low-pass filter, hybrid enhancement and Kalman filtering. Change the objective to see how noise suppression, waveform fidelity or transient preservation affects the ranking.
- **Locate a fault.** In the diagnostic lab, isolate an interval on the STFT plot. Try a blind diagnosis, reveal the injected fault and check the effect of your treatment.
- **Keep the evidence.** Overlay two to four snapshots. Export an HTML comparison, a [signal analysis PDF](docs/report-example.pdf) or a ZIP you can reopen.

<a id="en-communications"></a>
## 🧩 02  Build a link with Scratch-style blocks

Drag a random bit source onto the canvas. Add a QPSK modulator, an additive white Gaussian noise channel and a QPSK demodulator. Set transmit Es/N₀ to 4 dB. Click **🔨 Build** to check the connections, then **▶ Run**. Select the channel to see its constellation in the whale probe.

![Drag in a source, connect the QPSK blocks, edit the noise setting and run the link](docs/images/diting-build.gif)

**Source → Transmit processing → Modulation → Channel → Demodulation → Receive processing → Sink**

| Category | Count | Examples |
| --- | ---: | --- |
| 🎲 Sources | 12 | Random bits, PN sequences, text, audio, grayscale images, files, I/Q recordings |
| 🔀 Transmit processing | 53 | PCM, Huffman and line coding, error correction, interleaving, packetization, spreading, precoding |
| 📡 Modulation | 26 | AM, DSB-SC, SSB, VSB, FM, PM, PAM, PSK, QAM, OFDM |
| 🌊 Channels | 42 | Attenuation, additive noise, intersymbol interference, carrier offset, clock drift, fading, multipath, echoes |
| 🎛️ Demodulation | 49 | Matched filtering, synchronization, carrier recovery, pilot estimation, equalization, hard and soft decisions |
| 🔄 Receive processing | 72 | Deinterleaving, decoding, reconstruction, diversity combining, MIMO detection, range and velocity estimation |

The canvas includes a fixed sink. Drag probes 1 through 4 onto different stages for a side-by-side view. Click the flag or press `Ctrl+Enter` to build and run in one step.

<details><summary>Browse all 254 block identifiers</summary>

Search by identifier or abbreviation in the toolbox. Double-click a block to edit its full settings. [Parameter guide](工程文件/代码/docs/communications-lab.md#积木与参数)

**Sources (12)**　`random_bits` `bit_pattern` `text` `sine` `square` `gaussian` `pn_bits` `audio_source` `image_source` `file_source` `discrete_source` `iq_source`

**Transmit processing (53)**　`pcm_encode` `repeat_encode` `hamming_encode` `conv_encode` `interleave` `line_nrz_unipolar_encode` `line_nrz_polar_encode` `line_rz_unipolar_encode` `line_rz_polar_encode` `line_diff_encode` `line_ami_encode` `line_manchester_encode` `line_miller_encode` `line_cmi_encode` `line_hdb3_encode` `crc_append` `scramble` `compand_encode` `dpcm_encode` `delta_encode` `ldpc_encode` `puncture` `board_rrc` `board_button` `huffman_encode` `bch_encode` `rs_encode` `adpcm_encode` `packet_encode` `tx_mimo_tracking` `tx_mimo_ofdm` `tx_ofdma` `tx_fhss` `tx_array` `tx_mrt` `tx_svd` `tx_dft_spread` `tx_scfdma` `tx_pa_probe` `tx_dpd_fit` `tx_dpd` `tx_memory_pa` `tx_identified_model` `tx_burst_preamble` `tx_mlse_frame` `tx_self_frame` `tx_isac_ofdm` `tx_dsss` `tx_simo` `tx_alamouti` `tx_mimo` `polar_encode` `turbo_encode`

**Modulation (26)**　`mod_bpsk` `mod_qpsk` `mod_qam16` `mod_am` `mod_dsb` `mod_ssb` `mod_vsb` `mod_fm` `mod_pm` `mod_baseband` `mod_pam` `mod_ook` `mod_fsk2` `mod_dbpsk` `mod_dqpsk` `mod_msk` `mod_gmsk` `tx_rrc` `tx_frame` `tx_pilots` `tx_ofdm` `mod_psk8` `mod_qam64` `mod_qam256` `tx_pa` `tx_clip_filter`

**Channels (42)**　`ideal` `uart_loopback` `uart_link` `awgn` `analog_awgn` `attenuation` `phase_shift` `dropout` `sample_awgn` `lowpass_channel` `bandlimited_awgn` `bandpass_channel` `ac_coupling` `isi_channel` `timing_offset` `clock_drift` `frequency_offset` `phase_noise` `sample_delay` `complex_awgn` `complex_multipath` `rayleigh` `rician` `time_multipath` `burst_noise` `iq_imbalance` `dc_offset` `adc` `narrowband` `wave_link` `spatial_dynamic` `spatial_multipath` `ofdma_channel` `array_channel` `array_interference` `burst_clock` `tdl_channel` `frame_stream_channel` `isac_echo` `isac_echo_multi` `dsss_multipath` `spatial_channel`

**Demodulation (49)**　`demod_bpsk` `demod_qpsk` `demod_qam16` `demod_am` `demod_dsb` `demod_ssb` `demod_vsb` `demod_fm` `demod_pm` `demod_baseband` `demod_pam` `soft_bpsk` `soft_qpsk` `soft_qam16` `demod_ook` `demod_fsk2` `demod_dbpsk` `demod_dqpsk` `demod_msk` `demod_gmsk` `rx_matched` `rx_timing` `rx_frame` `rx_frequency` `rx_carrier` `rx_equalizer` `rx_cma` `rx_pilots` `rx_ofdm` `rx_complete` `rx_agc` `rx_noise_estimate` `resample` `rx_fse` `rx_ofdm_frequency` `rx_ofdm_tracking` `demod_psk8` `soft_psk8` `demod_qam64` `soft_qam64` `demod_qam256` `soft_qam256` `rx_iq` `rx_dc` `rx_notch` `rx_capture_tune` `rx_capture_clock` `rx_capture_equalize` `rx_capture_analog`

**Receive processing (72)**　`repeat_decode` `hamming_decode` `bit_flip` `conv_decode` `deinterleave` `pcm_decode` `line_nrz_unipolar_decode` `line_nrz_polar_decode` `line_rz_unipolar_decode` `line_rz_polar_decode` `line_diff_decode` `line_ami_decode` `line_manchester_decode` `line_miller_decode` `line_cmi_decode` `line_hdb3_decode` `crc_check` `descramble` `compand_decode` `dpcm_decode` `delta_decode` `ldpc_decode` `conv_soft_decode` `depuncture` `board_frame` `board_clock` `board_dc` `board_agc` `board_iq` `board_fir` `board_match` `board_sync` `board_carrier` `board_equalizer` `board_led` `board_errors` `huffman_decode` `bch_decode` `rs_decode` `adpcm_decode` `packet_decode` `rx_mimo_zf_sic` `rx_mimo_mmse_sic` `rx_mimo_tracking` `rx_mimo_ofdm` `rx_ofdma` `rx_hop_sync` `rx_dehop` `rx_mimo_lmmse` `rx_mimo_kalman` `rx_mimo_soft` `rx_array_conventional` `rx_array_mvdr` `rx_array_svd` `rx_scfdma` `rx_dft_despread` `rx_burst_sync` `rx_mlse` `rx_music` `rx_music_mvdr` `rx_self_frame` `rx_isac_ofdm` `rx_code_acquire` `rx_despread` `rx_rake` `rx_selection` `rx_mrc` `rx_alamouti` `rx_mimo_zf` `rx_mimo_mmse` `polar_decode` `turbo_decode`

</details>

<a id="en-experiments"></a>
## 🔬 03  Explore advanced communications

Open the experiment library (实验库) and start with one of 165 presets. Change one parameter at a time and compare the results on the same input.

| Question | Experiment |
| --- | --- |
| Why does the eye close? | Vary [baseband bandwidth and ISI](工程文件/代码/docs/baseband-coding.md). Compare pulse shaping, matched filtering and sampling instants. |
| Which receiver recovers faster? | Share a transmitter and channel between [NLMS and DFE branches](工程文件/代码/docs/communications-v0411.md). Explore Gardner timing recovery, LMS, RLS and MLSE. |
| What does error correction cost? | Compare Hamming, BCH, convolutional, LDPC, Polar and Turbo codes using BER and throughput together. |
| How does OFDM handle multipath? | Change the cyclic prefix and pilot spacing. Inspect the [resource grid and per-subcarrier error](工程文件/代码/docs/communications-v045.md). |
| How do antennas separate streams? | Compare [multiplexing and diversity](工程文件/代码/docs/communications-v048-wireless.md), MIMO-OFDM, MUSIC angle estimates and MVDR nulls. |
| What happens after a lost frame? | Change loss and feedback conditions in a [closed-loop link](工程文件/代码/docs/communications-v048-closedloop.md). Compare ARQ, HARQ and adaptive modulation and coding. |
| Can the same waveform sense a target? | Read range and Doppler from the [sensing experiment](工程文件/代码/docs/communications-v0411.md) and locate targets with 2D CA-CFAR. |

[Guides by topic](工程文件/代码/docs/communications-lab.md#按实验主题查找指南)　[Courses and project export](工程文件/代码/docs/communications-v0412.md)　[Breakpoints and debugging](工程文件/代码/docs/communications-v049-experiments.md)

## 🐳 04  Plan an experiment with Diting

Open the lab assistant (实验助手) and select the local planner (本地规划). Paste the request below for Hamming-coded QPSK over AWGN at 2 dB. Check the proposed blocks and settings, then choose Apply and run (应用并运行).

> 搭建一个采用 Hamming 编码和 QPSK 调制的通信系统，经过高斯白噪声信道，信噪比设置为 2 dB。

![The assistant previews seven blocks, runs the approved project and shows BER and the constellation](docs/images/diting-assistant.gif)

Send **追踪误码** to trace a bit or **验证故障原因** to test the effect of noise with a fixed source. Import `projects/05-phase-noise.json` from the [examples](https://github.com/PatrickStar-cmd/random-signal-agent/releases/download/v0.7.1/random-signal-agent-v0.7.1-lab-examples.zip) to test the combined effects of a phase shift and noise. Compare error counts, throughput, frame duration and output array size for each change.

The optimization page lets you choose search ranges, constraints and objectives. Save Pareto candidates, compare two projects on paired seeds and verify the chosen settings on independent seeds.

<a id="en-instruments"></a>
## 📟 05  Measure up to four channels

Connect the received signal to A and the transmit reference to B. This 16-QAM example uses 1,024 samples at 4,096 Hz. Six views share the same observation window.

![Synchronized 16-QAM waveform, Welch spectrum, constellation, eye diagram, STFT and noise distribution](docs/images/diting-instruments.png)

| Task | Instruments |
| --- | --- |
| Generate and capture | Signal generator, digital oscilloscope, logic analyzer |
| Inspect time and frequency | Spectrum, time-frequency, correlation and filter analyzers |
| Assess reception | Constellation, eye diagram and modulation analyzers, bit error rate tester |
| Isolate impairments | Channel, synchronization and noise analyzers |
| Measure vectors and channels | Vector signal analyzer, network analyzer, channel sounder and phase noise analyzer |
| Check timing and linearity | Jitter analyzer, distortion analyzer, frequency counter and protocol analyzer |

Trigger on a level crossing, decision error or loss of lock. Use two cursors to measure timing. Freeze the capture to change instruments or save the window in the notebook. [Measurement walkthrough](工程文件/代码/docs/communications-v063-instruments.md)

<a id="en-boards"></a>
## 🔌 06  Generate code for development boards

The 165 presets include **43 board examples**. Code generation covers 49 block types including the sink. Choose a board and language, click a block to locate its source code, then check the desktop reference before deploying and reading back data.

![Pico project with a 32-bit PRBS9 source, BPSK and a PWM to ADC link next to the desktop reference waveforms](docs/images/diting-board.png)

| Board | Languages | Experiments |
| --- | --- | --- |
| Raspberry Pi Pico | C++, MicroPython | Single board, UART loopback, dual-board UART, PWM and ADC, external serial radio |
| Pico W, ESP32-S3 | C++, MicroPython | The same experiments plus Wi-Fi UDP and BLE |
| STM32 Nucleo F446RE, Arduino Nano ESP32 | C++ | Single board, dual-board UART, external serial radio |

The v0.7.1 checks covered source generation, Build and desktop Run for all 43 examples. C++ firmware builds covered five boards and MicroPython bytecode compilation covered three. Physical flashing, wiring and capture tests are pending.

[Bit readback](工程文件/代码/docs/communications-v051.md)　[Continuous transfer](工程文件/代码/docs/communications-v053.md)　[Waveforms](工程文件/代码/docs/communications-v055.md)　[Standalone operation](工程文件/代码/docs/communications-v056.md)

## 📖 07  Keep a lab notebook

Save a run at **2 dB** and another at **10 dB**. Compare constellations and BER on facing pages. Circle a decision point, draw an arrow or add a note. Double-click the plot to return to the original experiment.

![Facing pages with an annotated constellation and a controlled diagnosis of the same link](docs/images/communications-v062-notebook.png)

- **Replay a frame.** Explore histograms, box plots and cumulative distributions from a paired study. Select the worst frame and rerun its seed.
- **Follow the evidence.** Select 1 to 12 records and ask Diting about the results. Each figure number leads back to its observation.
- **Edit the report.** Choose and revise the objective, theory, system, parameters, procedure, results, error analysis and conclusion. Export PDF, Word, Markdown or HTML.

<a id="en-results"></a>
## 🧪 08  Reproduce three experiments

### How much can a seven-sample window improve SNR?

The [mixed-noise experiment](docs/README.en.md) uses a random process with an 8 Hz component, sampled at 200 Hz for eight seconds with seed 42. The robust moving average raises SNR **from 2.859 dB to 4.781 dB**, a gain of 1.922 dB. To regenerate the data and preview page, run `.\.venv\Scripts\python.exe scripts/build_showcase.py` from the code directory on Windows or `.venv/bin/python scripts/build_showcase.py` on Linux and macOS.

![First second of the mixed-noise observation, clean reference and seven-point robust moving average](docs/images/diting-denoising.svg)

[Samples](docs/data/sample.csv)　[Reference and output](docs/data/reference.csv)　[Analysis](docs/data/result.json)　[Configuration](工程文件/代码/config/showcase.json)

<a id="en-bit"></a>
### Which of the 512 bits goes wrong first?

Extract the [examples](https://github.com/PatrickStar-cmd/random-signal-agent/releases/download/v0.7.1/random-signal-agent-v0.7.1-lab-examples.zip) and import `projects/02-low-snr.json` from the project menu (工程). Click **Build → Run → 追踪**. The project uses seed 42 and transmit Es/N₀ of 2 dB. The QPSK modulator feeds the AWGN channel directly.

![The whale follows bit 5 through seven stages and returns to the QPSK decision](docs/images/diting-trace.gif)

Hamming (7,4) maps 512 information bits to 896 coded bits, carried by 448 QPSK symbols. The demodulator makes **87 coded-bit errors**. After decoding, **29 information bits** are wrong. The first error is bit 5, carried by the second bit of QPSK symbol 5. See `analysis/03-bit-trace.json` in the examples for the full trace.

### How much energy does coding save at the same BER?

Import `projects/04-uncoded-qpsk.json`, open the adaptive experiment (自适应实验) and select coding gain for project A (工程 A 计算编码增益). Sweep Eb/N₀ from 0 to 10 dB, target a BER of 0.01 and start at seed 42. Reserve 10 of the 120 runs for independent verification. Keep the other defaults. Per-point results are in `analysis/02-adaptive.json`.

| Scheme | Estimated Eb/N₀ threshold | Gain over uncoded |
| --- | ---: | ---: |
| Uncoded | 4.75 dB | Baseline |
| Hamming (7,4) | 4.16 dB | 0.59 dB |
| Convolutional | 3.63 dB | 1.12 dB |

[Simulation curves](工程文件/代码/docs/v062-adaptive.png)　[Paired trials and verification](工程文件/代码/docs/communications-v062.md)　[Projects and raw measurements](https://github.com/PatrickStar-cmd/random-signal-agent/releases/download/v0.7.1/random-signal-agent-v0.7.1-lab-examples.zip)

<a id="en-workflow"></a>
## 🏗️ Architecture

```mermaid
flowchart TD
    UI["Diting web workspace"] --> API["FastAPI service"]
    API --> S["Signal analysis and filtering"]
    API --> C["Block compiler and link simulator"]
    C --> I["Probes and instruments"]
    C --> B["Board code generation and readback"]
    S --> R["Snapshots and analysis reports"]
    I --> N["Observations and lab notebook"]
    B --> N
```

<a id="en-configuration"></a><a id="en-troubleshooting"></a>

<details><summary><strong>Model setup, data import and troubleshooting</strong></summary>

- **Models.** In 模型与设置, choose a service and model, then click 测试并应用 to test and apply. Remembering the configuration stores the key in plain text in `data/model-settings.sqlite3`. [Model setup](工程文件/代码/docs/model-api-setup.md)
- **Data.** Import observations from UTF-8 CSV or TXT. Reference-based SNR uses a clean signal. See the [paired data](docs/data/reference.csv) for an example. Use localhost or HTTPS for microphone access.
- **Ports.** If 8000 is busy, start the server with `--port 8001` and open [port 8001](http://127.0.0.1:8001/). The online preview shows saved results. Run the local service for interactive experiments.

</details>

<a id="en-documentation"></a>
## 📚 Documentation and project history

[Developer guide](工程文件/代码/README.md)　[Settings and logs](工程文件/代码/docs/exec.md)　[Algorithms](工程文件/代码/docs/principle.md)　[Verification](工程文件/代码/docs/review.md)　[Installation](RELEASE.md)

Diting grew from [block programming in v0.4](工程文件/代码/docs/communications-v0412.md) to [board experiments in v0.5](工程文件/代码/docs/communications-v056.md) and [assisted analysis and autonomous reception in v0.6](工程文件/代码/docs/communications-v063.md). See the [changelog](CHANGELOG.md) for individual releases and upgrade notes.

<a id="en-contributing"></a>
## 🤝 Contribute

[Open an issue](https://github.com/PatrickStar-cmd/random-signal-agent/issues) with your project, seed, steps and expected result, or [submit a pull request](https://github.com/PatrickStar-cmd/random-signal-agent/pulls). For a new algorithm, include a comparison on the same input.

Released under the [MIT License](LICENSE).
