# AgentArts 观测接入凭证获取

> 本文档属于 huawei-cloud-agentarts-otel-ingestion Skill，供 AI 助手按需加载。

## 凭证模型与获取路径

AgentArts 观测接入凭证为**账号级共享**：同一账号下所有智能体实体共用 `apm_app_token`、`aom_access_code`、`aom_prom_id` 与各上报 endpoint，每个实体仅有独立的 `agent_id`。因此凭证可跨实体复用，新建实体只是为了获得新的 `agent_id`。

凭证获取按以下优先级执行，命中即止：

| 路径 | 方式 | 适用条件 |
| --- | --- | --- |
| 路径 A | 检测已有凭证 | 本机或项目中已配置过接入凭证，或 `ListOpsAgentObservation` 查到可复用实体 |
| 路径 B | KooCLI 自动获取 | 已安装 hcloud 并配置 AK/SK |
| 路径 C | 控制台人工获取 | 无 CLI 条件，或用户拒绝 CLI 方式 |

## 凭证处理原则（必须遵守）

1. **先询问、后获取**：需要凭证时，先用 AskUserQuestion 询问用户采用哪种方式——用户自行配置（推荐）/ 授权读取本机已有配置 / 授权执行 KooCLI 查询。未获授权，不得读取包含凭据的文件，也不得调用会返回 token 的接口。
2. **引导用户自行配置**：优先给出控制台或终端的配置步骤与占位模板，由用户本人输入或粘贴；AI 只做步骤说明与掩码校验，不代填、不回显、不写入对话或命令历史。
3. **检测仅限存在性**：环境变量/配置文件检查在授权后只报告"已配置/未配置/缺少哪些项"，不展示具体值。
4. **写操作二次确认**：写入凭证文件、执行创建实体、重启宿主等操作前再次确认。

## 路径 A：检测已有凭证

### 检测位置清单

经用户授权后，按以下顺序检测，取第一份通过完整性校验的变量组；多处命中时列出供用户选择。

| 优先级 | 检测位置 | Linux/macOS 路径 | Windows 路径 |
| --- | --- | --- | --- |
| 1 | 进程环境变量 | 当前 Shell 进程 | 当前 Shell 进程 |
| 2 | 项目 `.env` | `<项目根>/.env` | `<项目根>\.env` |
| 3 | Skill 默认位置 | `~/.agentarts.env` | `%USERPROFILE%\.agentarts.env` |
| 4 | Hermes 已写入 | `~/.hermes/.env` | `%LOCALAPPDATA%\hermes\.env` |
| 5 | OpenClaw 已写入 | `~/.openclaw/`（`openclaw.json` 及插件环境变量文件） | `%USERPROFILE%\.openclaw\` |
| 6 | OpenCode 已写入 | `~/.opencode-metrics/config.json` | `%USERPROFILE%\.opencode-metrics\config.json` |
| 7 | DeepSeek Harness 已写入 | `~/.dsh/plugins/agentarts-instrumentation-dsh/config.json` | `%USERPROFILE%\.dsh\plugins\agentarts-instrumentation-dsh\config.json` |

- 位置 4~7 为各宿主接入时插件写入的凭证文件，字段命名以对应接入文档（`integration-hermes.md` 等）为准，提取后统一映射为下文「SDK 接入环境变量总表」的变量名再校验。
- 文件解析遵循路径 C 的粘贴解析规则（成对引号剥除、忽略注释行）。

### 完整性校验规则

- 按下文「SDK 接入环境变量总表」分组校验：必填 6 项始终校验；`agentarts_agentops_otel_agent_apm_enable=true` 时追加校验 APM 2 项；`agentarts_agentops_otel_agent_aom_enable=true` 时追加校验 AOM 3 项。
- 缺项必须**明确列出**（如"缺少 agent_domain_id、agentarts_project_id"），不得猜测、留空或以占位值补齐。
- 校验结果中 token 类值一律掩码显示（首尾 4 位，中间以 `****` 代替；不足 8 位整体显示 `****`）。

## 路径 B：KooCLI 自动获取

### 前提条件

```bash
hcloud configure set --cli-region=<region>
```

- 已安装 KooCLI（hcloud 7.3+），安装指引见 `koocli-reference.md`。
- 已执行上述命令完成区域初始化；AK/SK 经环境变量或 `hcloud configure set` 交互输入传入，禁止写入文档示例、命令行参数或代码。
- `--cli-region` 必须与业务接入区域一致（凭证按区域下发，切换区域需重新获取）。

### 复用既有智能体实体

> 该命令会返回账号级 token 字段。执行前须经用户明确授权；也可由用户在控制台查看后自行提供。输出中的 token 必须掩码展示。

```bash
hcloud AgentArts ListOpsAgentObservation --cli-region=<region> --page=1 --page_size=50
# 可按名称过滤
hcloud AgentArts ListOpsAgentObservation --cli-region=<region> --page=1 --page_size=50 --agent_name=<名称>
```

响应为智能体实体列表。向用户展示候选实体时：

| 字段 | 展示方式 |
| --- | --- |
| agent_name、agent_id、resource_type、create_time | 可明文展示 |
| apm_app_token、aom_access_code | **必须掩码**：仅显示首尾各 4 位，中间以 `****` 代替（如 `abcd****wxyz`）；不足 8 位整体显示 `****` |

用户选定实体后，按「KooCLI 响应字段与 SDK 环境变量映射表」转换为 SDK 环境变量。

**候选实体必须由用户选择，不得自动挑选**：

- 查到 1 个及以上实体：用 AskUserQuestion 列出候选（每项显示 `agent_name` / `agent_id` / `resource_type`，token 类字段按上表掩码），询问用户使用哪个；仅 1 个时同样询问是否复用该实体。
- 一个都没查到，或用户放弃复用：询问用户是否新建实体（走「新建智能体实体」路径 B）；用户拒绝则转路径 C 控制台人工获取。
- 未获用户答复前不得执行新建、写配置等后续操作。

### 新建智能体实体

> **写操作**：执行前必须经用户确认实体名称（`resource_name`）与智能体类型（`resource_type`：agent / multiagents / workflow）。

```bash
# 经用户确认后执行
hcloud AgentArts CreateOpsAgentObservation --cli-region=<region> --resource_name=<名称> --resource_type=agent --source=api
```

- `--source=api` 为 SDK/API 接入方式创建实体的固定取值。
- 创建成功后，再次执行 `ListOpsAgentObservation` 并以 `--agent_name=<名称>` 过滤，取回该实体的完整凭证组。
- **Coding Agent（DSH / OpenClaw / OpenCode / Hermes 等）优先在接入中心对应框架卡片中创建实体**：平台会按框架类型建实体（如 DSH 为 `agent_type=deepseekharness`）并下发探针下载地址。
- 用本命令创建的实体 `agent_type` 为 `agent`、`windows_otel_probe_url`/`linux_otel_probe_url` 为空：数据仍按 `gen_ai.resource.id` 正确归属、可在智能体列表查到调用链，但控制台按框架筛选可能对不上。

### 补齐账号信息

```bash
# 获取账号 domain ID → agent_domain_id
hcloud IAM KeystoneListAuthDomains --cli-region=<region>

