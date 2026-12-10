# 通用 OpenTelemetry（API 手动埋点）接入观测

> 本文档属于 huawei-cloud-agentarts-otel-ingestion Skill，供 AI 助手按需加载。

适用于任意语言、任意框架开发的智能体：当 AgentArts 提供的 SDK 探针无法覆盖您的场景（框架未被支持、非 Python 语言等）时，可通过观测 OpenAPI 手动埋点的方式，将 Trace（调用链）、Metric（指标）数据上报至 AgentArts 观测平台。

使用本方式前，需要了解 OpenTelemetry 的两个基本概念：

- **Span**：调用链中的一个操作节点，多个 Span 按父子关系嵌套组成一条 Trace（如 AGENT Span 下挂 LLM Span、TOOL Span）。
- **Attribute**：附加在 Span 或 Metric 上的键值对属性（如 `gen_ai.request.model`），AgentArts 控制台依赖这些字段对数据进行识别、解析与展示。

本文档中的依赖安装与配置命令经用户确认后执行。

费用与限制提示：

- Trace 数据将直接写入您的华为云应用性能管理 APM 服务，APM 会根据上报的数据量按需计费，费用明细请参考 [APM计费说明](https://support.huaweicloud.com/price-apm2/apm_07_0019.html)。Trace 数据单租户每分钟最多接入 20 万个 Span，当接入数据量超过该限制时，系统将触发限流。
- Metric 指标数据将写入您的华为云应用运维管理 AOM 服务，AOM 会根据指标上报的数量按需计费，费用明细请参考 [AOM计费说明](https://support.huaweicloud.com/price-aom2/aom_07_0004.html)。Metric 数据单租户接入速率上限为 25000 sample/s，当接入速率超过该限制时，系统将触发限流。

## 准备

1. 登录 [AgentArts 智能体平台](https://console.huaweicloud.com/agentarts/)，在左侧导航栏选择"观测与优化 > 观测"。
2. 进入"接入中心"页签，选择"OpenTelemetry"。
3. 在接入页左侧的"接入配置"区域配置接入参数，在"Agent 名称"中填写智能体名称，然后单击"生成 APP Key"。平台会生成该智能体相关的接入信息配置，请妥善保管。
4. 在接入信息的 **Trace** / **Metric** 页签中，分别获取两类上报参数。

**Trace 参数：**

| 参数 | 说明 |
| --- | --- |
| agent_id | 智能体 ID。 |
| trace_endpoint | Trace 数据接入地址。 |
| trace_token | Trace 上报鉴权 Token。 |

**Metric 参数：**

| 参数 | 说明 |
| --- | --- |
| agent_id | 智能体 ID。 |
| metric_endpoint | Metric 数据接入地址。 |
| metric_token | Metric 上报鉴权 Token。 |
| project_id | 华为云项目 ID，上报 Metric 数据时使用。在 AgentArts 页面获取。 |
| promID | 上报 Metric 数据时使用。在 AgentArts 页面获取。 |

> 注意：API 接入使用的参数组（trace_endpoint / trace_token / metric_endpoint 等）与 SDK 探针接入使用的 `agentarts_agentops_*` 环境变量组不同，请勿混用。

## 上报 Trace 数据

安装 OpenTelemetry Python SDK 及相关依赖库（要求 Python 3.9 或以上版本；其他语言请使用对应的 OTel SDK）：

```bash
pip install opentelemetry-distro==0.66b1
pip install opentelemetry-api==1.45.1
pip install opentelemetry-exporter-otlp==1.45.1
pip install traceloop-sdk==0.60.0
```

上报 Trace 数据示例代码（OTLP gRPC：TracerProvider + OTLPSpanExporter + BatchSpanProcessor）。本示例为连通性测试示例，用于首次接入 AgentArts 时验证上报地址、Token 和智能体 ID 是否匹配正确，并确认平台能否正常接收数据，此阶段使用手动构造的静态数据：

```python
import os
import time
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.trace.export import BatchSpanProcessor

# 1. 替换为您的真实接入凭证
AGENT_ID = "<your-agent-id>"
AGENT_NAME = "<your-agent-name>"
DOMAIN_ID = "<your-domain-id>"
TRACE_ENDPOINT = "<your-trace-endpoint>"
TRACE_TOKEN = "<your-trace-token>"

# 2. 配置 OTel 环境变量
os.environ["OTEL_SERVICE_NAME"] = f"AgentArts.{AGENT_ID}.default"
os.environ["OTEL_EXPORTER_OTLP_TRACES_HEADERS"] = f"Authentication={TRACE_TOKEN}"
os.environ["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"] = TRACE_ENDPOINT
os.environ["OTEL_EXPORTER_OTLP_TRACES_INSECURE"] = "true"

tracer_provider = TracerProvider()
tracer_provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
trace.set_tracer_provider(tracer_provider)
tracer = trace.get_tracer(__name__)


def test_connection():
    # 模拟数据专用的会话 ID 与用户 ID
    mock_session_id = "test_session_12345"
    mock_user_id = "test_user"
    # 初始化 Token 累加器，用于汇总所有 LLM Span 的 Token 消耗
    total_input_tokens = 0
    total_output_tokens = 0
    total_tokens = 0
    # 创建 AGENT Span（根节点）
    with tracer.start_as_current_span("test_user_request") as root:
        root.set_attribute("gen_ai.span.kind", "AGENT")
        root.set_attribute("gen_ai.operation.name", "invoke_agent")
        root.set_attribute("gen_ai.resource.id", AGENT_ID)
        root.set_attribute("gen_ai.resource.type", "agent")
        root.set_attribute("gen_ai.agent.name", AGENT_NAME)
        root.set_attribute("gen_ai.conversation.id", mock_session_id)
        root.set_attribute("gen_ai.user.id", mock_user_id)
        root.set_attribute("domain.id", DOMAIN_ID)
        root.set_attribute("gen_ai.input.messages", '[{"role":"user","parts":[{"type":"text","content":"测试输入"}]}]')
        # 创建 LLM Span（大模型子节点）
        with tracer.start_as_current_span("test_llm_call") as model_span:
            model_span.set_attribute("gen_ai.span.kind", "LLM")
            model_span.set_attribute("gen_ai.operation.name", "chat")
            model_span.set_attribute("gen_ai.resource.id", AGENT_ID)
            model_span.set_attribute("gen_ai.resource.type", "agent")
            model_span.set_attribute("gen_ai.agent.name", AGENT_NAME)
            model_span.set_attribute("gen_ai.conversation.id", mock_session_id)
            model_span.set_attribute("gen_ai.user.id", mock_user_id)
            model_span.set_attribute("gen_ai.request.model", "deepseek-v4.1-flash")
            model_span.set_attribute("gen_ai.input.messages", '[{"role":"user","parts":[{"type":"text","content":"测试输入"}]}]')
            # 【注意】此处为模拟数据，仅供测试连通性，实际场景需要从真实的响应中提取参数
            time.sleep(0.5)
            model_span.set_attribute("gen_ai.response.model", "deepseek-v4.1-flash")
            model_span.set_attribute("gen_ai.response.finish_reasons", '["stop"]')
            model_span.set_attribute("gen_ai.response.time_to_first_token", 128)
            model_span.set_attribute("gen_ai.output.messages", '[{"role":"assistant","parts":[{"type":"text","content":"测试输出"}]}]')
            model_span.set_attribute("gen_ai.usage.input_tokens", 100)
            model_span.set_attribute("gen_ai.usage.output_tokens", 200)
            model_span.set_attribute("gen_ai.usage.total_tokens", 300)
            # 将本次 LLM Span 的 Token 消耗累加至总计
            total_input_tokens += 100
            total_output_tokens += 200
            total_tokens += 300
        # 将所有 LLM Span 的 Token 消耗累加后统一写入 AGENT Span
        # 若请求中存在多个 LLM Span，AGENT Span 上的值为所有节点的 Token 消耗总和
        root.set_attribute("gen_ai.output.messages", '[{"role":"assistant","parts":[{"type":"text","content":"测试输出"}]}]')
        root.set_attribute("gen_ai.usage.input_tokens", total_input_tokens)
        root.set_attribute("gen_ai.usage.output_tokens", total_output_tokens)
        root.set_attribute("gen_ai.usage.total_tokens", total_tokens)


if __name__ == "__main__":
    test_connection()
    tracer_provider.shutdown()  # 刷新数据至服务端
    print("测试 Trace 数据已发送，请前往 AgentArts 控制台查看。")
```

数据上报后，在"观测与优化 > 观测 > 智能体列表"页面，单击对应的智能体名称，在"调用链分析"中可以看到调用链数据。官方文档还提供了接入 MaaS 真实模型、包含 AGENT / TOOL / LLM 三层 Span 与真实 Token 提取的完整对话示例，请参考[上报Trace数据](https://support.huaweicloud.com/ops-agentarts/agentarts_14_0125.html)。

## 字段规范（重要）

为了保证您的第三方 Trace 数据能够被 AgentArts 观测控制台正确识别、解析并展示在各种分析图表中，您在手动埋点上报时，必须严格遵守以下字段命名与数据类型规范。关于所有可设置的 Attribute 字段及含义，请参考 [OpenTelemetry协议字段映射](https://support.huaweicloud.com/ops-agentarts/agentarts_14_0127.html)。

Span 类型（`gen_ai.span.kind`）与对应操作名称（`gen_ai.operation.name`）的取值：

| gen_ai.span.kind | gen_ai.operation.name | 说明 |
| --- | --- | --- |
| AGENT | invoke_agent；create_agent | Agent 应用入口 |
| STEP | react_step；react | ReAct 推理与行动轮次 |
| LLM | chat；text_completion；generate_content | 大模型调用 |
| TOOL | execute_tool | 工具调用 |
| WORKFLOW | workflow；task | 工作流/链路编排环节 |

核心 Attribute 字段：

| Attribute | 是否必填 | 说明 |
| --- | --- | --- |
| gen_ai.span.kind | 是 | Span 类型。AGENT Span 填写"AGENT"，LLM Span 填写"LLM"，TOOL Span 填写"TOOL"，STEP Span 填写"STEP"。 |
| gen_ai.operation.name | 否 | 操作名称。AGENT 填"invoke_agent"，LLM 填"chat"，TOOL 填"execute_tool"。 |
| gen_ai.resource.id | 是 | 智能体 ID，直接作为字符串写入。每个 Span（含子 Span）都必须设置，否则平台页面路由拼接会出错。 |
| gen_ai.resource.type | 是 | 资源类型，默认填写"agent"。 |
| gen_ai.conversation.id | 是 | 用户本次对话的唯一会话 ID。用于在平台"会话分析"中串联并还原上下文。 |
| gen_ai.user.id | 推荐 | 用户 ID，智能体应用的 C 端用户标识。 |
| gen_ai.agent.name | 是 | 智能体名称。 |
| domain.id | 推荐 | 账号 ID，用于租户之间的数据安全隔离。 |
| gen_ai.request.model | 否 | 调用的模型名称（如"deepseek-v4.1-flash"）。仅 LLM Span 需要上报。 |
| gen_ai.response.model | 否 | 响应模型名称（如"deepseek-v4.1-flash"）。仅 LLM Span 需要上报。 |
| gen_ai.response.finish_reasons | 否 | 模型返回的结束原因，如 ["stop"]。仅 LLM Span 需要上报。 |
| gen_ai.usage.input_tokens | 是 | 输入 Token 消耗量。需在 LLM Span 和 AGENT Span 上同时设置，否则平台"会话分析"和"调用链分析"中的 Tokens 统计将显示为 0。AGENT Span 上的值应为本次请求中所有 LLM Span 输入 Token 消耗的累加总和；若只有一个 LLM Span，则直接取该节点的值。 |
| gen_ai.usage.output_tokens | 是 | 输出 Token 消耗量。填写要求同 gen_ai.usage.input_tokens（AGENT Span 上为所有 LLM Span 输出 Token 消耗的累加总和）。 |
| gen_ai.usage.total_tokens | 是 | Token 总数（输入 + 输出）。需在 LLM Span 和 AGENT Span 上同时设置。 |
| gen_ai.usage.cache_read.input_tokens | 否 | 缓存命中的输入 Token 数。仅 LLM Span 需要上报。 |
| gen_ai.usage.cache_creation.input_tokens | 否 | 缓存写入的输入 Token 数。仅 LLM Span 需要上报。 |
| gen_ai.response.time_to_first_token | 否 | 流式输出时的首 Token 耗时（ms）。仅 LLM Span 需要上报。 |
| gen_ai.input.messages | 推荐 | 当前节点的输入消息（JSON 格式）。AGENT 节点为用户提问，LLM 节点为模型输入。示例：[{"role":"user","parts":[{"type":"text","content":"你好"}]}] |
| gen_ai.output.messages | 推荐 | 当前节点的输出消息（JSON 格式）。AGENT 节点为智能体回答，LLM 节点为模型生成文本。示例：[{"role":"assistant","parts":[{"type":"text","content":"你好！"}]}] |
| gen_ai.tool.name | 否 | 工具名称。仅 TOOL Span 需要上报。 |
| gen_ai.tool.call.arguments | 否 | 工具调用参数（JSON 格式）。仅 TOOL Span 需要上报。 |
| gen_ai.tool.call.result | 否 | 工具返回结果。仅 TOOL Span 需要上报。 |
| gen_ai.skill.name | 否 | Skill 名称。当 TOOL Span 表示 Skill 调用时上报。 |
| gen_ai.skill.id | 否 | Skill 唯一标识 ID。当 TOOL Span 表示 Skill 调用时上报。 |
| gen_ai.skill.version | 否 | Skill 版本。当 TOOL Span 表示 Skill 调用时上报。 |

## 上报 Metric 数据

### Metric 数据上报

Metric 参数（metric_endpoint、metric_token、project_id、promID）已在"准备"节获取。为了保证您上报的 Metric 指标能够被 AgentArts 看板正确识别，您在代码中创建 Meter 时，指标名及关联的维度属性（Attributes）必须与平台标准严格对齐。

核心指标说明（官网"表9 注册指标名称与类型说明表"共 13 个标准指标）：

| 指标名称 | 类型 | 说明 |
| --- | --- | --- |
| gen_ai.usage.status | Gauge | 用于统计和计算当前智能体的"用户数"。 |
| gen_ai.session.count | Gauge | 用于统计和计算当前智能体的"会话数"。 |
| total.requests | Counter | 智能体累计被调用的总请求次数，用于计算系统的 QPS/QPM 和响应成功率。 |
| gen_ai.total.requests | Counter | 大语言模型累计被调用的总请求次数，用于单独统计大模型调用情况。 |
| client.operation.duration | Histogram | 智能体应用单次端到端调用的完整响应耗时时延。 |
| gen_ai.client.operation.duration | Histogram | 大语言模型单次调用的网络请求真实耗时时延。 |
| gen_ai.response.time_to_first_token | Histogram | 大模型流式输出时，首次响应首个 Token 的时延。 |
| gen_ai.usage.input_tokens | Counter | 大语言模型累计消耗的输入 Token 数量，用于计算算力成本趋势。 |
| gen_ai.usage.output_tokens | Counter | 大语言模型累计生成的输出 Token 数量。 |
| gen_ai.skill.call.count | Counter | Skill 调用次数，在 skill_tool 调用时累加；同时作为 Skill 调用成功率的计算基础，需通过 gen_ai.call.status 维度区分成功与失败。 |
| gen_ai.skill.duration | Histogram | Skill 调用耗时分布（单位秒），在 skill_complete 时记录从激活到完成的时长。 |
| gen_ai.skill.error.count | Counter | Skill 错误次数，Skill 执行结果含错误时累加。 |
| gen_ai.skill.token.usage | Counter | Skill 内容 Token 消耗。每次 LLM 调用前记录 Skill 内容消耗的 Token 数。 |

必填 Attribute 维度（官网"表10 必须携带的指标维度说明表"）：

| Attribute | 是否必填 | 说明 |
| --- | --- | --- |
| gen_ai.resource.id | 是 | 接入时平台自动分配的智能体 ID。 |
| gen_ai.resource.type | 是 | 资源类型，固定填写 "agent"。 |
| domain.id | 是 | 账号 ID，用于租户之间的数据安全隔离。 |
| gen_ai.project.id | 是 | 华为云项目 ID（project_id）。 |
| gen_ai.user.id | 是 | IAM 用户 ID，用于概览中去重统计活跃用户。 |
| gen_ai.conversation.id | 是 | 用户当前对话的会话 ID（Session ID），用于会话看板聚合分析。 |
| gen_ai.model.id | 是 | 大模型实际标识（如 "deepseek-v4.1-flash"），用于模型排行分析。 |
| gen_ai.call.status | 是 | 请求执行是否成功（True/False），平台据此计算应用及 Skill 的调用成功率趋势。 |
| gen_ai.skill.name | 是 | Skill 名称，上报 gen_ai.skill.* 指标时必填。 |
| gen_ai.skill.version | 否 | Skill 版本号，上报 gen_ai.skill.call.count / duration / error.count 时如可获取则携带。 |
| gen_ai.system | 否 | 系统/框架来源标识，上报 gen_ai.skill.call.count / duration / error.count 时如可获取则携带。 |
| gen_ai.request.model | 否 | 调用的模型名称，上报 gen_ai.skill.token.usage 时建议携带。 |

> 注意：官网 Metric 连通性示例代码的 Attributes 中写的是 `gen_ai.domain.id` 与 `gen_ai.session.id`，与表 10 要求的 `domain.id`、`gen_ai.conversation.id` 不一致。上报时应以表 10 为准，以下代码已按表 10 调整。

Metric 上报核心代码（完整循环上报示例请参考[上报Metric数据](https://support.huaweicloud.com/ops-agentarts/agentarts_14_0126.html)）：

```python
import os

from opentelemetry import metrics
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader

# 1. 替换为您的真实接入凭证
AGENT_ID = "<your-agent-id>"
METRIC_ENDPOINT = "<your-metric-endpoint>"
METRIC_TOKEN = "<your-metric-token>"
PROJECT_ID = "<your-project-id>"
PROM_ID = "<your-prom-id>"
DOMAIN_ID = "<your-domain-id>"
USER_ID = "<your-user-id>"

# 2. 配置 OTel Metric 环境变量（注意 Headers 格式与 Trace 不同，projectID / promID 区分大小写）
os.environ["OTEL_SERVICE_NAME"] = f"AgentArts.{AGENT_ID}.default"
os.environ["OTEL_EXPORTER_OTLP_METRICS_HEADERS"] = f"Authorization={METRIC_TOKEN},projectID={PROJECT_ID},promID={PROM_ID},Content-Type=application/x-protobuf"
os.environ["OTEL_EXPORTER_OTLP_METRICS_ENDPOINT"] = METRIC_ENDPOINT
os.environ["OTEL_EXPORTER_OTLP_METRICS_INSECURE"] = "true"

# 3. 初始化 Metric Provider，设置上报周期为 60000 毫秒（60秒）
metric_reader = PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=60000)
meter_provider = MeterProvider(metric_readers=[metric_reader])
metrics.set_meter_provider(meter_provider)

# 指标需全局唯一单例注册，禁止在循环调用中重复注册
meter = metrics.get_meter(__name__)
request_counter = meter.create_counter(
    name="gen_ai.total.requests",
    unit="1",
    description="Number of requests to GenAI",
)

# 定义指标的关联维度（Attributes），字段名与官网表 10 保持一致
attributes = {
    "gen_ai.resource.id": AGENT_ID,
    "gen_ai.resource.type": "agent",
    "domain.id": DOMAIN_ID,
    "gen_ai.project.id": PROJECT_ID,
    "gen_ai.user.id": USER_ID,
    "gen_ai.conversation.id": "session-001",
    "gen_ai.model.id": "deepseek-v4.1-flash",
    "gen_ai.call.status": True,
}

# 业务发生时，计数器累加 1
request_counter.add(1, attributes=attributes)

# 进程退出前优雅关闭，强制刷新最后一批数据
meter_provider.shutdown()
```

> 关于全局单例注册：本地文档要求 Meter 与 Counter 在模块级只注册一次。官网连通性示例把 `create_counter` 放在 `report_metrics()` 函数内、由循环反复调用，仅用于快速演示；生产代码请按上例全局注册，避免重复创建指标对象。

## 验证与常见问题

数据上报后，在 AgentArts 平台"观测与优化 > 观测 > 智能体列表"页面，单击对应的智能体名称：

- Trace 数据在"调用链分析"中查看。
- Metric 数据在智能体概览/指标看板中查看（如 gen_ai.total.requests 对应模型调用次数）。

无数据时按以下顺序排查：

1. 检查 endpoint / token 是否填写正确，是否与该智能体的接入信息匹配（勿与其他智能体或 SDK 接入参数混用）。
2. 检查控制台查询的时间窗是否覆盖了上报时间。
3. 检查字段规范是否严格遵守（见"字段规范"节），尤其是 `gen_ai.resource.id` 必须与平台生成的智能体 ID 严格一致，`domain.id`、`gen_ai.user.id`、`gen_ai.conversation.id` 需按真实信息填写（填假数据会被平台安全机制过滤）。

常见问题：

- **运行上报脚本时，出现 Failed to export metrics... error code: StatusCode.UNAUTHENTICATED 鉴权失败报错。**
  检查脚本的请求参数是否填写正确，检查 metric_token、project_id、prom_id、Content-Type=application/x-protobuf 的值是否有拼写错误。尤其检查 Authorization 的值中是否填写了重复的 Bearer 前缀。

- **脚本执行成功没有报错，但在 AgentArts 中却看不到任何数据和折线图。**
  - 原因一：指标属性中 domain.id 填了"your_domain_id"这样的静态假数据，看板在采用您当前华为云真实账号进行查询时，会因为安全机制直接将非本租户的"数据"过滤掉。解决方案：domain.id、gen_ai.user.id、gen_ai.conversation.id 需要按照您的真实信息填写。
  - 原因二：AOM 底层计算 QPS 或请求量趋势图时使用的是速率函数，必须在时间轴上至少有 2 个以上不同时间点的数据才能计算出斜率。如果只执行了一次脚本并立即 shutdown()，时序库里只有一个孤立的点，无法形成折线。解决方案：将代码改造成循环上报模式（例如在本地每 10 秒自动 add 1 次，持续运行 3 分钟以上），让数据形成连续的时序流。
  - 原因三：您在代码中上报的指标与在 AgentArts 中看的页面不是同一个。解决方案：根据上报的具体指标查看平台看板。

## 卸载

1. 移除代码中的埋点逻辑（TracerProvider / Span 创建与 Attribute 设置、Metric 计数器注册与累加等）。
2. 卸载不再使用的 OpenTelemetry 依赖（按实际安装内容调整）：

   ```bash
   pip uninstall opentelemetry-distro opentelemetry-api opentelemetry-exporter-otlp traceloop-sdk
   ```

3. 清理代码目录 .env 等文件中的接入凭证（trace_endpoint、trace_token、metric_endpoint、metric_token 等）。
