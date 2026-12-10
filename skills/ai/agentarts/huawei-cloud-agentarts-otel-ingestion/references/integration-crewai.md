# CrewAI 接入观测

> 本文档属于 huawei-cloud-agentarts-otel-ingestion Skill，供 AI 助手按需加载。

CrewAI 是面向大模型应用的多智能体协作框架，以角色（Role）、目标（Goal）、任务（Task）为核心抽象，支持单 Agent、多 Agent 协作以及事件驱动的 Flow 编排。通过 AgentArts Python 探针接入后，可自动采集：

- Crew 执行链路（`kickoff`）：编排与任务分配
- Agent 执行：每个角色的任务处理过程
- Task 执行：任务分配、执行与结果汇总
- LLM 调用（`chat`）：模型名、Token 用量、输入/输出
- 工具调用（`execute_tool`）：工具名、入参、返回结果、耗时

官方文档参见 [CrewAI接入观测](https://support.huaweicloud.com/ops-agentarts/agentarts_14_0172.html)。

## 前提条件

- Python >= 3.9
- CrewAI >= 1.15.0（Python 3.9 ~ 3.13）
- OpenTelemetry SDK >= 1.42.0
- 探针初始化需在应用启动时完成，建议在导入 CrewAI 模块之前初始化

## 接入步骤

> 以下安装与配置均为写操作，经用户确认后执行。

### 步骤 1：获取接入参数

1. 登录 [AgentArts 智能体平台](https://console.huaweicloud.com/agentarts/)。
2. 在左侧导航栏选择"观测与优化 > 观测"。
3. 在"智能体列表"页面单击"接入智能体"，按页面指引填写名称、智能体类型，创建一个 **CrewAI** 框架的智能体，并获取 domain / project / agent_resource_id / endpoint / token 等参数。

### 步骤 2：安装探针

下载 [CrewAI 探针](https://obs-apm2-cn-southwest-2.obs.cn-southwest-2.myhuaweicloud.com/PYTHON/version.26.11.30/huaweicloud_opentelemetry_instrumentation_crewai-1.0.1-py3-none-any.whl)，探针下载到本地项目后执行安装：

```bash
pip install huaweicloud_opentelemetry_instrumentation_crewai-1.0.1-py3-none-any.whl --force-reinstall
```

> CrewAI 依赖较多（含 `lancedb` 约 100 MB），安装耗时较长属正常。

### 步骤 3：配置环境变量

在同一个终端中为 Python 应用设置以下环境变量，参数值替换为步骤 1 获取的实际值。

Linux 环境：

```bash
export agentarts_agentops_otel_agent_apm_enable=true   # 启用 APM Trace，默认 false 不开启
export agentarts_agentops_otel_agent_aom_enable=true   # 启用 AOM Metrics，默认 false 不开启

# 智能体信息配置
export agent_domain_id=<your-domain-id>                # 账号 domain ID
export agentarts_project_id=<your-project-id>           # 账号 Project ID
export agent_resource_id=<your-resource-id>             # 智能体 ID
export resource_type=agent                              # 智能体类型：agent / multiagents / workflow

# APM 配置
export agentarts_agentops_apm_token=<your-apm-token>               # APM 接入凭证 Token
export agentarts_agentops_apm_exporter_endpoint=<endpoint>          # APM 数据上报地址

# AOM 配置
export agentarts_agentops_aom_access_code=<your-aom-access-code>    # AOM 接入凭证
export agentarts_agentops_aom_exporter_endpoint=<endpoint>          # AOM 数据上报地址
export agentarts_agentops_aom_prometheus_id=<your-prometheus-id>    # Prometheus 实例 ID
```

Windows 环境（PowerShell）：将上述 `export NAME=VALUE` 改写为 `$env:NAME="VALUE"`，变量名与取值保持不变。

核心环境变量：

| 环境变量 | 必填 | 说明 |
| --- | --- | --- |
| `agentarts_agentops_otel_agent_apm_enable` | 是 | 设为 `true`；默认 `false` 不上报 |
| `agentarts_agentops_otel_agent_aom_enable` | 是 | 设为 `true`；默认 `false` 不上报 |
| `agent_domain_id` | 是 | 账号 domain ID |
| `agentarts_project_id` | 是 | 项目 ID |
| `agent_resource_id` | 是 | 智能体资源 ID |
| `resource_type` | 是 | `agent` / `multiagents` / `workflow` |
| `agentarts_agentops_apm_token` | APM 必填 | APM 接入 Token |
| `agentarts_agentops_apm_exporter_endpoint` | APM 必填 | APM 上报地址；公网带 `https://` |
| `agentarts_agentops_aom_access_code` | AOM 必填 | AOM Access Code |
| `agentarts_agentops_aom_exporter_endpoint` | AOM 必填 | AOM 上报地址；公网带 `https://` |
| `agentarts_agentops_aom_prometheus_id` | AOM 必填 | Prometheus 实例 ID |

可选环境变量：

| 环境变量 | 说明 | 默认值 |
| --- | --- | --- |
| `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT` | 是否采集 LLM 输入/输出内容 | `true` |
| `OTEL_DEPLOYMENT_ENV` | 部署环境 | `production` |
| `OTEL_EXPORTER_OTLP_PROTOCOL` | OTLP 协议，必须使用 `grpc` | `grpc` |
| `OTEL_BSP_SCHEDULE_DELAY` | Span 批量上报延迟（毫秒） | `30000` |
| `OTEL_BSP_MAX_QUEUE_SIZE` | Span 队列最大长度 | `4096` |
| `OTEL_METRIC_EXPORT_INTERVAL` | Metrics 上报间隔（毫秒） | `60000` |
| `resource_version` | 智能体版本 | `default` |
| `agent_name` | 智能体名称 | `default` |

### 步骤 4：启动应用

```bash
opentelemetry-instrument python app.py
```

Windows 需传完整 python 路径：

```powershell
opentelemetry-instrument.exe .venv\Scripts\python.exe app.py
```

探针会在业务代码导入 `crewai` 前完成 patch，无需修改业务代码。

### 步骤 5：验证

#### 确认探针安装

```bash
pip show huaweicloud-opentelemetry-instrumentation-crewai
```

输出中应包含探针名称和版本号，且 entry point 信息完整。

#### 日志确认

查看 CrewAI 应用的启动日志，搜索 `opentelemetry` 或 `instrument` 关键字，确认探针已成功初始化；日志中出现探针加载相关信息且无报错，说明探针已正常装配。

本地验证时启动日志会出现 `OTEL_PROBE | crewai patcher applied successfully`，可作为探针已 patch 完成的直接依据。

#### 平台确认

登录 [AgentArts 智能体平台](https://console.huaweicloud.com/agentarts/)，在"观测与优化 > 观测"页面找到已接入的智能体，查看各指标与会话数据；也可以通过 `ListOpsTrace --resource_id=<agent_resource_id>` 查到 AGENT / WORKFLOW / LLM Span。

### 手动插桩（无法使用 opentelemetry-instrument 时）

如果无法通过 `opentelemetry-instrument` 命令自动插桩，可以在 `sitecustomize.py` 中手动初始化，关键是 `auto_instrument()` 必须早于 `import crewai` 和 Agent 构造：

```python
# --- 关键：在 import crewai / 构造 Agent 之前完成接入 ---
from opentelemetry.instrumentation.huawei_crewai import auto_instrument

_auto_instrument_ok = auto_instrument()

# 下面这些 import 必须在 auto_instrument() 之后
# crewai 模块被 patch 过，晚 import 才能拿到被包装后的类
from crewai import Agent, Crew, Task
```

### 会话与用户信息（Baggage）

探针从 OTel Baggage 读取 `session_id` 与 `user_id`，分别上报为 `gen_ai.conversation.id` 与 `gen_ai.user.id`。要点：

- 在 `kickoff()` 之前调用 `baggage.set_baggage()`，并通过 `context.attach(ctx)` 激活上下文。
- 执行结束后调用 `context.detach(token)`，避免上下文串到后续请求。
- 完整写法见下方示例代码。

## 示例代码

以下为单 Agent 应用示例，使用 DeepSeek 的 litellm 提供方，并在 `kickoff()` 前通过 Baggage 注入会话与用户信息。
如需改用华为云 MaaS 的 OpenAI 兼容接口，可设置 `OPENAI_API_KEY`、`OPENAI_MODEL_NAME`（如 `deepseek-v4.1-flash`）
与 `OPENAI_API_BASE`（取 MaaS 控制台的 OpenAI 兼容地址，如 `<MODEL_BASE_URL>`）。

```python
import os
import uuid

from crewai import Agent, Crew, LLM, Process, Task
from opentelemetry import baggage, context

llm = LLM(
    model="deepseek/deepseek-chat",
    api_key=os.environ["DEEPSEEK_API_KEY"],
    base_url=os.environ["MODEL_API_BASE"],  # 模型 OpenAI 兼容端点，如 DeepSeek
)

researcher = Agent(
    role="Researcher",
    goal="Explain technical concepts clearly and briefly",
    backstory="You are a senior engineer who explains distributed systems in one sentence.",
    llm=llm,
    verbose=False,
)

task = Task(
    description="Explain what distributed tracing is in one sentence.",
    expected_output="One concise sentence.",
    agent=researcher,
)

crew = Crew(agents=[researcher], tasks=[task], process=Process.sequential, verbose=False)

# 探针据此上报 gen_ai.conversation.id / gen_ai.user.id
session_id = f"demo-session-{uuid.uuid4().hex[:8]}"
ctx = baggage.set_baggage("session_id", session_id)
ctx = baggage.set_baggage("user_id", "demo-user", context=ctx)
token = context.attach(ctx)

try:
    print("FINAL:", crew.kickoff())
finally:
    context.detach(token)
```

## 接入注意事项

- **endpoint 必须带 `https://`**：公网 APM 仅开放 443（TLS）。
- **必须设置 `agentarts_agentops_apm_component_name=<agent_resource_id>`**：否则 `service.name` 为
  `AgentArts.default.default`，观测页可能不呈现；设置后为 `AgentArts.<agent_resource_id>.default`。
- **首次 `kickoff()` 会提示 `View trace? [y/N]`（20 秒超时）**：非交互环境会等待后自动继续，不影响数据上报；如需避免等待，可在交互终端中按回车或配置 CrewAI 的 AMP 追踪关闭选项。

## 常见问题

| 现象 | 排查 |
| --- | --- |
| 完全没有 trace | 确认两个 `*_enable` 都是 `true`；确认用 `opentelemetry-instrument` 启动 |
| 部分 Span 缺失 | 确认使用 `opentelemetry-instrument python app.py` 启动；CrewAI >= 1.15.0；手动插桩时 `auto_instrument()` 必须在 `import crewai` 之前执行 |
| Token 统计不准确 | 使用最新版探针；流式场景确认模型返回 `usage` 字段；模型侧不返回 `usage` 或返回近似值属模型行为 |
| 有导出、观测页无数据 | 设置 `agentarts_agentops_apm_component_name=<agent_resource_id>`；确认 endpoint 带 `https://` |
| 安装失败/超时 | CrewAI 依赖较大，使用国内 PyPI 镜像；确保 Python >= 3.9 且 < 3.14 |
| 启动卡在 `View trace?` | 20 秒后自动继续；交互环境按回车即可 |
