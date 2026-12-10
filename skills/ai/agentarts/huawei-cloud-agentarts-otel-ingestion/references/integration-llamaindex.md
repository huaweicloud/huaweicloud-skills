# LlamaIndex 接入观测

> 本文档属于 huawei-cloud-agentarts-otel-ingestion Skill，供 AI 助手按需加载。

LlamaIndex 是一个面向大模型应用开发的数据框架，提供 Agent 编排、Workflow、RAG 检索、工具集成等能力。通过华为云 AgentArts Python 探针接入后，可自动采集：

- Agent 执行链路（`invoke_agent`）：Agent 回合完整生命周期
- 推理步骤（`react step`）：每轮"模型推理 + 工具调用"
- LLM 调用（`chat`）：模型名、Token 用量、输入/输出、流式 TTFT/TBT
- 工具调用（`execute_tool`）：工具名、入参、返回结果、耗时
- 工作流执行链路（`workflow/execute_task`）
- RAG 检索链路：检索（`retrieve`）、嵌入（`embed step`）、合成（`synthesize`）

## 前提条件

- Python >= 3.9
- LlamaIndex >= 0.10.0（0.10.x ~ 0.11.x API 有差异，建议升级到 0.14.x）
- 探针初始化需在导入 LlamaIndex 前完成

