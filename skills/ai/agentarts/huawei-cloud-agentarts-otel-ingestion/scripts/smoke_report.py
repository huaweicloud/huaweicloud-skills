r"""AgentArts 可观测接入连通性冒烟：直报一条测试 trace 到 AgentArts APM。

用 SDK 接入凭证（endpoint / token / agent_resource_id）手工上报一条测试
链路（AGENT 根 span + LLM 子 span），验证三要素匹配，无需启动业务应用。

用法（设置好环境变量后）：
    python smoke_report.py

必需环境变量：
    agentarts_agentops_apm_exporter_endpoint  APM OTLP gRPC 上报端点
    agentarts_agentops_apm_token              APM 接入 Token
    agent_resource_id                          智能体实体资源 ID
可选：agent_domain_id、agentarts_project_id、agentarts_agent_name
    （默认取 agent_resource_id）、AGENTARTS_AGENTOPS_USER_ID（默认 test_user）。

说明：发送手工构造的静态测试数据，仅验证端点/Token/智能体 ID 匹配；
成功后约 1 分钟可在 AgentArts 控制台调用链分析查到该 trace。

退出码：0 = 上报成功；1 = 缺必需环境变量；3 = 缺 OpenTelemetry 依赖；
4 = 导出失败。
"""

import os
import sys

# 依赖检查：OTLP 必须 gRPC（apm-access 网关仅开放 gRPC 通道，HTTP 返回 404）
try:
    from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExportResult
except ImportError:
    print("缺少 OpenTelemetry 依赖，请先安装：")
    print("  pip install opentelemetry-sdk opentelemetry-exporter-otlp-proto-grpc")
    sys.exit(3)

REQUIRED_VARS = (
    "agentarts_agentops_apm_exporter_endpoint",
    "agentarts_agentops_apm_token",
    "agent_resource_id",
)

# 测试消息载荷（静态 JSON 字符串）
INPUT_MESSAGES = '[{"role":"user","parts":[{"type":"text","content":"smoke test input"}]}]'
OUTPUT_MESSAGES = '[{"role":"assistant","parts":[{"type":"text","content":"smoke test output"}]}]'


class _RecordingExporter:
    """包装 span exporter，记录每次导出的返回结果（SimpleSpanProcessor
    同步导出但会丢弃 exporter 的返回值，需要在此捕获）。"""

    def __init__(self, inner):
        self._inner = inner
        self.results = []

    def export(self, spans):
        try:
            result = self._inner.export(spans)
        except Exception as exc:
            # on_end 会吞掉导出异常，先记录再原样抛出
            self.results.append(exc)
            raise
        self.results.append(result)
        return result

    def shutdown(self):
        return self._inner.shutdown()


def report(endpoint, token, agent_id, agent_name, user_id, domain_id, project_id):
    """构造并同步导出测试 trace，返回 (trace_id, 导出结果列表)。"""
    exporter = _RecordingExporter(
        OTLPSpanExporter(
            endpoint=endpoint,  # https 端点时 exporter 自动走 TLS
            headers={"authentication": token},  # 鉴权头：键必须小写，值为 apm token
        )
    )
    provider = TracerProvider(
        resource=Resource.create({"service.name": f"AgentArts.{agent_id}.default"})
    )
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer = provider.get_tracer("agentarts-smoke-report")

    # 公共属性：根/子 span 均携带
    common = {
        "gen_ai.resource.id": agent_id,
        "gen_ai.resource.type": "agent",
        "gen_ai.agent.name": agent_name,
        "gen_ai.conversation.id": "test_session_12345",
        "gen_ai.user.id": user_id,
        "gen_ai.input.messages": INPUT_MESSAGES,
        "gen_ai.output.messages": OUTPUT_MESSAGES,
        "gen_ai.usage.input_tokens": 100,
        "gen_ai.usage.output_tokens": 200,
        "gen_ai.usage.total_tokens": 300,
    }
    if domain_id:
        common["domain.id"] = domain_id
    if project_id:
        common["gen_ai.project.id"] = project_id

    # AGENT 根 span
    with tracer.start_as_current_span("test_user_request") as root:
        root.set_attribute("gen_ai.span.kind", "AGENT")
        root.set_attribute("gen_ai.operation.name", "invoke_agent")
        for key, value in common.items():
            root.set_attribute(key, value)
        trace_id = root.get_span_context().trace_id

        # LLM 子 span
        with tracer.start_as_current_span("test_llm_call") as llm:
            llm.set_attribute("gen_ai.span.kind", "LLM")
            llm.set_attribute("gen_ai.operation.name", "chat")
            llm.set_attribute("gen_ai.request.model", "smoke-test-model")
            llm.set_attribute("gen_ai.response.model", "smoke-test-model")
            llm.set_attribute("gen_ai.response.finish_reasons", '["stop"]')
            for key, value in common.items():
                llm.set_attribute(key, value)

    provider.shutdown()  # 强制同步导出
    return trace_id, exporter.results


def print_troubleshooting(endpoint):
    """导出失败时的排查提示。"""
    print("排查提示：")
    print(f"  1. endpoint 连通性：curl {endpoint}（网关仅开放 gRPC 通道）")
    print("  2. token 是否最新（AgentArts 接入凭证可能已轮换，重新获取后重试）")
    print("  3. agent_resource_id 是否与 AgentArts 控制台实体详情一致")


def main():
    missing = [name for name in REQUIRED_VARS if not os.environ.get(name, "").strip()]
    if missing:
        print("缺少必需环境变量：")
        for name in missing:
            print(f"  - {name}")
        print("提示：可先运行 python scripts/check_env.py 校验变量完整性。")
        return 1

    endpoint = os.environ["agentarts_agentops_apm_exporter_endpoint"].strip()
    token = os.environ["agentarts_agentops_apm_token"].strip()
    agent_id = os.environ["agent_resource_id"].strip()
    agent_name = os.environ.get("agentarts_agent_name", "").strip() or agent_id
    user_id = os.environ.get("AGENTARTS_AGENTOPS_USER_ID", "").strip() or "test_user"
    domain_id = os.environ.get("agent_domain_id", "").strip()
    project_id = os.environ.get("agentarts_project_id", "").strip()

    print(f"上报测试 trace 到 {endpoint}（agent: {agent_id}）...", flush=True)
    try:
        trace_id, results = report(
            endpoint, token, agent_id, agent_name, user_id, domain_id, project_id
        )
    except Exception as exc:  # 导出异常（超时/UNAUTHENTICATED 等）
        print(f"导出失败：{exc}")
        print_troubleshooting(endpoint)
        return 4

    print(f"trace_id: {format(trace_id, '032x')}")
    print("span 数: 2")  # AGENT 根 span + LLM 子 span
    if results and all(result == SpanExportResult.SUCCESS for result in results):
        print("发送结果: SUCCESS")
        print("成功后约 1 分钟可在 AgentArts 控制台调用链分析查到该 trace")
        return 0

    print("发送结果: FAILURE（exporter 导出未成功，原因见上方错误日志）")
    print_troubleshooting(endpoint)
    return 4


if __name__ == "__main__":
    sys.exit(main())