# 获取项目 ID → agentarts_project_id
hcloud IAM KeystoneListProjects --cli-region=<region>
```

- `KeystoneListAuthDomains`：从返回的 `domains` 数组取 `id`。
- `KeystoneListProjects`：从返回的 `projects` 数组取接入区域对应项目（`name` 与区域同名）的 `id`。

### KooCLI 响应字段与 SDK 环境变量映射表

| ListOpsAgentObservation 响应字段 | SDK 环境变量 | 说明 |
| --- | --- | --- |
| agent_id | agent_resource_id | 智能体 ID |
| apm_app_token | agentarts_agentops_apm_token | APM 接入凭证 Token（账号级共享） |
| aom_access_code | agentarts_agentops_aom_access_code | AOM 接入凭证 |
| aom_prom_id | agentarts_agentops_aom_prometheus_id | Prometheus 实例 ID |
| apm_exporter_endpoint | agentarts_agentops_apm_exporter_endpoint | APM 公网上报地址（如 `https://apm-access.<region>.myhuaweicloud.com`） |
| apm_exporter_internal_endpoint | agentarts_agentops_apm_exporter_endpoint | APM 内网上报地址（华为云内 ECS/CCE 选此，如 `100.125.x.x:4317`） |
| aom_exporter_endpoint | agentarts_agentops_aom_exporter_endpoint | AOM 公网上报地址（同理择一） |
| aom_exporter_internal_endpoint | agentarts_agentops_aom_exporter_endpoint | AOM 内网上报地址 |
| windows_otel_probe_url / linux_otel_probe_url | —（按 agent_type 下发的探针下载地址） | 部分类型实体返回 |
| name | agentarts_agent_name（可选展示名） | 平台展示名 |

### 公网与内网上报地址选择

- 公网与内网两种方式**仅 endpoint 不同**，token、access code、prometheus id 及其余全部配置不变。
- `apm_exporter_endpoint` / `aom_exporter_endpoint`（公网地址）适用于任意可访问公网的环境。
- `apm_exporter_internal_endpoint` / `aom_exporter_internal_endpoint`（内网地址）仅华为云同 region 内网可达（如 ECS、CCE），公网环境不可达。
- 选择原则：业务部署在华为云云内且与接入区域同 region 时选内网地址（更低时延、不占公网带宽）；其余场景选公网地址。APM 与 AOM 按同一连接方式各自取对应 endpoint。

