# OpenJiuwen / JiuwenSwarm 接入观测

> 本文档属于 huawei-cloud-agentarts-otel-ingestion Skill，供 AI 助手按需加载。

OpenJiuwen 是 AgentArts 开源版智能体框架。观测接入支持两种形态：

- **JiuwenSwarm 平台**：基于 openJiuwen 构建的多智能体协作平台，通过 `jiuwenswarm-start` 启动 Web 服务（官方文档路径）。
- **openjiuwen agent-core**：直接以 Python SDK 方式构建和运行 Agent（`ReActAgent` / `WorkflowAgent` 等）。

两种形态共用同一 PyPI 探针 `agentarts-instrumentation-openjiuwen`。JiuwenSwarm 通过 `agentarts-instrumentation-inject` 写入 `.pth` 自动装配。

agent-core 在代码中显式初始化，必须同时完成两步：

- **打开 tracing gate**：`acquire_observability`
- **注册 run 根 Span**：`open_agent_run_span` / `close_agent_run_span`

缺任一都不会产生数据（见步骤 4）。业务代码均无需改动采集逻辑。

接入后可观测：

- Agent 执行链路（AGENT，`invoke_agent` 根 Span）
- LLM 调用（LLM，`chat`）：模型名称、Token、输入/输出内容、reasoning_content
- 工具调用（TOOL，`execute_tool`）：工具名、参数、返回结果
- 流式场景 TTFT / TPOT，以及会话数、响应成功率等指标

## 前提条件

| 依赖项 | 版本要求 |
| --- | --- |
| Python | >= 3.11，< 3.14 |
| 探针 | `agentarts-instrumentation-openjiuwen` >= 0.2.0（PyPI） |
| openjiuwen（agent-core） | >= 0.1.21 |
| JiuwenSwarm | >= 0.2.3，另需 Node.js >= 18 |
| OpenTelemetry | 由探针包自动安装（含 OTLP gRPC exporter） |

JiuwenSwarm 通过 `.pth` 自动加载；agent-core 在代码中初始化。**必须在启动进程的终端里先设置环境变量**；启动后再设置不生效。

费用说明：

