> 本文档属于 huawei-cloud-agentarts-otel-ingestion Skill，供 AI 助手按需加载。

# OpenClaw 接入观测

本文介绍如何将 OpenClaw Agent 接入华为云 AgentArts 观测服务，实现调用链追踪和业务指标监控。支持 **AI 辅助接入**（将接入提示词交给 AI 助手自动完成）与**手动接入**（复制并运行命令自助完成）两种方式。接入后无需修改业务代码，插件自动采集 Agent 调用、模型调用、工具调用等数据并上报。

OpenClaw 是一款开源的 AI Agent，提供工具调用、模型调用、多轮对话等能力。OpenClaw 可观测扩展插件（huawei-otel）是华为云 AgentArts 基于 OpenTelemetry 标准为 OpenClaw 开发的可观测采集插件。插件以 Node.js 扩展的形式安装到 OpenClaw 的扩展目录中，通过 OpenClaw 的运行时事件 Hook 机制采集数据，无需修改业务代码。

数据流转过程：

```text
OpenClaw Agent运行时
 ├── gateway加载huawei-otel插件
 │ └── 注册事件Hook
 │ ├── before_agent_run / agent_end Agent回合
 │ ├── model_call_started / model_call_ended 模型调用
 │ ├── llm_input / llm_output 输入输出
 │ ├── before_tool_call / after_tool_call 工具调用
 │ └── before_message_write 消息写入
 │
 └── Trace数据 ──OTLP gRPC──→ APM（调用链）
 │
 ▼
 AgentArts观测平台展示
```

接入后，以下能力将被自动监控：

- Agent 执行链路（invoke_agent）：Agent 回合的完整生命周期。
- 推理步骤（react step）：每轮"模型推理 + 工具调用"的详细过程。
- LLM 调用（chat）：模型名称、Token 用量、输入/输出内容、首 Token 时延。
- 工具调用（execute_tool）：工具名称、输入参数、返回结果、执行耗时。
- 技能调用（Skill）：技能名称、调用次数、耗时、错误数等指标。

安装脚本同时支持可选的 AOM 指标上报（Metrics 数据经 OTLP gRPC 上报到 AOM），见"AOM 指标上报"。

## 前提条件

- Node.js 版本 >= 20。
- OpenClaw 版本 >= 2026.7.1。

