# LangChain/LangGraph接入观测

> 本文档属于 huawei-cloud-agentarts-otel-ingestion Skill，供 AI 助手按需加载。

观测功能支持通过 Python 探针对 LangChain/LangGraph 智能体进行观测。Python 探针是华为云 AgentArts 产品自研的 Python 语言的可观测采集探针，基于 OpenTelemetry 标准实现了自动化埋点能力，接入后无需修改业务代码即可完成自动化埋点和数据上报。
本文介绍如何将使用 LangChain/LangGraph 框架开发的智能体应用接入 AgentArts 观测功能。

接入后，以下能力将被自动监控：

- LangChain Chain/Agent的执行链路
- LLM调用（模型名称、Token用量、输入/输出内容）
- 工具调用（Tool name、参数、返回结果）
- Retriever/RAG相关调用链路
- LangGraph图节点执行和状态流转

## 前提条件

| 依赖项 | 版本要求 |
| --- | --- |
| Python | >= 3.9 |
| LangChain | >= 0.1.0（如使用 LangChain） |
| LangGraph | >= 0.2.0（如使用 LangGraph） |

探针初始化需要在应用启动时完成，建议在导入 LangChain/LangGraph 模块之前初始化。

费用说明：

- 在 AgentArts 观测界面查看数据不收费。
- 调用链数据上报到 APM（应用性能管理服务）会产生费用，费用明细请参考 [APM计费说明](https://support.huaweicloud.com/price-apm2/apm_07_0019.html)。
- APM 按需计费，并有一定量的免费额度，超出后按实际使用量收费。

## 接入步骤

登录 [AgentArts 智能体平台](https://console.huaweicloud.com/agentarts/)，在"观测与优化 > 观测 > 接入中心"选择"LangChain/LangGraph"卡片，按实际环境选择操作系统与连接方式，输入 Agent 名称并生成 APP Key，即可获取环境变量的实际取值。

以下安装与配置命令经用户确认后执行。

### 步骤 1：安装探针

下载按框架分发的探针 whl 文件并安装（示例版本 version.26.11.30，文件名为 huaweicloud_opentelemetry_instrumentation_langchain-1.0.1-py3-none-any.whl）：

Linux/macOS：

```bash
# 下载探针 whl（保留远端文件名，curl/wget 任选其一）
curl -LO https://obs-apm2-cn-southwest-2.obs.cn-southwest-2.myhuaweicloud.com/PYTHON/version.26.11.30/huaweicloud_opentelemetry_instrumentation_langchain-1.0.1-py3-none-any.whl

# 安装探针（自动匹配已下载的 whl，运行时依赖会被自动安装）
pip install huaweicloud_opentelemetry_instrumentation_langchain-*.whl --force-reinstall
# 若应用使用 LangGraph 且尚未安装，请一并安装
pip install "langgraph>=0.2.0"
```

Windows（PowerShell）：

```powershell
# 下载探针 whl（-O 保留远端文件名，curl.exe 为 Windows 10+ 自带）
curl.exe -LO https://obs-apm2-cn-southwest-2.obs.cn-southwest-2.myhuaweicloud.com/PYTHON/version.26.11.30/huaweicloud_opentelemetry_instrumentation_langchain-1.0.1-py3-none-any.whl

# 安装探针（自动匹配已下载的 whl，请在自己的 Python 环境中执行）
pip install (Get-ChildItem huaweicloud_opentelemetry_instrumentation_langchain-*.whl).FullName --force-reinstall
pip install "langgraph>=0.2.0"
```

> 优先从 AgentArts 控制台"接入中心"对应卡片页获取最新探针下载地址，本文档中的 URL 为示例版本。若此前下载过探针，请先删除旧文件，避免 pip 匹配到错误文件。

### 步骤 2：配置环境变量

需要手动为 Python 应用添加以下环境变量，环境变量的具体值可以在 AgentArts 平台接入指南页面获取。

Linux/macOS：

```bash
# 探针总开关
export agentarts_agentops_otel_agent_apm_enable=true
# 智能体信息
export agent_resource_id="<your-agent-id>"        # 智能体 ID
export agent_name="<your-agent-name>"             # 智能体名称，选填，写入 gen_ai.agent.name
# APM 配置
export agentarts_agentops_apm_token="<apm-token>"                     # APM 接入凭证 Token
export agentarts_agentops_apm_exporter_endpoint="<apm-endpoint>"      # APM 上报地址
# 内容采集开关：控制 LLM 输入/输出消息内容是否上报
export OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=true
```

Windows cmd：

```text
set agentarts_agentops_otel_agent_apm_enable=true
set agent_resource_id=<your-agent-id>
set agent_name=<your-agent-name>
set agentarts_agentops_apm_token=<apm-token>
set agentarts_agentops_apm_exporter_endpoint=<apm-endpoint>
set OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=true
```

Windows PowerShell：

```powershell
$env:agentarts_agentops_otel_agent_apm_enable="true"
$env:agent_resource_id="<your-agent-id>"
$env:agent_name="<your-agent-name>"
$env:agentarts_agentops_apm_token="<apm-token>"
$env:agentarts_agentops_apm_exporter_endpoint="<apm-endpoint>"
$env:OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT="true"
```

推荐将以上环境变量写入项目 `.env` 文件或 shell profile（如 `~/.bashrc`、`~/.zshrc`），避免每次启动前重复设置。

`agentarts_agentops_apm_exporter_endpoint` 需带 `https://` 前缀：公网地址只开放 443 端口，探针按 gRPC + TLS 连接，
写成 `host:port` 可能因明文连接导致导出失败。服务名方面：**未设置** `agentarts_agentops_apm_component_name`
时会自动回退为 `agent_resource_id`（`AgentArts.<rid>.default`），无需额外配置。

### 步骤 3：启动应用

在项目目录下打开终端，使用 `opentelemetry-instrument` 命令启动应用。假设 LangChain/LangGraph 框架编写的智能体入口文件为 app.py，则命令如下（app.py 代码 demo 可参考"示例代码"章节）：

```bash
opentelemetry-instrument python app.py
```

`opentelemetry-instrument` 命令会自动发现并加载所有已安装的插桩组件，对 LangChain/LangGraph 智能体进行无侵入式自动化埋点，无需修改业务代码。直接使用 `python app.py` 启动不会触发自动插桩。

### 步骤 4：验证

应用启动后，与智能体发起一轮对话，然后前往 AgentArts 平台观测页查看数据是否上报成功（详见"查看监控数据"章节）。

本地排查时可查看应用启动日志，搜索 opentelemetry 或 instrument 关键字，确认探针初始化是否报错（官网未规定固定日志标识，可按上述关键字检索）。

## 环境变量说明

必填环境变量：

| 环境变量 | 说明 | 是否必填 | 示例值 |
| --- | --- | --- | --- |
| `agentarts_agentops_otel_agent_apm_enable` | 是否启用APM Trace | 是 | true |
| `agent_resource_id` | 智能体ID | 是 | `<your-agent-id>` |
| `agentarts_agentops_apm_token` | APM接入凭证Token | 是 | `<apm-token>` |
| `agentarts_agentops_apm_exporter_endpoint` | APM OTLP数据上报地址 | 是 | `<apm-endpoint>` |

可选环境变量：

| 环境变量 | 说明 | 默认值 |
| --- | --- | --- |
| `agent_name` | 智能体名称，写入 `gen_ai.agent.name` | 未设置不上报 |
| `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT` | 是否采集LLM 输入/输出内容（对应前端"内容采集"开关，取值 true / false） | true |

默认情况下，探针会采集 LLM 的输入/输出内容。如需关闭：

```bash
export OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=false
```

## 示例代码

### 完整示例 app.py

以下示例展示了一个基于 LangGraph 的 Agent 应用，包含工具调用和多步推理。示例中使用华为云 MaaS 服务提供的大模型接口，可登录华为云 [MaaS服务控制台](https://console.huaweicloud.com/modelarts/#/model-studio/homepage) 创建 API Key。

```python
import logging
import os
from datetime import datetime
from langchain.agents import create_agent
from langchain_openai import ChatOpenAI
from langchain_core.tools import tool

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
_logger = logging.getLogger(__name__)

SYSTEM_PROMPT = "你是一个有用的AI助手，可以使用工具来帮助用户完成任务。请用中文回答。"

# MaaS 模型配置（base_url 使用华为云 MaaS 服务的 OpenAI 兼容地址，从 MaaS 控制台获取）
LLM_CONFIG = {
    "model": "deepseek-v4.1-flash",
    "base_url": os.environ.get("LLM_BASE_URL", "<MODEL_BASE_URL>"),
    "api_key": os.environ.get("LLM_API_KEY", "<MODEL_API_KEY>"),  # 替换为在华为云 MaaS 控制台申请的 API Key
    "temperature": 0,
}


@tool
def calculator(expression: str) -> str:
    """计算数学表达式，例如 '2 + 3 * 4'"""
    try:
        result = eval(expression, {"__builtins__": {}})
        return str(result)
    except Exception as e:
        return f"计算失败: {e}"


@tool
def read_file(file_path: str) -> str:
    """读取指定路径的文件内容"""
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            return f.read()
    except Exception as e:
        return f"读取失败: {e}"


def create_llm() -> ChatOpenAI:
    """创建 LLM 实例"""
    return ChatOpenAI(
        model=LLM_CONFIG["model"],
        temperature=LLM_CONFIG["temperature"],
        api_key=LLM_CONFIG["api_key"],
        base_url=LLM_CONFIG["base_url"],
    )


def create_agent_executor():
    """创建 Agent 执行器"""
    llm = create_llm()
    tools = [calculator, read_file]
    return create_agent(
        model=llm,
        tools=tools,
        system_prompt=SYSTEM_PROMPT,
    )


def main():
    print("=" * 50)
    print("LangChain 简单 Agent")
    print("模型: DeepSeek-V4.1-Flash (MaaS)")
    print("工具: calculator, read_file")
    print("输入 'quit' 或 'exit' 退出")
    print("=" * 50)

    agent = create_agent_executor()
    messages = []
    thread_id = f"session-{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    config = {"configurable": {"thread_id": thread_id}}

    while True:
        try:
            user_input = input("\n你: ")
        except (EOFError, KeyboardInterrupt):
            print("\n再见!")
            break
        if user_input.lower() in ("quit", "exit", "q"):
            print("再见!")
            break
        if not user_input:
            continue
        messages.append({"role": "user", "content": user_input})
        if user_input == "/new":
            # 新建会话，基于当前时间生成新的 thread_id
            thread_id = f"session-{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            config = {"configurable": {"thread_id": thread_id}}
            print(f"[新会话: {thread_id}]")
            continue
        try:
            # 通过 OTel Baggage 传递会话信息，探针自动关联到 span
            from opentelemetry.baggage import set_baggage
            from opentelemetry import context as ctx_api
            context = set_baggage("session_id", thread_id)
            context = set_baggage("user_id", "langchain_user", context)
            token = ctx_api.attach(context)
            try:
                response = agent.invoke({"messages": messages}, config=config)
                ai_messages = response.get("messages", [])
                last_ai = ai_messages[-1] if ai_messages else None
                if last_ai:
                    assistant_reply = getattr(last_ai, "content", str(last_ai))
                    print(f"\n助手: {assistant_reply}")
                    messages.append({"role": "assistant", "content": assistant_reply})
                else:
                    print("\n助手: (无回复)")
            finally:
                ctx_api.detach(token)
        except Exception as e:
            _logger.error("agent 调用失败: %s", e)
            print(f"\n错误: {e}")


if __name__ == "__main__":
    main()
```

将上方示例代码保存为 app.py，在配置好环境变量的终端中执行以下命令，通过探针启动应用：

```bash
opentelemetry-instrument python app.py
```

启动后可在终端与智能体交互，输入问题进行对话。探针会自动采集所有 LLM 调用、工具调用等数据并上报到 AgentArts 平台。

> 如果使用 LangChain v1 及之后版本，请使用 `from langchain.agents import create_agent` 代替 `from langgraph.prebuilt import create_react_agent`。

### 传递 session_id 与 user_id

在调用 agent 时，可通过 OTel Baggage 传递会话信息，传入 session_id 和 user_id，探针自动关联到 span 用于会话分析和用户分析：

```python
from opentelemetry.baggage import set_baggage
from opentelemetry import context as ctx_api

context = set_baggage("session_id", "session-01")
context = set_baggage("user_id", "langgraph_user", context)
token = ctx_api.attach(context)
try:
    result = agent.invoke(
        {"messages": [{"role": "user", "content": "您好"}]}
    )
finally:
    ctx_api.detach(token)
```

字段说明：

- `session_id`：会话标识，用于关联同一会话内的多轮调用。
- `user_id`：用户标识，用于按用户维度统计和过滤。

## 代码手动插桩

如果无法使用 `opentelemetry-instrument` 命令自动插桩，也可以通过创建 sitecustomize.py 手动初始化：

```python
import os
os.environ["OTEL_PYTHON_LOG_CORRELATION"] = "True"
os.environ["OTEL_PYTHON_LOG_LEVEL"] = "debug"  # 设置日志级别，可根据情况调整
os.environ["OTEL_PYTHON_LOG_FORMAT"] = "%(asctime)s [%(levelname)s] [trace_id=%(otelTraceID)s span_id=%(otelSpanID)s] %(message)s"
import logging
from opentelemetry.instrumentation.logging import LoggingInstrumentor
root_logger = logging.getLogger()
root_logger.handlers.clear()
root_logger.setLevel(logging.DEBUG)  # 设置日志级别，可根据情况调整
LoggingInstrumentor().instrument(
    set_logging_format=True,
    log_level=logging.DEBUG  # 设置日志级别，可根据情况调整，确保 OTel 的 Handler 也接受对应日志级别
)
from opentelemetry.instrumentation.huawei_auto_instrumentation import initialize
initialize()
```

初始化必须在 `import langchain` 之前执行。若 LangChain 模块先于探针加载，插桩将无法生效，导致相关 Span 丢失。

## 查看监控数据

数据上报成功后，可在 AgentArts 智能体平台的观测功能中查看监控数据：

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
  - LLM 节点：可查看模型名称、输入/输出消息（Input/Output Messages）、Token 消耗（Total tokens）
  - Tool 节点：可查看工具名称、输入参数、返回结果
  - LangGraph 节点：可查看图节点执行顺序、状态转换

### 会话分析

在"会话分析"页签中，可以查看智能体与用户对话的历史数据：

- 追踪对话上下文
- 分析模型响应耗时
- 统计 Token 消耗
- 快速定位对话异常问题

## 卸载

如需卸载探针，移除已安装的包：

```bash
pip uninstall huaweicloud-opentelemetry-instrumentation-langchain
```

## 常见问题

### 无数据上报

1. 检查环境变量是否正确配置，特别是 `agentarts_agentops_apm_token`、`agentarts_agentops_apm_exporter_endpoint` 等关键参数是否完整且无多余空格。
2. 确认 `agentarts_agentops_otel_agent_apm_enable` 已设置为 true，默认值为 false 不会上报数据。
3. 检查网络连接，确保运行环境能访问 APM 端点地址。可通过 `curl <endpoint>` 命令验证连通性。
4. 检查凭证是否有效且未过期，可在 AgentArts 平台的接入指南页面重新获取最新凭证。
5. 查看应用启动日志，搜索 opentelemetry 或 instrument 关键字，排查探针初始化是否报错。

### 部分 Span 缺失

1. 确认是否通过 `opentelemetry-instrument python app.py` 命令启动应用。直接使用 `python app.py` 启动将无法触发自动插桩，需改用探针命令启动或参考"代码手动插桩"进行初始化。
2. 确认 LangChain/LangGraph 版本满足最低要求（LangChain >= 0.1.0，LangGraph >= 0.2.0），低版本框架的内部调用结构可能与探针不兼容。
3. 如使用手动插桩方式，确认探针初始化代码在 `import langchain` 之前执行。若 LangChain 模块先于探针加载，插桩将无法生效，导致相关 Span 丢失。

### Token 统计不准确

1. 确保使用最新版本的探针。
2. 流式场景下确认已开启 `stream_usage=True`。
3. 模型在响应中不返回 usage 字段或返回的 Token 数为近似值，此为模型侧行为，非探针问题。如遇此情况，可在 AgentArts 调用链详情中确认模型节点的 usage 字段是否为空。