- 在 AgentArts 观测界面查看数据不收费。
- 调用链上报 APM、指标上报 AOM 均按需计费，参见 [APM计费说明](https://support.huaweicloud.com/price-apm2/apm_07_0019.html) 与 [AOM计费说明](https://support.huaweicloud.com/price-aom2/aom_07_0004.html)。

## 步骤 1：获取接入参数

1. 登录 AgentArts 控制台，进入“观测与优化 > 观测”。
2. 在“智能体列表”单击“接入智能体”，填写名称并选择智能体类型，创建 **OpenJiuwen** 框架的智能体。
3. 记录智能体 ID、domain ID、project ID、APM token / endpoint（启用 Metric 时还需 AOM access code / endpoint / prometheus ID）。

参数与凭证的通用获取流程见 `references/credentials.md`。

## 步骤 2：安装探针与框架

两种形态使用同一 PyPI 探针包 `agentarts-instrumentation-openjiuwen`，安装方式一致；差异在宿主形态与启动方式。

### JiuwenSwarm 平台（官方 0170 路径）

```bash
pip install jiuwenswarm          # 国内可用 -i https://pypi.tuna.tsinghua.edu.cn/simple
jiuwenswarm-init                 # 首次运行，创建 ~/.jiuwenswarm 配置目录

pip install agentarts-instrumentation-openjiuwen
agentarts-instrumentation-inject
```

- 注入文件：`site-packages/agentarts_instrumentation_openjiuwen_inject.pth`。
- 验证安装：

```bash
python -c "import agentarts_instrumentation.openjiuwen as m; print(m.__file__)"
python -c "import opentelemetry.exporter.otlp.proto.grpc.trace_exporter; print('grpc ok')"
```

### openjiuwen agent-core

```bash
pip install -U openjiuwen
pip install agentarts-instrumentation-openjiuwen
```

agent-core 属于自建宿主，需要在代码中显式初始化观测（见步骤 4）。探针包自带 OTLP gRPC exporter 与 AgentArts 语义投影，无需单独安装 OpenTelemetry 组件。若宿主已有自己的 `init_observability` 流程，也可执行 `agentarts-instrumentation-inject` 零代码注入 exporter。

确认探针已安装：

```bash
pip show agentarts-instrumentation-openjiuwen
python -c "import agentarts_instrumentation.openjiuwen as m; print(m.__file__)"
```

## 步骤 3：配置环境变量

### JiuwenSwarm 平台（官方 0170 变量集）

官方 JiuwenSwarm 接入只需以下变量，必须在启动 `jiuwenswarm-start` 的同一终端设置：

Windows PowerShell：

```powershell
$env:agentarts_agentops_otel_agent_apm_enable = "true"
$env:agentarts_agent_name = "<your-agent-name>"
$env:agentarts_agentops_apm_token = "<apm-token>"
$env:agentarts_agentops_apm_exporter_endpoint = "https://apm-access.<region>.myhuaweicloud.com"
$env:agent_resource_id = "<your-agent-id>"
$env:OTEL_LOG_MESSAGES = "true"    # 是否采集 LLM 输入/输出内容
```

Linux：

```bash
export agentarts_agentops_otel_agent_apm_enable=true
export agentarts_agent_name=<your-agent-name>
export agentarts_agentops_apm_token=<apm-token>
export agentarts_agentops_apm_exporter_endpoint=https://apm-access.<region>.myhuaweicloud.com
export agent_resource_id=<your-agent-id>
export OTEL_LOG_MESSAGES=true
```

### openjiuwen agent-core

将 `<...>` 替换为步骤 1 获取的实际值：

Windows PowerShell：

```powershell
$env:agentarts_agentops_apm_token="<apm-token>"
$env:agentarts_agentops_apm_exporter_endpoint="https://apm-access.<region>.myhuaweicloud.com"
$env:agent_resource_id="<your-agent-id>"
$env:agentarts_agent_name="<your-agent-name>"   # 可选，默认等于 agent_resource_id
$env:resource_type="agent"                      # 可选
$env:agent_domain_id="<your-domain-id>"         # 可选
$env:agentarts_project_id="<your-project-id>"   # 可选
```

Linux：

```bash
export agentarts_agentops_apm_token=<apm-token>
export agentarts_agentops_apm_exporter_endpoint=https://apm-access.<region>.myhuaweicloud.com
export agent_resource_id=<your-agent-id>
export agentarts_agent_name=<your-agent-name>   # 可选，默认等于 agent_resource_id
export resource_type=agent                      # 可选
export agent_domain_id=<your-domain-id>         # 可选
export agentarts_project_id=<your-project-id>   # 可选
```

可选环境变量：

| 变量 | 说明 | 默认 |
| --- | --- | --- |
| `agentarts_agent_name` | 调用链展示名（写入 `gen_ai.agent.name`） | 等于 `agent_resource_id` |
| `resource_type` | 资源类型 | `agent` |
| `agent_domain_id` | 租户隔离（写入 `domain.id`） | 空 |
| `agentarts_project_id` | 项目 ID（写入 `gen_ai.project.id`） | 空 |
| `agentarts_user_id` | 用户 ID（写入 `gen_ai.user.id`） | 空 |
| `JIUWENSWARM_SESSION_ID` | 会话 ID；业务输入未携带 conversation_id 时回退使用 | 空 |

## 步骤 4：启动应用

### JiuwenSwarm

1. 在 `~/.jiuwenswarm/config/config.yaml` 根层级新增观测开关（保留原有配置）：

   ```yaml
   agent_observability:
     enabled: true
   ```

2. 在已配置环境变量的终端中启动，浏览器访问 `http://localhost:5173`，配置模型后对话即可产生数据：

   ```bash
   jiuwenswarm-start all
   ```

> **注意**：JiuwenSwarm 请使用 `agentarts_instrumentation_openjiuwen` + `agentarts-instrumentation-inject`，不要混用其他 jiuwen 观测探针。

### openjiuwen agent-core

agent-core 需在代码中显式初始化观测。使用 `ReActAgent` 的最小示例：

```python
import asyncio
import os

import agentarts_instrumentation.openjiuwen  # 注册 AgentArts 语义投影，必须导入
from agentarts_instrumentation import ExporterConfig, Projection, build_exporter
from openjiuwen.core.foundation.llm import ModelClientConfig, ModelRequestConfig
from openjiuwen.core.foundation.tool import tool
from openjiuwen.core.single_agent import AgentCard, ReActAgent, ReActAgentConfig
from openjiuwen.extensions.observability.config import ObservabilityConfig
from openjiuwen.extensions.observability.setup import init_observability
from openjiuwen.harness.observability.run_span import (
    close_agent_run_span,
    open_agent_run_span,
)
from openjiuwen.harness.observability.setup import acquire_observability


def setup_observability():
    agent_id = os.environ["agent_resource_id"]
    cfg = ObservabilityConfig(
        enabled=True, service_name=f"AgentArts.{agent_id}.default"
    )
    exporter = build_exporter(
        ExporterConfig(
            endpoint=os.environ["agentarts_agentops_apm_exporter_endpoint"],
            protocol="grpc",
            headers={"authentication": os.environ["agentarts_agentops_apm_token"]},
            projection=Projection(
                preset="agentarts",
                service_name=f"AgentArts.{agent_id}.default",
                attributes={
                    "gen_ai.resource.id": agent_id,
                    "gen_ai.resource.type": "agent",
                },
            ),
        )
    )
    acquire_observability(cfg)  # ① 打开 tracing gate，否则宿主不产生任何 Span
    init_observability(cfg, span_exporter_override=exporter)  # ② 注入 exporter


@tool(
    name="get_weather",
    description="Get the current weather for a city",
    input_params={
        "type": "object",
        "properties": {"city": {"type": "string", "description": "City name"}},
        "required": ["city"],
    },
)
async def get_weather(city: str) -> dict:
    return {"city": city, "weather": "sunny", "temperature_c": 24}


async def main():
    setup_observability()
    session_id = os.environ.get("JIUWENSWARM_SESSION_ID", "agent-core-session")
    model = os.environ.get("MODEL_NAME", "deepseek-chat")
    config = ReActAgentConfig(
        model_name=model,
        model_client_config=ModelClientConfig(
            client_provider="OpenAI",
            api_key=os.environ["DEEPSEEK_API_KEY"],
            api_base=os.environ.get("DEEPSEEK_API_BASE", "https://api.deepseek.com"),
        ),
        model_config_obj=ModelRequestConfig(model=model, temperature=0.2),
        prompt_template=[{"role": "system", "content": "You are a helpful assistant."}],
        max_iterations=5,
    )
    agent = ReActAgent(
        card=AgentCard(id="agent-core-demo", name="agent-core-demo", description="demo")
    ).configure(config)
    agent.ability_manager.add_ability(get_weather.card, get_weather)

    # 关键：使用 stream()，才会结束并导出 AGENT 根 Span
    handle = open_agent_run_span(session_id=session_id, mode="chat")  # ③ 注册 run 根 Span
    async for _ in agent.stream(
        {"query": "查询北京天气并用一句中文回答", "conversation_id": session_id}
    ):
        pass
    close_agent_run_span(handle, session_id=session_id)  # ④ 闭合根 Span

    from opentelemetry import trace

    trace.get_tracer_provider().shutdown()  # 刷新最后一批 Span


asyncio.run(main())
```

> **两步初始化缺一不可**：只调 `init_observability` 时宿主不产生任何 Span（实测平台 0 条）；不注册 run 根 Span 时，LLM/TOOL 子 Span 会被 agent-core 的孤儿保护机制丢弃。
>
> **必须用 `agent.stream()`（或内部 `invoke(..., _streaming=True)`）**。直接 `agent.invoke()` 时探针会把结果当成流式 chunk，AGENT 根 Span 不会结束、不会导出（见“已知限制”）。

生产环境建议在进程退出前调用 `trace.get_tracer_provider().shutdown()`，确保 `BatchSpanProcessor` 的尾批数据送达。

## 步骤 5：验证

### 本地日志

JiuwenSwarm（inject 形态）启动后应出现：

```text
[agentarts-instrumentation-inject] AgentArts span exporter injection armed (deferred until openjiuwen import)
[agentarts-instrumentation-inject] AgentArts span exporter injection applied to openjiuwen.extensions.observability.setup
[agentarts-instrumentation-inject] AgentArts span exporter injection applied to openjiuwen.agent_teams.observability.setup
```

未出现 `armed` 时，检查启动终端是否已设置 `agentarts_agentops_apm_token` / `agentarts_agentops_apm_exporter_endpoint` / `agent_resource_id`。

agent-core（SDK 形态）没有注入日志，直接以平台回查为准。若启动时报 `unknown projection preset 'agentarts'`，确认已 `import agentarts_instrumentation.openjiuwen`。

### 平台回查

```bash
hcloud AgentArts ListOpsTrace --cli-region=<region> \
  --resource_id=<agent_id> \
  --start_time=<13位毫秒> --end_time=<13位毫秒> --page_size=20
```

预期一条 Trace 含 AGENT / LLM / TOOL 等 Span，`call_type=SDK`，`resource_name` 为 `agent_name`。数据入库约需 1 分钟。

## 已知限制（openjiuwen 探针）

- **必须用 `agent.stream()`**：直接 `agent.invoke()` 时不会导出 AGENT 根 Span，链路缺少入口节点。
- **LLM Span Token 可能为 0**：以 AGENT 根 Span 的汇总 Token 为准，勿把 LLM 节点 Token 作为验收依据。
- **`Failed to detach context`**：stream 模式下可能打印该 traceback，非致命，不影响导出，可忽略。

## 排障

无数据时依次检查：

1. 环境变量是否在启动终端设置，`agentarts_agentops_otel_agent_apm_enable` 是否为 `true`。
2. `agentarts_agentops_apm_token` / `agentarts_agentops_apm_exporter_endpoint` / `agent_resource_id` 是否完整且无空格（`agent_domain_id` / `agentarts_project_id` 可选，留空不影响上报）。
3. 运行环境能否访问 APM 地址；凭证是否过期。
4. 平台查询时间窗是否覆盖上报时间（13 位毫秒）。
5. 按形态检查探针加载：
   - JiuwenSwarm：日志出现 `AgentArts span exporter injection armed` / `injection applied to openjiuwen...`，且
     `site-packages` 存在 `agentarts_instrumentation_openjiuwen_inject.pth`；
   - agent-core：确认代码已调用 `init_observability`，且 `pip show agentarts-instrumentation-openjiuwen` 正常；SDK 形态不依赖 `.pth`。

更多无数据诊断转交 `huawei-cloud-agentarts-obs-diagnosis`。
