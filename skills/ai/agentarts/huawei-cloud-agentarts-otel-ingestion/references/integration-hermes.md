> 本文档属于 huawei-cloud-agentarts-otel-ingestion Skill，供 AI 助手按需加载。

# Hermes 接入观测

本文介绍如何将 Hermes Agent 接入华为云 AgentArts 观测服务，实现调用链追踪和业务指标监控。支持 **AI 辅助接入**（将接入提示词交给 AI 助手自动完成）与**手动接入**（复制并运行命令自助完成）两种方式。接入后无需修改业务代码，Python 探针加载后，采集 Agent 执行链路、LLM 调用、工具调用等数据并上报。

Hermes Agent 是智能体框架，提供多工具调用、技能（Skill）、会话搜索、记忆、子智能体委派（delegate_task）等能力，支持在终端中直接运行。Hermes 探针是华为云 AgentArts 基于 OpenTelemetry 标准为 Hermes Agent 自研的可观测采集探针：探针以 Hermes 官方插件形式安装，通过 Hermes 的生命周期 hooks 机制在会话启动时自动加载，无需修改业务代码。

数据流转过程：

```text
Hermes Agent运行时
 ├── Hermes会话启动
 │ └── 加载已启用插件
 │ └── 生命周期hooks注册观测埋点
 │ ├── Agent回合（invoke_agent）
 │ ├── 推理步骤（react step）
 │ ├── 模型调用（chat）
 │ ├── 工具调用（execute_tool）
 │ └── 子智能体委派（delegate_task）
 │
 └── Trace数据 ──OTLP gRPC──→ APM（调用链）
 │
 ▼
 AgentArts观测平台展示
```

接入后，以下能力将被自动监控：

- Agent 执行链路（invoke_agent）：Agent 回合的完整生命周期。主 agent 固定命名 hermes，子 agent 按派发任务命名。
- 推理步骤（react step）：每轮"模型推理 + 工具调用"的详细过程。
- LLM 调用（chat）：模型名称、Token 用量（全量）、缓存 Token、输入/输出内容、上下文窗口、首 Token 时延（TTFT）。
- 工具调用（execute_tool）：工具名称、输入参数、返回结果、执行耗时。
- 子智能体委派（delegate_task）：子 Agent 的完整链路嵌套在父链路之下。

探针同时支持可选的 AOM 指标上报（Token 消耗、模型调用次数、模型调用耗时、工具调用耗时等），见"指标上报（AOM）"。

**快速入门：**

前提：本地已安装 Hermes Agent（版本 >= 0.21.3）。

1. 在 AgentArts 接入中心创建 Hermes 智能体，获取接入参数。
2. 下载 1.0.2 探针包并解压到固定目录，执行安装脚本传入接入参数，脚本自动完成插件安装、凭证写入和启用。
3. 重启 gateway 后启动 hermes，在 AgentArts 观测页面查看调用链和指标数据。

详细步骤见下方接入步骤。

## 前提条件

- Python 环境版本 >= 3.9。
- Hermes Agent 版本 >= 0.21.3。如果未安装 Hermes Agent，请先使用 Hermes Agent 官方安装脚本完成安装（建议先下载并审阅脚本内容，确认无误后再执行）：

```bash
# Linux / macOS / WSL2
curl -fsSL https://hermes-agent.nousresearch.com/install.sh -o install.sh
bash install.sh
```

```powershell
# Windows 原生（无需 WSL / Git Bash）
iex (irm https://hermes-agent.nousresearch.com/install.ps1)
```

> Windows 桌面版（MSIX）要求 Windows 11 22H2 及以上；Windows 10 / Server 2022 请使用上面的 `install.ps1`。

- 独立探针仅支持**本地凭证模式**（环境变量配置 APM 凭证），不支持通过云上元数据服务自动获取凭证。
- 探针初始化需要在应用启动时完成，建议在 Hermes 会话开始之前初始化。

说明：Hermes 对接观测时，如果是通过自定义 provider/自定义路由方式接入的 Qwen 系列模型，需在 `~/.hermes/config.yaml` 文件中，给模型显式声明 `prompt_caching: true`，示例如下：

```yaml
providers:
  maas-local:
    base_url: "${MODEL_LOCAL_BASE_URL}"
    transport: openai_chat
    models:
      qwen3.7-max:
        prompt_caching: true
      qwen3.7-plus:
        prompt_caching: true
      # 其他需要缓存的模型同理
```

