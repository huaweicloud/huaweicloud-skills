---
name: huawei-cloud-agentarts-otel-ingestion
description: |
  AI Native integration skill for Huawei Cloud AgentArts observability (agent-ops).
  Registers or reuses an agent entity, detects the project framework (LangChain/LangGraph,
  AgentScope, Pi, OpenClaw, OpenCode, Hermes, DeepSeek Harness, OpenJiuwen/JiuwenSwarm,
  LlamaIndex, CrewAI, generic OpenTelemetry),
  installs the observability probe, configures credentials, launches with instrumentation,
  and verifies data reporting. Also answers basic post-integration analysis queries.
  Triggers include: "接入 AgentArts", "AgentArts 可观测接入", "帮我把当前项目接入华为云 AgentArts",
  "AgentArts 观测接入", "integrate AgentArts observability", "AgentArts obs setup",
  "接入智能体观测", "AI 辅助接入"
tags:
  - agentarts
  - observability
  - integration
  - agent-ops
  - opentelemetry
---

# Huawei Cloud AgentArts Observability Integration

## 概述 (Overview)

本 Skill 面向华为云 AgentArts 可观测平台（agent-ops），完成 AI Native 项目的**接入**与**基础分析**：

- 注册或复用智能体实体，三级路径获取接入凭证
- 自动检测项目框架（LangChain/LangGraph、AgentScope、Pi、OpenClaw、OpenCode、Hermes、DeepSeek Harness、OpenJiuwen/JiuwenSwarm、LlamaIndex、CrewAI、通用 OpenTelemetry）
- 安装观测探针、配置凭证、以插桩方式启动应用，并完成数据上报验证
- 接入完成后回答基础分析问题（Trace/Session 查询、Token 用量等）

**与无数据诊断 Skill 的分工**：本 Skill 负责"从零接入 + 基础分析"；若接入后仍无数据，且 `references/verification.md` 中的基础四查（时间窗、区域、凭证、资源 ID）无效，转交 `huawei-cloud-agentarts-obs-diagnosis` 做深度诊断。

## 架构 (Architecture)

数据流：

```text
接入目标: LangChain/LangGraph | AgentScope | Pi | OpenClaw | OpenCode | Hermes | DeepSeek Harness | OpenJiuwen/JiuwenSwarm | LlamaIndex | CrewAI | 通用 OTel/API 埋点
    |
    v
观测探针 / 插件（SDK 环境变量组驱动，模板见 templates/agentarts.env.example）
    |
    |  OTLP gRPC（仅 Trace / Metric，协议必须 grpc）
    +----------------+------------------+
    |                |
    v                v
 APM(Trace)      AOM(Metric)
    |                |
    +--------+-------+
             |
             v
    AgentArts 观测平台（agent-ops）
```

凭证三级获取示意：

```text
[A] 检测已有凭证: ListOpsAgentObservation 查询可复用实体 --> 询问用户选用哪个
      | 用户放弃复用 / 未找到实体
      v
[B] KooCLI 自动: 询问用户是否新建实体，同意后 CreateOpsAgentObservation --> 取回凭证
      | KooCLI 不可用或用户拒绝
      v
[C] 控制台人工: 引导用户在 AgentArts 控制台创建 --> 粘贴凭证（须掩码校验）
```

## 前提条件 (Prerequisites)

### KooCLI（可选，用于自动凭证）

```bash
hcloud version
```

未安装时跳过自动凭证路径 B，转控制台人工获取（见 `references/credentials.md` 路径 C）。

### Python

Python ≥ 3.9（SDK 探针运行环境）。

### 接入目标版本要求

| 接入目标 | 版本要求 |
| --- | --- |
| LangChain | ≥ 0.1.0 |
| LangGraph | ≥ 0.2.0 |
| AgentScope | ≥ 2.0.0 |
| Pi | Node.js ≥ 20.6，pi-agent-core 与 pi-ai 同版本且 ≥ 0.85.0 |
| OpenClaw | ≥ 2026.7.1 且 Node.js ≥ 20 |
| OpenCode | 1.x |
| Hermes | ≥ 0.21.3 |
| DeepSeek Harness (DSH) | ≥ 0.2.1-rc.2 |
| OpenJiuwen agent-core | ≥ 0.1.21，Python ≥ 3.11 |
| JiuwenSwarm | ≥ 0.2.3，Python ≥ 3.11，Node.js ≥ 18 |
| LlamaIndex | ≥ 0.10.0，Python ≥ 3.9 |
| CrewAI | ≥ 1.15.0，Python ≥ 3.9，OpenTelemetry SDK ≥ 1.42.0 |

### IAM 权限

至少需要 AgentArts 观测相关读写权限，最小权限策略见 `references/iam-policies.md`。

## 工作流 (Workflow)

### Step 1: 意图确认

使用 AskUserQuestion 确认：

- 接入目标类型（当前项目 / CLI 工具）
- 数据范围：仅 Trace / Trace+Metric
- 区域（region，如 `cn-north-4`）