费用说明：在 AgentArts 观测界面查看数据不收费；调用链数据上报到 APM（应用性能管理服务）按需计费，并有一定量的免费额度，超出后按实际使用量收费，详见 [APM计费说明](https://support.huaweicloud.com/price-apm2/apm_07_0019.html)。

## 接入步骤

> 以下安装与配置均为写操作，经用户确认后执行。

### 步骤 1：获取接入参数

登录 [AgentArts 智能体平台](https://console.huaweicloud.com/agentarts/)，在"观测与优化 > 观测 > 接入中心"选择 **LlamaIndex** 卡片，输入 Agent 名称并生成 APP Key，获取 agent-id / endpoint / token 等参数，以及 Input/Output 上报（内容采集）开关的取值。

### 步骤 2：下载探针文件

将以下文件下载到同一目录（如 `llama_probe_verify/`）：

| 文件 | 说明 |
| --- | --- |
| `huaweicloud_opentelemetry_instrumentation_llama_index-1.0.1-py3-none-any.whl` | 探针 wheel |
| `install.py` | 一键部署脚本（Windows / Linux 通用） |

下载地址前缀：`https://obs-apm2-cn-southwest-2.obs.cn-southwest-2.myhuaweicloud.com/PYTHON/version.26.11.30/`

Linux/macOS：

```bash
probe="https://obs-apm2-cn-southwest-2.obs.cn-southwest-2.myhuaweicloud.com/PYTHON/version.26.11.30/huaweicloud_opentelemetry_instrumentation_llama_index-1.0.1-py3-none-any.whl"
curl -fsSL -O "$probe"
curl -fsSL -O "https://obs-apm2-cn-southwest-2.obs.cn-southwest-2.myhuaweicloud.com/PYTHON/version.26.11.30/install.py"
```

Windows（PowerShell）：

```powershell
Invoke-WebRequest -Uri "https://obs-apm2-cn-southwest-2.obs.cn-southwest-2.myhuaweicloud.com/PYTHON/version.26.11.30/huaweicloud_opentelemetry_instrumentation_llama_index-1.0.1-py3-none-any.whl" -OutFile "huaweicloud_opentelemetry_instrumentation_llama_index-1.0.1-py3-none-any.whl"
Invoke-WebRequest -Uri "https://obs-apm2-cn-southwest-2.obs.cn-southwest-2.myhuaweicloud.com/PYTHON/version.26.11.30/install.py" -OutFile "install.py"
```

### 步骤 3：安装探针（一键部署）

```bash
python install.py --whl huaweicloud_opentelemetry_instrumentation_llama_index-1.0.1-py3-none-any.whl \
  --agent-id <agent_resource_id> \
  --endpoint <apm_endpoint> \
  --token <apm_token> \
  --content-capture true
```

| 参数 | 必选 | 说明 |
| --- | --- | --- |
| `--whl` | 是 | 探针 wheel 文件路径，请按实际获取的探针填写 |
| `--agent-id` | 是 | 智能体 ID |
| `--endpoint` | 是 | APM 数据上报地址 |
| `--token` | 是 | APM 接入凭证 Token |
| `--content-capture` | 否 | 是否采集 LLM 输入/输出内容，取值 true / false，默认 true |

脚本会安装探针与 `llama-index` 依赖，并生成 `~/.llama-index-metrics/config.json`（Windows：`C:\Users\<用户名>\.llama-index-metrics\config.json`）。

### 步骤 4：启动应用

三种方式任选其一，效果一致：

```bash
# 方式 1（推荐）：零代码侵入
opentelemetry-instrument python app.py

# Windows 需传虚拟环境内的 python（相对路径，按实际环境调整）
opentelemetry-instrument.exe .venv\Scripts\python.exe app.py
```

```python
# 方式 3：业务代码入口最前面手动初始化（需在 import llama_index 之前）
from opentelemetry.instrumentation.huawei_llama_index import auto_instrument
auto_instrument()
```

方式 2 为 `sitecustomize.py` + `PYTHONPATH`，适用于交互式场景。

### 步骤 5：验证

日志确认，探针运行日志位于：

- Windows：`C:\Users\<用户名>\.llama-index-metrics\data\logs\plugin-YYYY-MM-DD.log`
- Linux：`/home/<用户名>/.llama-index-metrics/data/logs/plugin-YYYY-MM-DD.log`

```bash
# 查看日志文件是否存在
ls ~/.llama-index-metrics/data/logs/plugin-*.log
# 确认数据上报是否成功
grep -E "export SUCCESS|export FAILED" ~/.llama-index-metrics/data/logs/plugin-*.log
```

日志中出现 `APM (Traces) export SUCCESS` 表示数据上报成功；搜索 OTEL_PROBE 关键字可确认探针是否已装配。

平台确认：登录 AgentArts 平台，在"观测与优化 > 观测"页面找到已接入的智能体，查看指标与会话数据。

## 配置参数说明

探针安装后，配置集中在 `config.json` 中（Windows：`C:\Users\<用户名>\.llama-index-metrics\config.json`，
Linux：`~/.llama-index-metrics/config.json`），由安装脚本 install.py 自动生成。内容采集开关在 features 段，
由安装参数 `--content-capture` 写入；其余接入配置在 otel 段，按 config.json otel 段 > 环境变量（同名 key）> 默认值的优先级读取。

| 配置项 | 所在段 | 说明 | 默认值 |
| --- | --- | --- | --- |
| `captureMessageContent` | features | 是否采集 LLM 输入/输出内容（对应安装参数 `--content-capture`）；设为 false 时不采集，隐私优先场景使用 | true |
| `agentarts_agentops_otel_agent_apm_enable` | otel | 是否启用 APM 调用链上报 | true |
| `agentarts_agentops_apm_exporter_endpoint` | otel | APM 数据上报地址（host:port 格式） | - |
| `agentarts_agentops_apm_token` | otel | APM 接入凭证 Token | - |
| `agent_resource_id` | otel | 智能体 ID，探针通过 `gen_ai.resource.id` span 属性上报，平台按智能体 ID 关联数据 | - |

## 示例代码

以下示例基于 LlamaIndex ReActAgent，包含工具调用和单轮问答，兼容 llama-index 0.14.x API。如果本机安装的是 0.10.x ~ 0.11.x，API 有差异（from_tools / chat），建议升级到 0.14.x：`pip install --upgrade llama-index`。

示例使用华为云 MaaS 服务提供的大模型接口，可登录 [MaaS服务控制台](https://console.huaweicloud.com/modelarts/#/model-studio/homepage) 创建 API Key。大模型配置由应用代码从环境变量读取，与探针无关，探针只监控应用发起的调用。运行前先设置环境变量：

macOS/Linux：

```bash
export MODEL_BASE="<MODEL_BASE_URL>"
export MODEL_KEY="<MODEL_API_KEY>"
export MODEL_NAME="deepseek-v4.1-flash"
```

Windows（PowerShell）：

```powershell
$env:MODEL_BASE="<MODEL_BASE_URL>"
$env:MODEL_KEY="<MODEL_API_KEY>"
$env:MODEL_NAME="deepseek-v4.1-flash"
```

将以下代码保存为 app.py：

```python
import asyncio
import os

from llama_index.core.agent.workflow import ReActAgent
from llama_index.core.llms import LLMMetadata
from llama_index.core.tools import FunctionTool
from llama_index.llms.openai import OpenAI


def search_product(keyword: str) -> str:
    """根据关键词搜索华为云产品信息"""
    products = {
        "ECS": "弹性云服务器，提供安全可靠、弹性伸缩的云服务器，支持多种规格按需选购",
        "RDS": "关系型数据库服务，支持 MySQL/PostgreSQL/SQL Server，提供高可用和自动备份",
        "OBS": "对象存储服务，海量、安全、高可靠的云存储，适用于数据湖、备份归档等场景",
    }
    return products.get(keyword.upper(), f"未找到 '{keyword}' 相关产品")


def get_product_usecase(service_name: str) -> str:
    """查询华为云产品的典型使用场景"""
    usecases = {
        "ECS": "适用场景：Web应用托管、开发测试环境搭建、企业应用迁移上云、高性能计算任务",
        "RDS": "适用场景：电商交易系统、金融业务数据库、企业ERP/CRM系统、移动应用后端存储",
        "OBS": "适用场景：静态网站托管、大数据分析存储、备份与归档、音视频内容分发",
    }
    return usecases.get(service_name.upper(), f"暂无 '{service_name}' 的场景信息")


class CompatibleLLM(OpenAI):
    """OpenAI 子类，绕过模型名校验，支持任意 OpenAI 兼容 API。"""

    @property
    def metadata(self):
        return LLMMetadata(
            context_window=int(os.getenv("MODEL_CONTEXT_WINDOW", "32768")),
            num_output=int(os.getenv("MODEL_MAX_TOKENS", "2048")),
            # is_chat_model 必须为 True，否则会走 legacy /completions 端点，
            # OpenAI 兼容服务通常不实现该端点，表现为连接失败
            is_chat_model=True,
            is_function_calling_model=True,
            model_name=os.getenv("MODEL_NAME", ""),
        )


llm = CompatibleLLM(
    model=os.getenv("MODEL_NAME", "deepseek-v4.1-flash"),
    # 注意：参数名是 api_base 而不是 base_url（0.14.x 中 base_url 会被静默忽略）
    api_base=os.getenv("MODEL_BASE", "<MODEL_BASE_URL>"),
    api_key=os.getenv("MODEL_KEY", "<MODEL_API_KEY>"),
    # 非 OpenAI 官方模型名必须显式设置 max_tokens，否则 tiktoken 按模型名
    # 猜分词器时会直接抛 KeyError
    max_tokens=int(os.getenv("MODEL_MAX_TOKENS", "2048")),
)

agent = ReActAgent(
    tools=[
        FunctionTool.from_defaults(fn=search_product),
        FunctionTool.from_defaults(fn=get_product_usecase),
    ],
    llm=llm,
    system_prompt="你是华为云产品助手，使用提供的工具回答用户关于华为云产品的问题。",
)


async def main():
    # 0.14.x API：异步 run()，不再用同步 chat()
    response = await agent.run("帮我介绍一下ECS和OBS，以及它们分别适合用在哪些场景？")
    print(response)


asyncio.run(main())
```

在安装好探针、配置好环境变量的终端中执行以下命令，通过探针启动应用：

```bash
opentelemetry-instrument python app.py
```

## 查看监控数据

与智能体进行问答交互，数据上报成功后，可在 AgentArts 智能体平台的观测功能中查看监控数据：

1. 登录 [AgentArts 智能体平台](https://console.huaweicloud.com/agentarts/)。
2. 在左侧导航栏选择"观测与优化 > 观测"。
3. 在"智能体列表"页面，找到已接入的智能体，单击智能体名称进入详情页面。

### 指标分析

在"指标分析"页签中，可以查看关键业务指标：

- Tokens消耗：Input Tokens和Output Tokens的消耗总量
- 模型调用次数：应用调用大模型的累计次数
- 模型调用平均耗时：模型调用的平均响应时间
- 模型调用成功率：大模型调用成功的比例
- 会话数：应用产生的会话总数
- 响应成功率：服务响应的成功率

### 调用链分析

在"调用链分析"页签中，可以查看完整的 Trace 调用链路：

- 查看各 Span 类型的层级关系及各节点耗时
- 单击具体 Span 查看详细信息：
  - Agent 根节点：可查看整体会话的输入/输出、Token 消耗总量（子 Span 自动累计）
  - LLM 节点：可查看模型名称、输入/输出内容、Token 消耗
  - Tool 节点：可查看工具名称、输入参数、返回结果

### 会话分析

在"会话分析"页签中，可以查看智能体与用户对话的历史数据：

- 追踪对话上下文
- 分析模型响应耗时
- 统计 Token 消耗
- 快速定位对话异常问题

## 接入注意事项

- **endpoint 必须带 `https://`**：公网地址只开放 443，探针按 gRPC + TLS 连接；写成 `host:port` 可能走明文导致导出失败。
- **必须设置 `agentarts_agentops_apm_component_name=<agent_resource_id>`**：探针按 `app_name.component_name.env_name`
  生成 `service.name`；不设置时为 `AgentArts.default.default`，观测页可能不呈现。设置后为
  `AgentArts.<agent_resource_id>.default`。该变量可直接通过环境变量传入，无需改探针文件。
- **LlamaIndex 0.14.x 的 `ReActAgent` 没有 `chat()`**，使用 `await agent.run(...)`（异步）；官方旧示例中的 `chat()` 已不适用。

## 更多参考

### 传递 session_id 与 user_id

在调用 agent.run 时，可通过 OTel Baggage 传递会话信息，传入 session_id 和 user_id，探针自动关联到 span 用于会话分析和用户分析：

```python
from opentelemetry.baggage import set_baggage
from opentelemetry import context as ctx_api

context = set_baggage("session_id", "session-01")
context = set_baggage("user_id", "llama_user", context)
token = ctx_api.attach(context)


async def main():
    try:
        response = await agent.run("您好")
        print(response)
    finally:
        ctx_api.detach(token)


asyncio.run(main())
```

- `session_id`：会话标识，用于关联同一会话内的多轮调用。
- `user_id`：用户标识，用于按用户维度统计和过滤。

### 控制内容采集

默认情况下，探针会采集 LLM 的输入/输出内容。如需关闭，可重新执行安装脚本并指定 `--content-capture false`，或直接修改 `config.json` 的 features 段中 `"captureMessageContent": false`，修改后重启应用生效。

## 常见问题

| 现象 | 排查 |
| --- | --- |
| 应用无任何探针日志（无 OTEL_PROBE） | 用 `pip show huaweicloud-opentelemetry-instrumentation-llama-index` 确认探针已安装、entry point 已注册；确认部署脚本执行成功、config.json 中 APM 开关为 true |
| 应用无任何探针日志 | 确认用 `opentelemetry-instrument`（或显式 `auto_instrument()`），且初始化在 `import llama_index` 之前 |
| 日志有导出，观测页无数据 | 设置 `agentarts_agentops_apm_component_name=<agent_resource_id>`；确认 endpoint 带 `https://` |
| `AttributeError: 'ReActAgent' object has no attribute 'chat'` | 0.14.x 改用 `await agent.run(...)` |
| 时间窗查不到 | 13 位毫秒时间戳，预留约 1 分钟索引延迟 |