## 路径 C：控制台人工获取

### 操作步骤

1. 登录 [AgentArts 智能体平台控制台](https://console.huaweicloud.com/agentarts/)。
2. 左侧导航选择 **观测与优化 > 观测**。
3. 在 **智能体列表** 页签单击 **接入智能体**；或在 **接入中心** 页签选择对应框架卡片（如 LangChain/LangGraph、Hermes、OpenClaw 等）。
4. 填写名称与智能体类型，确认创建。
5. 创建后进入接入流程页签获取接入信息。
6. 选择 **SDK 接入** 页签，复制环境变量组并粘贴给 AI 助手。

### 粘贴解析规则

支持以下格式，逐行解析：

```text
export agent_domain_id=<value>
agentarts_project_id=<value>
set agent_resource_id=<value>
$env:agentarts_agentops_apm_token="<value>"
```

- 支持 `export KEY=VALUE`、`KEY=VALUE`、`set KEY=VALUE`、`$env:KEY="VALUE"` 四种格式。
- 值两侧成对的单引号或双引号自动剥除。
- 忽略注释行（`#` 开头）与空行。
- 解析后按「SDK 接入环境变量总表」校验完整性，缺项明确列出并等待用户补齐。

## SDK 接入环境变量总表

### 必填变量

| 变量 | 必填 | 说明 | 示例 |
| --- | --- | --- | --- |
| agent_domain_id | 是 | 账号 domain ID | `<your-domain-id>` |
| agentarts_project_id | 是 | 华为云项目 ID | `<your-project-id>` |
| agent_resource_id | 是 | 智能体 ID | `<your-agent-id>` |
| resource_type | 是 | agent / multiagents / workflow | agent |
| agentarts_agentops_otel_agent_apm_enable | 是 | 启用 APM Trace，默认 false | true |
| agentarts_agentops_otel_agent_aom_enable | 是 | 启用 AOM Metrics，默认 false | true |
| agentarts_agentops_apm_token | APM 启用时必填 | APM 接入凭证 | `<your-apm-token>` |
| agentarts_agentops_apm_exporter_endpoint | APM 启用时必填 | APM OTLP 上报地址 | `https://apm-access.cn-southwest-2.myhuaweicloud.com` |
| agentarts_agentops_aom_access_code | AOM 启用时必填 | AOM 接入凭证 | `<your-aom-access-code>` |
| agentarts_agentops_aom_exporter_endpoint | AOM 启用时必填 | AOM OTLP 上报地址 | `https://aom-access.cn-southwest-2.myhuaweicloud.com` |
| agentarts_agentops_aom_prometheus_id | AOM 启用时必填 | Prometheus 实例 ID | `<your-prometheus-id>` |

### 可选变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| agentarts_agent_name | — | 平台展示名 |
| resource_version | — | 资源版本 |
| agent_name | — | 智能体名称 |
| OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT | true | 生成式 AI 消息内容采集开关 |
| OTEL_DEPLOYMENT_ENV | production | 部署环境标识 |
| OTEL_EXPORTER_OTLP_PROTOCOL | grpc | OTLP 协议，必须为 grpc |
| OTEL_BSP_SCHEDULE_DELAY | 30000 | Span 批处理调度间隔（ms） |
| OTEL_BSP_MAX_QUEUE_SIZE | 4096 | Span 批处理队列上限 |
| OTEL_METRIC_EXPORT_INTERVAL | 60000 | 指标导出间隔（ms） |
| AGENTARTS_AGENTOPS_USER_ID | 主机名 | Hermes 路径用户维度标识 |

## 注意事项

- **OTLP 协议必须 gRPC**：apm-access 网关仅开放 gRPC 通道，`OTEL_EXPORTER_OTLP_PROTOCOL` 固定为 `grpc`，HTTP 通道不通。
- **API 接入参数组勿混用**：控制台"API 接入"（手动埋点）使用另一组参数（`trace_endpoint` / `trace_token` / `metric_endpoint` / `metric_token` / `project_id` / `promID`），仅适用于 `integration-otel-api.md` 路径，不要与本文 SDK 接入环境变量混用。
- **时间戳**：平台查询类命令（ListOpsTrace 等）的时间参数必须使用 13 位毫秒时间戳，数据索引延迟约 1 分钟。
- **验证与分析命令**：上报验证与基础分析使用 ListOpsTrace / ShowOpsTrace / ListOpsSession / ShowOpsSession 四条只读命令，速查见 `koocli-reference.md`。
- **安全红线**：任何输出与日志不得出现完整凭证，token 一律掩码（首尾 4 位）；凭证写入文件前检查目标文件未被 git 跟踪，必要时提示加入 `.gitignore`。