若用户粘贴了平台"AI 辅助接入"提示词：解析其中的变量值（region、resource_name、凭证等），跳过本步直接进入 Step 3。

### Step 2: 凭证获取

**先征求用户意见，再获取或配置凭证**：用 AskUserQuestion 让用户选择凭证提供方式——用户自行配置（默认推荐）/ 授权读取本机已有配置 / 授权执行 KooCLI 查询。未获明确授权前，不得主动读取包含凭据的文件（`.env`、各宿主 config.json 等），也不得调用会返回 token 的接口。

用户选择后，按对应路径执行，详见 `references/credentials.md`：

- 路径 A：检测已有凭证 — 经授权后查询可复用实体或检查本机配置，只报告"已配置/缺失"，token 一律掩码；**查到实体后必须用 AskUserQuestion 询问用户选用哪个**（列出 agent_name / agent_id / resource_type），不得自行挑选或直接复用
- 路径 B：KooCLI 自动 — A 未命中实体或用户放弃复用时，**先用 AskUserQuestion 询问用户是否新建实体并授权查询**，确认后 `CreateOpsAgentObservation` 新建并取回凭证
- 路径 C：控制台人工 — KooCLI 不可用时给出控制台创建步骤与占位模板，**引导用户本人粘贴或填写凭证**（先做掩码校验），AI 不代填

通用原则：优先引导用户在自己的终端/控制台完成配置；AI 只提供步骤、占位符与校验，不索取、不回显、不代填真实凭据。

### Step 3: 项目检测

按"接入路径决策表"扫描依赖指纹，确定接入路径。**无法判定时必须询问用户，不得猜测。**

### Step 4: 按路径接入

读取对应 `references/integration-*.md` 并按步骤执行。SDK 探针类路径统一使用 `templates/agentarts.env.example` 填充凭证。**所有写操作（创建实体、安装依赖、写配置、重启服务）前必须经用户确认。**

### Step 5: 验证

三层验证，全部通过才算接入完成，详见 `references/verification.md`：

1. smoke：本地最小化请求触发一条链路
2. 本地日志：探针输出无报错、exporter 上报成功
3. 平台侧：`ListOpsTrace`（必要时 `ListOpsSession`）查到新数据

### Step 6: 基础分析

按 `references/analysis.md` 回答基础分析问题（Trace/Session 明细、Token 用量等）。若无数据且基础四查（时间窗、区域、凭证、资源 ID）无效，转交 `huawei-cloud-agentarts-obs-diagnosis`。

## 接入路径决策表

| 依赖指纹 | 接入路径 | 参考文档 |
| --- | --- | --- |
| pyproject/requirements 含 langchain 或 langgraph | LangChain/LangGraph | references/integration-langchain.md |
| 含 agentscope (≥2.0.0) | AgentScope | references/integration-agentscope.md |
| 依赖含 openjiuwen，或存在 ~/.jiuwenswarm / jiuwenswarm-start | OpenJiuwen / JiuwenSwarm | references/integration-openjiuwen.md |
| 依赖含 llama-index 或 llama_index | LlamaIndex | references/integration-llamaindex.md |
| 依赖含 crewai | CrewAI | references/integration-crewai.md |
| package.json 含 @earendil-works/pi-agent-core 或 pi-coding-agent，或设置了 PI_JSONL_DIR | Pi | references/integration-pi.md |
| 存在 ~/.openclaw 或 openclaw 可执行 | OpenClaw | references/integration-openclaw.md |
| 存在 ~/.config/opencode/opencode.json 或 ~/.opencode | OpenCode | references/integration-opencode.md |
| 存在 ~/.hermes 或 hermes 可执行 | Hermes | references/integration-hermes.md |
| 存在 ~/.dsh | DeepSeek Harness | references/integration-dsh.md |
| 以上均不匹配 | 通用 OpenTelemetry/API 手动埋点 | references/integration-otel-api.md |

## 核心命令 (Core Commands)

| 命令 | 用途 | 类型 |
| --- | --- | --- |
| `AgentArts ListOpsAgentObservation` | 列出智能体实体（含账号级共享凭证字段） | 读 |
| `AgentArts CreateOpsAgentObservation` | 创建智能体实体（写操作，经用户确认后执行） | 写 |
| `AgentArts ListOpsTrace` | 查询 Trace 列表（验证/分析） | 读 |
| `AgentArts ShowOpsTrace` | 查看 Trace 详情 | 读 |
| `AgentArts ListOpsSession` | 查询 Session 列表（验证/分析） | 读 |
| `AgentArts ShowOpsSession` | 查看 Session 详情 | 读 |
| `IAM KeystoneListAuthDomains` | 获取 domain id | 读 |
| `IAM KeystoneListProjects` | 获取 project id | 读 |

参数形态（原样使用）：