> 注意：
>
> - 在 AgentArts 观测界面查看数据不收费。
> - 但数据上报会产生费用：调用链上报到 APM（应用性能管理服务），费用明细请参考 [APM 计费说明](https://support.huaweicloud.com/price-apm2/apm_07_0019.html)。计费方式是按需计费，并有一定量的免费额度，超出后按实际使用量收费。
> - 若启用可选的 AOM 指标上报，指标数据上报到 AOM 也会产生费用，费用明细请参考 [AOM 计费说明](https://support.huaweicloud.com/price-aom2/aom_07_0004.html)。

## 接入步骤

> 以下安装与配置命令均为写操作，经用户确认后执行。

### 步骤 1：进入接入中心

1. 登录 [AgentArts 智能体平台](https://console.huaweicloud.com/agentarts/)，在左侧导航选择"观测与优化 > 观测"。
2. 单击"接入中心"页签，选择"Hermes"卡片，进入接入页。

### 步骤 2：进行接入配置

在接入页左侧"接入配置"区域，按实际环境选择。

| 配置项 | 取值 | 说明 |
| :--- | :--- | :--- |
| 操作系统 | macOS / Linux / WSL；Windows | 选择不同系统，页面右侧接入命令自动切换为 bash 或 PowerShell 语法。 |
| 连接方式 | 公网连接；内网连接 | 按智能体运行环境的网络情况选择。两种方式仅上报 endpoint 地址不同：选择内网连接时，平台提供内网对接地址，其余配置（Token、凭证、资源归属等）均不变。 |
| 采集项 > Trace 数据 | 勾选 | 调用链数据。 |
| 采集项 > Metric 数据 | 勾选 | 指标数据。 |
| Input/Output 上报 | 开/关 | 是否采集大模型的输入/输出内容。 |

输入 Agent 名称，单击"生成 APP Key"。随后，平台将生成该智能体相关的接入信息配置。

### 步骤 3：安装探针（手动接入）

也可在接入页复制提示词，将完整提示词粘贴到智能体对话框中，由 AI 助手自动完成探针下载与安装（AI 辅助接入）。

macOS / Linux / WSL：

1. 下载探针包并解压。下载目录固定为 `$HOME/agentarts-hermes-probe`，需在同一个终端中执行安装；该目录会保留，卸载时直接复用。

   ```bash
   # ===== 下载探针包 =====
   PROBE_DIR="$HOME/agentarts-hermes-probe"
   rm -rf "$PROBE_DIR"
   mkdir -p "$PROBE_DIR"
   curl -fsSL "https://obs-apm2-cn-southwest-2.obs.cn-southwest-2.myhuaweicloud.com/PYTHON/version.26.11.30/huaweicloud-instrumentation-hermes-plugin-1.0.2.tar.gz" -o "$PROBE_DIR/probe.tar.gz"
   tar -xzf "$PROBE_DIR/probe.tar.gz" -C "$PROBE_DIR"
   ```

2. 执行以下命令安装探针插件并配置环境变量，命令中的参数按实际替换。各环境变量参数请在 AgentArts 平台获取。

   ```bash
   bash "$PROBE_DIR/install_otel_probe_plugin.sh" \
     --agent-id <your-agent-id> \
     --domain-id <your-domain-id> \
     --project-id <your-project-id> \
     --endpoint <apm-endpoint:port> \
     --token <your-apm-token> \
     --capture-message-content true
   ```

   凭证由安装脚本写入 `$HERMES_HOME/.env`（默认 `~/.hermes/.env`）的 managed block，无需手动 export。hermes 升级后需重新执行本步骤。

3. 启动 Hermes Agent。如果 Hermes Agent 已经在运行，请先停止后重新启动。

   ```bash
   # ===== 重启 gateway（已有 gateway 在运行时确保加载新插件；未运行时 hermes 会自动拉起）=====
   hermes gateway restart

   # ===== 启动 Agent =====
   hermes
   ```

Windows（PowerShell）：

1. 下载探针包并解压。下载目录固定为 `%LOCALAPPDATA%\agentarts-hermes-probe`，需在同一个窗口中执行安装；该目录会保留，卸载时直接复用。

   ```powershell
   # ===== 下载探针包 =====
   $ProbeDir = "$env:LOCALAPPDATA\agentarts-hermes-probe"
   Remove-Item $ProbeDir -Recurse -Force -ErrorAction SilentlyContinue
   New-Item -ItemType Directory $ProbeDir | Out-Null
   Invoke-WebRequest "https://obs-apm2-cn-southwest-2.obs.cn-southwest-2.myhuaweicloud.com/PYTHON/version.26.11.30/huaweicloud-instrumentation-hermes-plugin-1.0.2.zip" -OutFile "$ProbeDir\probe.zip" -UseBasicParsing
   Expand-Archive "$ProbeDir\probe.zip" $ProbeDir
   ```

2. 执行以下命令安装探针插件并配置环境变量，命令中的参数按实际替换。

   ```powershell
   & "$ProbeDir\install_otel_probe_plugin.ps1" `
     -AgentId <your-agent-id> `
     -DomainId <your-domain-id> `
     -ProjectId <your-project-id> `
     -Endpoint <apm-endpoint:port> `
     -Token <your-apm-token> `
     -CaptureMessageContent true
   ```

3. 启动 Hermes Agent。如果 Hermes Agent 已经在运行，请先停止后重新启动。

   ```powershell
   # ===== 重启 gateway（已有 gateway 在运行时确保加载新插件；未运行时 hermes 会自动拉起）=====
   hermes gateway restart

   # ===== 启动 Agent =====
   hermes
   ```

### 步骤 4：验证数据上报

1. 启动 Hermes Agent，并进行对话问答。如果 Hermes Agent 已经在运行，请先停止后重新启动。

   ```bash
   hermes
   ```

2. 确认插件已正常加载。启动后查看终端输出或日志，启动时应出现以下类似的日志：

   ```text
   [hermes-plugin] provider ready
   [hermes-plugin] registered 13 hooks
   ```

   出现以上日志说明插件已成功加载，探针开始工作。

3. 触发 Hermes Agent 会话，产生观测数据。
4. 在 AgentArts 平台查看观测数据。

### 步骤 5：查看监控数据

与智能体进行问答交互，数据上报成功后，可在 AgentArts 智能体平台的观测功能中查看监控数据。

1. 登录 [AgentArts 智能体平台](https://console.huaweicloud.com/agentarts/)。
2. 在左侧导航栏选择"观测与优化 > 观测"。
3. 在"智能体列表"页面，找到已接入的智能体，单击智能体名称进入详情页面。

在"指标分析"页签中，可以查看 Tokens 消耗、模型调用次数、模型调用平均耗时、模型调用成功率、会话数、响应成功率等关键业务指标；在"调用链分析"页签中，可以查看完整的 Trace 调用链路及各节点耗时；在"会话分析"页签中，可以查看智能体与用户对话的历史数据。

## 参数说明

安装脚本参数说明如下。

| 参数 | 是否必填 | 说明 |
| :--- | :--- | :--- |
| `--agent-id` | 是 | 智能体 ID。 |
| `--domain-id` | 是 | 账号 domain ID。 |
| `--project-id` | 是 | 华为云项目 ID。 |
| `--endpoint` | 是 | APM 数据上报地址。 |
| `--token` | 是 | APM 接入凭证 Token。 |
| `--capture-message-content` | 否 | 是否采集 LLM 输入/输出内容，取值 true、false，默认 true（未指定时保留 .env 已有值）。Windows 脚本对应 `-CaptureMessageContent`。 |

### 可选参数

以下参数不在官网手动接入命令中，但安装脚本仍支持（可通过 `--help` 查看），按需使用：

| 参数 | 说明 |
| :--- | :--- |
| `--agent-name` | 智能体名称。 |
| `--user-id` | 用户维度标识。 |
| `--resource-type` | 智能体类型：agent（默认）、multiagents、workflow。 |
| `--aom-endpoint` | AOM 数据上报地址，与 `--aom-access-code`、`--aom-prometheus-id` 同时提供时启用指标上报。 |
| `--aom-access-code` | AOM 接入凭证 Access Code。 |
| `--aom-prometheus-id` | AOM Prometheus 实例 ID。 |
| `--export-timeout-ms` | 导出超时（毫秒），默认 25000。 |
| `--skip-enable` | 安装后不自动启用插件。 |

## 指标上报（AOM）

官网手动接入命令只传 APM 参数，因此默认只上报 Trace。如需同时上报指标，可在安装命令中追加以下参数（三项需同时提供）：

```bash
--aom-endpoint <aom-endpoint:port> \
--aom-access-code <aom-access-code> \
--aom-prometheus-id <aom-prometheus-id>
```

指标相关运行时环境变量如下：

| 环境变量 | 说明 | 是否必填 | 默认值 |
| :--- | :--- | :--- | :--- |
| agentarts_agentops_otel_agent_aom_enable | 是否启用 AOM 指标上报 | 否 | 未提供 AOM 参数时为 false |
| agentarts_agentops_aom_access_code | AOM 接入凭证 | AOM 启用时必填 | - |
| agentarts_agentops_aom_exporter_endpoint | AOM 数据上报地址 | AOM 启用时必填 | - |
| agentarts_agentops_aom_prometheus_id | Prometheus 实例 ID | AOM 启用时必填 | - |

## 配置参数说明

插件安装后，以下参数可在运行时通过环境变量调整。环境变量统一存放在 `$HERMES_HOME/.env` 文件（每行键、值），修改后需重启 Hermes Agent 生效。

### .env 文件路径

| 平台 | .env 路径 |
| :--- | :--- |
| Windows | `%LOCALAPPDATA%\hermes\.env`（例如 `C:\Users\<用户名>\AppData\Local\hermes\.env`） |
| Linux / macOS | `~/.hermes/.env` |

- 安装脚本已自动写入：安装命令中的凭证参数由脚本写入该文件的 managed block。
- 手动新增/修改配置：直接编辑 .env 追加或修改对应键、值行，保存后重启 hermes 生效。
- 也可在 shell 中临时设置环境变量：Windows 用 `$env:KEY=value`，Linux 用 `export KEY=value`。

### 运行时环境变量

| 环境变量 | 说明 | 是否必填 | 默认值 |
| :--- | :--- | :--- | :--- |
| agentarts_agentops_otel_agent_apm_enable | 是否启用 APM 调用链上报 | 否 | true |
| agentarts_agentops_otel_agent_aom_enable | 是否启用 AOM 指标上报 | 否 | 未提供 AOM 参数时为 false |
| agentarts_agentops_apm_token | APM 接入凭证 | APM 启用时必填 | - |
| agentarts_agentops_apm_exporter_endpoint | APM 数据上报地址 | APM 启用时必填 | - |
| agentarts_agentops_aom_access_code | AOM 接入凭证 | AOM 启用时必填 | - |
| agentarts_agentops_aom_exporter_endpoint | AOM 数据上报地址 | AOM 启用时必填 | - |
| agentarts_agentops_aom_prometheus_id | Prometheus 实例 ID | AOM 启用时必填 | - |
| agentarts_project_id | 华为云项目 ID | 是 | - |
| agent_domain_id | 账号 domain ID | 是 | - |
| agent_resource_id | 智能体 ID | 是 | - |
| resource_type | 智能体类型：agent、multiagents、workflow | 否 | agent |

可选环境变量如下。

| 环境变量 | 说明 | 默认值 |
| :--- | :--- | :--- |
| OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT | 是否采集 LLM 输入/输出内容 | true |
| OTEL_METRIC_EXPORT_INTERVAL | Metrics 上报间隔（毫秒） | 60000 |
| AGENTARTS_AGENTOPS_USER_ID | 用户维度标识，用于按用户统计；不设置时默认取当前主机名作为 user.id | 主机名 |

## 会话与子智能体

**会话关联**：插件自动为 span 关联会话；子 agent 回合沿用父会话 ID，保证一次问答的调用链会话一致。

**用户维度**：如需按用户维度统计，可在 `$HERMES_HOME/.env` 中添加 `AGENTARTS_AGENTOPS_USER_ID` 环境变量：

```bash
AGENTARTS_AGENTOPS_USER_ID=<user-id>
```

修改后需重启 Hermes Agent 生效。如果不设置，默认取当前主机名作为 user.id。多用户共享主机时，需要显式设置环境变量以区分不同用户。

**子智能体（delegate_task）**：Hermes 的 delegate_task 会在父链路下嵌套一个完整的子 Agent 回合：

```text
execute_tool delegate_task PLUGIN — 父回合中的委派调用
└── invoke_agent {child} AGENT — 子 Agent 独立回合
    └── react step ...
```

后台委派（background）场景下，子 Agent 可能成为独立 Trace。

## 内容采集控制

默认情况下，探针会采集 LLM 输入/输出内容，包括根节点（Agent 回合）、LLM 节点与工具节点的对话/调用内容。安装时可通过 `--capture-message-content false`（Windows 为 `-CaptureMessageContent false`）关闭；也可在 `$HERMES_HOME/.env` 中添加如下环境变量关闭：

```bash
OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=false
```

修改后需重启 Hermes Agent 生效。关闭后：

- LLM 节点：gen_ai.input.messages、gen_ai.output.messages、input.value、output.value 不采集。
- 根节点（Agent 回合）：input.value、output.value 不采集。
- 工具节点：gen_ai.tool.call.arguments、gen_ai.tool.call.result、input.value、output.value 不采集。
- 模型名、Token 用量、耗时、调用链结构、工具名称等非内容属性不受影响。

## 卸载

> 卸载为写操作，经用户确认后执行。

官网未提供卸载章节，以下方式基于探针包内提供的卸载脚本。探针包解压目录中提供卸载脚本（与安装脚本同级），执行：

```bash
# Linux / macOS / WSL2
bash "$HOME/agentarts-hermes-probe/uninstall_otel_probe_plugin.sh" --yes
```

```powershell
# Windows
& "$env:LOCALAPPDATA\agentarts-hermes-probe\uninstall_otel_probe_plugin.ps1" -Yes
```

卸载脚本会停用 hermes 插件、从 hermes 运行环境卸载插件包（huaweicloud-opentelemetry-instrumentation-hermes-plugin）、
清理 `$HERMES_HOME/.env` 中由安装脚本写入的 AgentArts managed block 与内容采集开关（其他配置与 .env 备份保留）。
卸载后重启 Hermes Agent 生效；如需彻底清理，可再删除 `agentarts-hermes-probe` 探针包目录。

卸载步骤以 AgentArts 平台最新指引为准。

## 常见问题

### 接入注意事项

- **endpoint 必须带 `https://`**：例如 `https://apm-access.<region>.myhuaweicloud.com:443`。官网手动接入示例写作 `apm-endpoint:port`，
  实际按接入中心生成的地址填写；若写成不带协议的 `host:port`，探针会按明文 gRPC 连接 443，报 `StatusCode.UNAVAILABLE`。
- **建议设置 `agentarts_agentops_apm_component_name=<agent_resource_id>`**：探针按 `app_name.component_name.env_name` 生成 `service.name`，
  不设置时为 `AgentArts.default.default`，观测页可能不呈现；设置后为 `AgentArts.<agent_resource_id>.default`。
  变量所在文件：Windows `%LOCALAPPDATA%\hermes\.env`，Linux/macOS `~/.hermes/.env`。

### 无数据上报

1. 检查环境变量是否正确配置，特别是 Token 和 Endpoint。
2. 确认启动日志出现 [hermes-plugin] provider ready / registered 13 hooks。如果未出现，说明插件未正确加载。
3. 检查网络连接，确保能访问 APM 端点。
4. 检查凭证是否有效。
5. 确认 hermes-agent 版本 >= 0.21.3（`hermes --version`）。

### hermes 升级后插件失效

1. hermes 升级可能更换运行环境，重新运行安装脚本即可。
2. 若升级过程清理了依赖，脚本会自动补装。

### 指标无数据

1. 确认 AOM 凭证（Access Code / Prometheus ID）与端点正确。
2. 确认 `$HERMES_HOME/.env` 中 agentarts_agentops_otel_agent_aom_enable 未设为 false。
3. AOM 平台侧异常时（如服务端报错），联系 AOM 侧确认。

### 部分 Span 缺失

1. 确认 Hermes Agent 版本兼容性（>= 0.21.3）。
2. 确认工具确实被调用（终端有 preparing xxx 输出）。
3. 确认未使用 `-z` oneshot 模式，也未用非 TTY 的 `hermes chat -q`（两者均不加载插件、hooks 不触发）；需使用真实 PTY 交互会话，管道 stdin 会因 `NoConsoleScreenBufferError` 崩溃。

### Token 统计不准确

1. 确保使用最新版本的探针。
2. 某些模型可能不返回准确的 Token 数。
