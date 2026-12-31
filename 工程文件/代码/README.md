# 🐳 谛听  开发与运行

[项目首页](../../README.md)　[通信原理实验室](docs/communications-lab.md)　[实测信号与水声通信](docs/measurements-v070.md)　[综合设计实验](docs/capstone-v066.md)　[实验知识库](docs/knowledge-v065.md)　[部署与升级](../../RELEASE.md)　[更新日志](../../CHANGELOG.md)

这里是 Web 应用的运行目录。FastAPI 提供 HTTP 和 SSE 接口，浏览器直接加载 `web/` 中的 HTML、CSS 与 JavaScript。信号计算、通信仿真与实验报告均可在本机完成。

## 快速运行

在 `工程文件/代码` 打开终端，使用 Python 3.12、3.13 或 3.14。下列命令创建独立环境并安装[固定版本依赖](requirements-repro.txt)。

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-repro.txt
.\.venv\Scripts\python.exe server.py --host 127.0.0.1 --port 8000
```

**Linux 与 macOS**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-repro.txt
.venv/bin/python server.py --host 127.0.0.1 --port 8000
```

打开 [信号工作区](http://127.0.0.1:8000/) 或 [通信实验室](http://127.0.0.1:8000/#communicationsPanel)。在 [健康检查](http://127.0.0.1:8000/api/health) 查看服务状态。终端按 `Ctrl+C` 停止服务。

## 功能概览

🔬 [仿真与实物联合验证](docs/joint-v071.md)从同一帧采样定位首处差异，切换桌面 C++ 和 MicroPython 接收，校准采样时钟，将前端模型带回 Scratch。

🧭 [实验中心](docs/capstone-v066.md)按海图索引 219 项资源。在 6 套综合设计中，使用 Scratch 画布、联合仪器、复验和项目手册完成设计与课堂提交。

| 调试目标 | 操作与参考 |
| --- | --- |
| 📈 信号处理 | 用[固定种子示例](../../docs/README.md)复现时域、频谱、功率谱和滤波指标。导入 CSV、TXT 或在本机录音，用快照比较处理方法。 |
| 🐙 实训 | 打开[盲测与教学实训](docs/communications-v064.md)，用仪器取证，维修接收链，批量评阅。 |
| 🧭 探究 | 进入 [v0.6.3 实验手册](docs/communications-v063.md) 运行 12 个综合实验，测量双径信道和可靠工作区间。 |
| 🧩 积木与仪器 | 按[通信实验指南](docs/communications-lab.md)搭建收发链路，查看逐级输出、误码、仪器采样与复验结果。 |
| 🔌 开发板 | 从[开发板工作台](docs/communications-v056.md)选择板型和语言，生成源码并先核对电脑参考。 |
| 📖 报告 | [信号分析 PDF](docs/pdf-report.md)支持处理历史与快照。[通信手册](docs/communications-v062.md)支持多次观测、图上批注及 PDF、Word、Markdown、HTML 导出。 |

## 配置外部 API

本地工具链可直接运行。使用模型辅助对话时，打开「模型与设置」，填入服务地址、模型名与密钥，点击「测试并应用」。会话管理和接口格式见[模型配置指南](docs/model-api-setup.md)。

要为服务设置默认模型，可将 [config/server.env.example](config/server.env.example) 复制为 `config/server.env`，填写 `RS_AGENT_LLM_BASE_URL`、`RS_AGENT_LLM_MODEL`、`RS_AGENT_LLM_API_KEY`。本机运行时将 `RS_AGENT_HOST` 设为 `127.0.0.1`。在激活虚拟环境后，使用对应的启动脚本读取配置。

| 环境 | 启动命令 | 配置与日志 |
| --- | --- | --- |
| Windows PowerShell | `.\scripts\start_server.ps1` | `config/server.env` 及 `logs/server/server.log` |
| Linux 与 macOS | `bash scripts/start_server.sh` | `config/server.env` 及 `logs/server/server.log` |
| Docker Compose | `docker compose up -d --build --wait --wait-timeout 120` | 首次将 [.env.example](.env.example) 复制为 `.env`，用 `docker compose logs` 查看日志 |

实验数据、上传文件和导出文件分别保存在 `data/`、`uploads/` 和 `outputs/`。单进程部署、HTTPS、systemd 与目录挂载见[部署说明](DEPLOY.md)。

## 项目结构

| 入口 | 职责 |
| --- | --- |
| [server.py](server.py)  [web/chat.html](web/chat.html) | 服务路由、任务流、页面入口与前端资源 |
| [dialogue_agent.py](src/dialogue_agent.py)  [llm_client.py](src/llm_client.py) | 信号分析对话、工具调用和模型接入 |
| [acquisition.py](src/acquisition.py)  [preprocessing.py](src/preprocessing.py)  [analysis.py](src/analysis.py)  [advanced_analysis.py](src/advanced_analysis.py) | 采集、滤波、时频特征和随机过程分析 |
| [communications.py](src/communications.py)  [communications.js](web/communications.js) | 积木目录、线性链路构建、执行与界面交互 |
| [communication_workbench_v0412.py](src/communication_workbench_v0412.py)  [communication_jobs.py](src/communication_jobs.py) | 工程执行、并行分支、实验工具与任务队列 |
| [communication_board_codegen.py](src/communication_board_codegen.py)  [board_templates](src/board_templates/) | 板端源码生成与固件模板 |
| [communication_bit_trace.py](src/communication_bit_trace.py)  [communication_analysis.py](src/communication_analysis.py)  [communication_instruments.py](src/communication_instruments.py) | 逐位追踪、配对与自适应实验、虚拟仪器 |
| [communication_notebook.py](src/communication_notebook.py)  [communication_conclusions.py](src/communication_conclusions.py) | 会话观测记录、依据图号起草与导出报告 |

## 验证改动

在同一目录另开终端，激活 `.venv`。测试依赖包含应用依赖和 PDF 解析工具。前端检查使用 Node.js，持续集成采用 Node.js 24。

```bash
python -m pip install -r requirements-test.txt
python -m unittest discover -s scripts -p "test_*.py"
node scripts/verify_communications_ui.js
```

服务启动后运行 `python scripts/smoke_deployment.py --base-url http://127.0.0.1:8000`。保持相同数据目录重启服务，再向该命令追加 `--check-persistence`，复查工程、分析记录和手册批注。前端检查与部署检查分别写入 `logs/communications-v0412/` 和 `logs/deployment/`。

[运行参数与日志](docs/exec.md)　[功能验收](docs/review.md)　[算法原理](docs/principle.md)　[部署验证工作流](../../.github/workflows/validate-deployment.yml)