> 注意：
>
> - 在 AgentArts 观测界面查看数据不收费。
> - 但数据上报会产生费用：调用链上报到 APM（应用性能管理服务），费用明细请参考 [APM 计费说明](https://support.huaweicloud.com/price-apm2/apm_07_0019.html)。计费方式是按需计费，并有一定量的免费额度，超出后按实际使用量收费。
> - 若额外启用 AOM 指标上报，指标数据上报到 AOM 也会产生费用，费用明细请参考 [AOM 计费说明](https://support.huaweicloud.com/price-aom2/aom_07_0004.html)。

## 接入步骤

> 以下安装与配置命令均为写操作，经用户确认后执行。

### 步骤 1：进入接入中心

1. 登录 [AgentArts 智能体平台](https://console.huaweicloud.com/agentarts/)，在左侧导航选择"观测与优化 > 观测"。
2. 单击"接入中心"页签，选择"OpenClaw"卡片，进入接入页。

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

1. 下载探针包，并将下载的探针包解压到一个独立目录。

   ```bash
   # ===== 下载探针包 =====
   url="https://obs-apm2-cn-southwest-2.obs.cn-southwest-2.myhuaweicloud.com/PYTHON/version.26.11.30/huawei-openclaw-otel-plugin-1.0.1.tgz"
   curl -fsSL -o "$(basename "$url")" "$url"
   # ===== 解压探针包 =====
   mkdir -p openclaw-otel
   tar -xzf "$(basename "$url")" -C openclaw-otel
   cd openclaw-otel
   ```

2. 赋予安装脚本可执行权限。

   ```bash
   chmod +x install.sh
   ```

3. 执行以下命令安装探针，命令中的参数按实际替换。参数说明参考[参数说明](#参数说明)。

   ```bash
   # 安装（安装脚本自动发现同目录下的插件包及其 .sha256）
   ./install.sh \
     --agent-id <your-agent-id> \
     --apm-endpoint <apm-endpoint:port> \
     --apm-token <your-apm-token> \
     --agent-name <your-agent-name> \
     --content-capture true
   ```

   各环境变量参数请在 AgentArts 平台获取。

Windows（PowerShell）：

1. 下载探针包，并将下载的探针包解压到一个独立目录。

   ```powershell
   # ===== 下载探针包 =====
   $url = "https://obs-apm2-cn-southwest-2.obs.cn-southwest-2.myhuaweicloud.com/PYTHON/version.26.11.30/huawei-openclaw-otel-plugin-1.0.1.zip"
   Invoke-WebRequest -Uri $url -OutFile (Split-Path $url -Leaf)

   # ===== 解压探针包 =====
   Expand-Archive (Split-Path $url -Leaf) -DestinationPath .\openclaw-otel
   Set-Location .\openclaw-otel
   ```

2. 临时放开脚本执行权限。仅对当前窗口生效，不影响系统全局策略，关闭窗口后自动失效。

   ```powershell
   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
   ```

3. 执行以下命令安装探针，命令中的参数按实际替换。各环境变量参数请在 AgentArts 平台获取，参数说明参考[参数说明](#参数说明)。

   ```powershell
   # 安装（自动发现同目录下的 .zip 插件包）
   .\install.ps1 `
     --agent-id <your-agent-id> `
     --apm-endpoint <apm-endpoint:port> `
     --apm-token <your-apm-token> `
     --agent-name <your-agent-name> `
     --content-capture true
   ```

安装脚本只写入 `%USERPROFILE%\.openclaw\` 目录，无需管理员权限。

### 步骤 4：重启 gateway

安装完成后请手动重启 gateway 使其生效：

```bash
openclaw gateway restart
```

首次使用时若提示 `Gateway service missing`，需先安装并启动后台服务（Windows 会注册计划任务 `OpenClaw Gateway`，以 S4U 无人值守方式运行）：

```bash
openclaw gateway install
openclaw gateway start
```

> 请使用官方 `.zip` 产物包（`install.ps1` 在解压 `.tgz` 时会调用 `tar --force-local`，Windows 自带 bsdtar 不支持该参数而报错）；安装脚本会写入 `%USERPROFILE%\.openclaw\openclaw.json` 与 `.env`，无需管理员权限。

### 步骤 5：验证数据上报

1. 安装完成后，查看 OpenClaw gateway 日志确认插件已加载。日志文件位置：

   ```text
   # Linux / macOS
   /tmp/openclaw/openclaw-YYYY-MM-DD.log
   # Windows（官网路径）
   %TEMP%\openclaw\openclaw-YYYY-MM-DD.log
   # Windows（路径随 OpenClaw 版本可能变化）
   %USERPROFILE%\.openclaw\tmp\openclaw\openclaw-YYYY-MM-DD.log
   ```

   也可以用命令直接查看：

   ```bash
   openclaw logs --follow
   ```

   如果看到以下日志，说明插件已经成功加载并开始工作：

   ```text
   [huawei-otel] APM OTLP traces — exporting to <apm-endpoint>
   [huawei-otel] APM=on, content_capture=on
   [huawei-otel] registered 9 hooks: before_agent_run, agent_end, model_call_started, model_call_ended, llm_input, llm_output, before_tool_call, after_tool_call, before_message_write
   ```

   扩展：若额外启用了 AOM 指标上报，日志中还会出现 `[huawei-otel] AOM OTLP metrics — exporting to <aom-endpoint>`，且开关行为 `APM=on, AOM=on, content_capture=on`。

2. 触发 OpenClaw 会话，进入 AgentArts 平台观测功能中查看数据上报。登录 [AgentArts 智能体平台](https://console.huaweicloud.com/agentarts/)，在左侧导航栏选择"观测与优化 > 观测"，在"智能体列表"页面找到已接入的智能体，单击智能体名称进入详情页面，在"指标分析""调用链分析""会话分析"页签查看数据。

## 参数说明

安装脚本参数说明如下。

| 参数 | 是否必填 | 说明 |
| :--- | :--- | :--- |
| `--agent-id` | 是 | 智能体 ID。 |
| `--apm-endpoint` | 是 | APM 数据上报地址。 |
| `--apm-token` | 是 | APM 接入凭证 Token。 |
| `--agent-name` | 否 | 智能体名称。 |
| `--content-capture` | 否 | 是否采集 LLM 输入/输出文本内容，取值 true、false，默认 true；对应接入中心"Input/Output 数据采集"开关，写入 `~/.openclaw/.env` 变量 agentarts_agentops_otel_content_capture_enable。 |

### AOM 指标上报

官网手动接入命令只传 APM 参数，默认只上报 Trace。安装脚本仍支持以下可选参数（不在官网参数表中）：

| 参数 | 说明 |
| :--- | :--- |
| `--aom-endpoint` | AOM 数据上报地址，提供后默认启用指标导出。 |
| `--aom-access-code` | AOM 接入凭证 Access Code。 |
| `--aom-prometheus-id` | AOM Prometheus 实例 ID。 |
| `--apm-enable` | 是否启用调用链上报，取值 true、false，默认由 `--apm-endpoint` 推断。 |
| `--aom-enable` | 是否启用指标上报，取值 true、false，默认由 `--aom-endpoint` 推断。 |
| `--resource-type` | 仅为向后兼容保留，当前只接受 agent。 |
| `--export-timeout-ms` | OTLP 导出超时（毫秒），写入 OTEL_EXPORTER_OTLP_TIMEOUT，默认 25000。 |

说明：AOM 相关参数与凭证由安装脚本写入 `~/.openclaw/.env`（agentarts_agentops_aom_access_code、agentarts_agentops_aom_exporter_endpoint、
agentarts_agentops_aom_prometheus_id 等）；当前版安装脚本已不再接受 `--domain-id`、`--project-id` 参数。如平台侧要求额外环境变量，请按接入中心提示补齐并重启 gateway。

## 卸载

> 以下卸载命令为写操作，经用户确认后执行。

卸载脚本就在安装时解压出的产物包目录里（与 install.sh / install.ps1 同级），在该目录下执行：

```bash
# Linux / macOS
./uninstall.sh --yes
```

```powershell
# Windows
.\uninstall.ps1 --yes
```

卸载脚本会移除插件目录、清理 openclaw.json 中的插件配置、删除环境变量文件。加 `--yes`（或 `-y`）可跳过确认。

与安装一致，卸载脚本不会重启 gateway（避免中断正在运行的 agent 任务）。卸载完成后请手动重启使其生效：

```bash
openclaw gateway restart
```

## 常见问题

### 插件未加载（日志中无 huawei-otel）

依次检查以下项目：

1. 检查 `~/.openclaw/openclaw.json` 文件中 plugins.allow 配置项是否包含 huawei-otel。
2. 检查 openclaw.json 中 plugins.load.paths 是否包含扩展目录路径。
3. 检查 `~/.openclaw/extensions/huawei-otel/dist/index.js` 文件是否存在。
4. 检查 `~/.openclaw/extensions/huawei-otel/node_modules/` 目录下的依赖是否安装完整。

如以上检查均正常但仍无插件日志，建议重新执行安装脚本。

### 安装脚本提示校验和不匹配

日志出现 Checksum mismatch：

1. 插件包在下载或传输过程中可能已损坏，请重新解压产物包。
2. 确认插件包与同名 .sha256 来自同一次发布（都在产物包内，正常情况不会错配）。
3. 如果 .sha256 缺失，安装只会告警并继续；此时无法确认包完整性，建议重新下载产物包。

### Windows 提示无法加载文件，因为在此系统上禁止运行脚本

执行 install.ps1 时报 UnauthorizedAccess：

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

在当前窗口重新执行即可，无需修改系统级策略。

### 日志出现 Protocol error，导出失败

现象：`[huawei-otel][trace] export result: code=1, error=14 UNAVAILABLE ... Protocol error`

原因：`.env` 中 `agentarts_agentops_apm_exporter_endpoint` 缺少协议头时，插件会按 `http://` 连接；访问 443 端口即出现 TLS 协议错误。

处理：改为 `agentarts_agentops_apm_exporter_endpoint=https://<apm-endpoint>:443`，然后 `openclaw gateway restart`。官网手动接入示例写作 `apm-endpoint:port`，实际取值以接入中心生成的地址为准；公网 endpoint 需带 `https://`。

### 日志出现 AsyncLocalStorage patch failed

现象：`[huawei-otel] AsyncLocalStorage patch failed after 60 attempts (120s) — hook injection disabled, spans may not appear in agent runs`

原因：网关冷启动较慢，默认 120 秒等待窗口内 host 内部结构尚未就绪。

处理：在 `~/.openclaw/.env` 增加 `huawei_otel_patch_timeout_ms=300000`，重启 gateway。正常时日志应出现 `registered 9 hooks`，且不再出现该告警。

网关冷启动可能持续 3~4 分钟（bind 约 84 秒、插件加载约 124 秒），重启后需等待足够时间再核对日志，否则容易误判为插件未加载；安装脚本提示“无法刷新插件注册表（record-missing）”属正常告警，不影响加载。

### 调用链无数据

1. 确认 apm_enable=true，且 apm_exporter_endpoint 和 apm_token 已正确配置。
2. 确认目标节点能够访问 APM 端点，可通过 `curl <endpoint>` 命令验证网络连通性。
3. 确认已通过 OpenClaw 发起实际的 Agent 对话活动（发送消息触发 LLM 调用）。
4. 查看 gateway 日志中是否出现 `export result: code=0, error=none`。

### 调用链中看不到 LLM 输入/输出内容

1. 确认 content_capture_enable=true（默认已开启）。
2. 确认 openclaw.json 中已配置 hooks.allowConversationAccess: true。
3. 中间推理步骤的内容由插件自动补全，无需额外配置。

### 技能指标始终为 0

技能指标仅在检测到 Skill 相关的工具调用时触发，普通工具调用（如 exec、calculator 等）不会产生技能指标。满足以下条件之一时才会触发技能指标采集：

1. 工具调用参数中包含 `skills/<name>/` 路径模式（如 OpenClaw 技能目录下的 `skills/hatch-pet/` 结构）。
2. 工具调用参数中包含 `<name>/SKILL.md` 文件路径模式（如技能目录中 `hatch-pet/SKILL.md` 形式的文件名）。
3. 工具名匹配技能名单（如 Skill、load_skill、read_skill、skill_view、skill_manage 等）。

### 指标无数据

1. 确认 aom_enable=true（使用 AOM 可选参数安装后默认开启）。
2. 确认已配置 aom_access_code、aom_exporter_endpoint、aom_prometheus_id 三个参数。
3. 如接入中心要求华为云项目 ID，确认对应环境变量已按提示配置。
4. 指标上报存在 15 秒周期延迟，请等待后再查询。

### AOM 认证失败

日志出现 `UNAUTHENTICATED: accesscode_does_not_match_the_projectId` 错误：

1. 确认 aom_access_code 与 agentarts_project_id 是同一账号下的一对凭证。
2. 确认 aom_prometheus_id 属于同一 AOM 实例。
3. 登录 AgentArts 平台，重新创建"OpenClaw"智能体，获取最新凭证参数，并重新执行安装脚本。

### 全局 Provider 冲突警告

日志中出现以下 WARN 日志属于正常行为，不影响数据上报：

```text
[huawei-otel] a global OTel TracerProvider/MeterProvider is already registered by another component.
```

插件使用独立的 Provider 实例，业务属性注入和指标记录不受影响。