```bash
# 列出智能体实体（含账号级共享凭证字段，输出中 token 必须掩码展示）
hcloud AgentArts ListOpsAgentObservation --cli-region=<region> --page=1 --page_size=10
# 可选：按名称过滤
hcloud AgentArts ListOpsAgentObservation --cli-region=<region> --page=1 --page_size=10 --agent_name=<name>
# 创建智能体实体（写操作，执行前必须经用户确认）
hcloud AgentArts CreateOpsAgentObservation --cli-region=<region> --resource_name=<name> --resource_type=agent --source=api
# 查询 trace / session（验证与分析）
hcloud AgentArts ListOpsTrace --cli-region=<region> --resource_id=<agent_id> --start_time=<13位毫秒> --end_time=<13位毫秒> --page_size=20
hcloud AgentArts ShowOpsTrace --cli-region=<region> --trace_id=<trace_id>
hcloud AgentArts ShowOpsTrace --cli-region=<region> --trace_id=<trace_id> --resource_id=<agent_id>
hcloud AgentArts ListOpsSession --cli-region=<region> --resource_id=<agent_id> --start_time=<13位毫秒> --end_time=<13位毫秒> --page_size=20
# IAM 取 domain/project id
hcloud IAM KeystoneListAuthDomains --cli-region=<region>
hcloud IAM KeystoneListProjects --cli-region=<region>
```

完整参数说明见 `references/koocli-reference.md`。

## 参数确认 (Parameter Confirmation)

| 参数 | 必填 | 说明 | 示例 |
| --- | --- | --- | --- |
| `region` | 是 | 接入与查询区域，必须一致 | `cn-north-4` |
| `resource_name` | 是（新建实体时） | 智能体实体名称 | `my-agent` |
| `resource_type` | 是 | 实体类型：`agent` / `multiagents` / `workflow` | `agent` |
| `agent_resource_id` | 是 | 实体资源 ID，从 `ListOpsAgentObservation` 或新建结果获取 | — |
| 数据范围 | 是 | 仅 Trace / Trace+Metric | — |
| `start_time` / `end_time` | 是 | 查询时间窗，13 位毫秒时间戳 | `1733270400000` |

## 参考文档 (Reference Documents)

- `references/credentials.md` — 凭证三级获取路径（已有检测 / KooCLI 自动 / 控制台人工）
- `references/integration-langchain.md` — LangChain/LangGraph 接入步骤
- `references/integration-agentscope.md` — AgentScope 接入步骤
- `references/integration-openjiuwen.md` — OpenJiuwen agent-core / JiuwenSwarm 接入步骤
- `references/integration-llamaindex.md` — LlamaIndex 接入步骤
- `references/integration-crewai.md` — CrewAI 接入步骤
- `references/integration-pi.md` — Pi 接入步骤
- `references/integration-openclaw.md` — OpenClaw 接入步骤
- `references/integration-opencode.md` — OpenCode 接入步骤
- `references/integration-hermes.md` — Hermes 接入步骤
- `references/integration-dsh.md` — DeepSeek Harness 接入步骤
- `references/integration-otel-api.md` — 通用 OpenTelemetry/API 手动埋点接入
- `references/verification.md` — 三层验证（smoke / 本地日志 / 平台查询）
- `references/analysis.md` — 接入后基础分析方法
- `references/koocli-reference.md` — KooCLI 命令完整参数参考
- `references/iam-policies.md` — IAM 最小权限策略

## 边界情况 (Edge Cases)

| 场景 | 处理方式 |
| --- | --- |
| 用户粘贴"AI 辅助接入"提示词 | 解析其中变量值，跳过意图确认直接进入 Step 3 |
| 已有部分凭证 | 路径 A 优先复用；仅补齐缺失项，不重复创建实体 |
| KooCLI 不可用 | 跳过路径 B，转路径 C 引导控制台人工获取 |
| 接入后无数据 | 先做基础四查（时间窗/区域/凭证/资源 ID）；仍无效转交 huawei-cloud-agentarts-obs-diagnosis |
| 卸载后重新接入 | 复用原实体（`ListOpsAgentObservation` 查询），避免重复创建 |
| 凭证安全 | 展示时掩码（首尾各 4 位）；凭证文件不得进 git，写入前检查 .gitignore |

## 注意事项 (Notes)

- **安全红线**：凭证值一律 `<your-xxx>` 占位符，禁止写入真实值；展示 token 时仅保留首尾各 4 位；凭证文件确认已加入 `.gitignore` 后方可写入；凭证的获取与配置须先征得用户同意，由用户本人输入或在其环境中设置，AI 只做引导与掩码校验
- **时间戳**：所有查询时间窗必须为 13 位毫秒，10 位秒会导致查询无数据
- **索引延迟**：数据上报到平台可查约 1 分钟，验证时勿过早下结论
- **上报协议**：Trace / Metric 走 OTLP，必须 gRPC（`OTEL_EXPORTER_OTLP_PROTOCOL=grpc`），不支持 http
- **与诊断 Skill 的边界**：本 Skill 止步于接入验证与基础四查；深度无数据诊断一律转交 huawei-cloud-agentarts-obs-diagnosis
