> 本文档属于 huawei-cloud-agentarts-otel-ingestion Skill，供 AI 助手按需加载。

# OpenCode 接入观测

本文介绍如何将 OpenCode Agent 接入华为云 AgentArts 观测服务，实现调用链追踪和业务指标监控。支持 **AI 辅助接入**（将接入提示词交给 AI 助手自动完成）与**手动接入**（复制并运行命令自助完成）两种方式。接入后无需修改业务代码，插件自动采集 Agent 调用、模型调用、工具调用等数据并上报。

OpenCode 是一款 AI 编程助手，可以在终端中直接运行，帮助用户完成代码编写、代码分析等任务。OpenCode Metrics 插件用于对 OpenCode 智能体进行可观测，插件本质上是一段 JavaScript 程序（编译为 plugin.mjs，自包含全部依赖），运行在 OpenCode 进程内，直接读取 OpenCode 的运行事件，将数据整理成 OTel 格式后上报到 AgentArts。

数据流转过程：

```text
OpenCode Agent运行时
 ├── 加载opencode-metrics插件（plugin.mjs）
 │ ├── 采集Agent调用事件
 │ ├── 采集模型调用事件
 │ └── 采集工具调用事件
 │
 └── Trace数据 ──OTLP gRPC──→ APM（调用链）
 │
 ▼
 AgentArts观测平台展示
```

接入后，以下能力将被自动监控：

- Agent 执行链路：Agent 调用、Turn 回合的完整生命周期。
- LLM 调用（chat）：模型名称、Token 用量、输入/输出内容、首 Token 时延。
- 工具调用（Tool）：工具名称、参数、返回结果、执行耗时。
- 技能调用（Skill）：技能名称、调用次数、耗时等指标。

**快速入门：**

前提：本地已安装 OpenCode（版本 >= 1.x 且 < 2.x），且 OpenCode 首次启动后已自动生成 opencode.json 配置文件。

1. 在 AgentArts 接入中心创建 OpenCode 智能体，获取接入参数。
2. 下载 1.0.1 探针包并解压到独立目录，运行 `install_opencode_probe.sh`（Windows 为 `install_opencode_probe.ps1`）完成安装。
3. 重启 OpenCode，触发会话后在 AgentArts 观测页面查看调用链和指标数据。

详细步骤见下方接入步骤。

## 前提条件

- Python 环境版本 >= 3.9。
- OpenCode 版本 >= 1.x 且 < 2.x。
- 已安装 OpenCode，且 OpenCode 首次启动后已自动生成全局配置文件 opencode.json。
- 目标节点上已存在 OpenCode 的插件目录 `~/.opencode/plugins/`（若不存在，部署步骤会创建）。

> 注意：
>
> - 在 AgentArts 观测界面查看数据不收费。
> - 但数据上报会产生费用：调用链上报到 APM（应用性能管理服务），费用明细请参考 [APM 计费说明](https://support.huaweicloud.com/price-apm2/apm_07_0019.html)。计费方式是按需计费，并有一定量的免费额度，超出后按实际使用量收费。
> - 若通过可选参数额外启用 AOM 指标上报，指标数据上报到 AOM 也会产生费用，费用明细请参考 [AOM 计费说明](https://support.huaweicloud.com/price-aom2/aom_07_0004.html)。

## 接入步骤

> 以下安装与配置命令均为写操作，经用户确认后执行。

### 步骤 1：进入接入中心

1. 登录 [AgentArts 智能体平台](https://console.huaweicloud.com/agentarts/)，在左侧导航选择"观测与优化 > 观测"。
2. 单击"接入中心"页签，选择"OpenCode"卡片，进入接入页。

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

1. 下载探针包，将下载的探针包解压到一个独立目录。

   ```bash
   # 1) 下载探针包
   curl -fsSL -o huaweicloud-opentelemetry-instrumentation-opencode-1.0.1.tgz \
     "https://obs-apm2-cn-southwest-2.obs.cn-southwest-2.myhuaweicloud.com/PYTHON/version.26.11.30/huaweicloud-opentelemetry-instrumentation-opencode-1.0.1.tgz"
   # 2) 解压到一个独立目录
   mkdir -p opencode-probe
   tar -xzf huaweicloud-opentelemetry-instrumentation-opencode-1.0.1.tgz -C opencode-probe
   cd opencode-probe
   ```

2. 赋予安装脚本可执行权限。

   ```bash
   chmod +x ./install_opencode_probe.sh
   ```

3. 执行以下命令安装探针，命令中的参数按实际替换。各环境变量参数请在 AgentArts 平台获取。

   ```bash
   ./install_opencode_probe.sh \
     --agent-id <your-agent-id> \
     --domain-id <your-domain-id> \
     --project-id <your-project-id> \
     --endpoint <apm-endpoint:port> \
     --token <your-apm-token> \
     --capture-message-content true
   ```

Windows（PowerShell）：

1. 下载探针包，将下载的探针包解压到一个独立目录。

   ```powershell
   Invoke-WebRequest -Uri "https://obs-apm2-cn-southwest-2.obs.cn-southwest-2.myhuaweicloud.com/PYTHON/version.26.11.30/huaweicloud-opentelemetry-instrumentation-opencode-1.0.1.zip" -OutFile "huaweicloud-opentelemetry-instrumentation-opencode-1.0.1.zip"
   Expand-Archive .\huaweicloud-opentelemetry-instrumentation-opencode-1.0.1.zip -DestinationPath .\opencode-probe
   Set-Location .\opencode-probe
   ```

2. 临时放开脚本执行权限。仅对当前窗口生效，不影响系统全局策略，关闭窗口后自动失效。

   ```powershell
   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
   ```

3. 执行以下命令安装探针，命令中的参数按实际替换。各环境变量参数请在 AgentArts 平台获取。

   ```powershell
   .\install_opencode_probe.ps1 `
     -agent-id <your-agent-id> `
     -domain-id <your-domain-id> `
     -project-id <your-project-id> `
     -endpoint <apm-endpoint:port> `
     -token <your-apm-token> `
     -capture-message-content true
   ```

> 说明：
>
> - 官网手动接入示例中 endpoint 写作 `apm-endpoint:port`，实际取值以接入中心生成的接入信息为准。
> - 安装脚本会自动完成插件文件复制、config.json 生成，并把插件注册到 `~/.config/opencode/opencode.json`（注册前会自动备份原文件）。
> - 探针包下载与安装目录可保留，卸载时直接复用；探针升级后重新执行本步骤即可。

### 步骤 4：重启 OpenCode

安装完成后请手动重启 OpenCode 使其生效，在任意目录启动 OpenCode：

```bash
opencode
```

### 步骤 5：验证数据上报

1. 验证 OpenCode Metrics 插件是否正常加载。重启 OpenCode 后，执行以下命令检查插件是否加载成功：

   打开 `~/.opencode-metrics/data/logs/` 目录下的 `plugin-*.log`（按天滚动），先确认日志目录已生成，再查看最近 20 行，确认插件初始化成功、无报错。

   正常情况下，日志应包含以下关键信息：

   - `[opencode-metrics] OTel init config: {...}`：初始化配置加载成功
   - `[opencode-metrics] AsyncLocalStorageContextManager registered`：上下文管理器注册成功
   - `[opencode-metrics] APM (Traces) initialized`：APM Trace 初始化成功

2. 触发 OpenCode 会话，验证数据上报。在 OpenCode 中做一轮问答后，触发数据上报，然后执行以下命令查看日志：

   ```bash
   tail -50 ~/.opencode-metrics/data/logs/plugin-*.log
   ```

   正常情况下，日志应包含以下关键信息：

   - `OTel processTurn: <turnId> events: N`：事件采集成功
   - `APM (Traces) export SUCCESS {spanCount: N, ...}`：Trace 上报成功

   若通过可选参数启用了 AOM 指标上报，日志还会出现 `AOM (Metrics) initialized` 与 `AOM (Metrics) export SUCCESS {totalDataPoints: N, ...}`（按 collectInterval 周期，默认每 30 秒一次）。

### 步骤 6：查看监控数据

与智能体进行问答交互，数据上报成功后，可在 AgentArts 智能体平台的观测功能中查看监控数据。

1. 登录 [AgentArts 智能体平台](https://console.huaweicloud.com/agentarts/)。
2. 在左侧导航栏选择"观测与优化 > 观测"。
3. 在"智能体列表"页面，找到已接入的智能体，单击智能体名称进入详情页面。

在"指标分析"页签中，可以查看 Tokens 消耗、模型调用次数、模型调用平均耗时、模型调用成功率、会话数、响应成功率等关键业务指标；在"调用链分析"页签中，可以查看完整的 Trace 调用链路、各 Span 类型的层级关系及各节点耗时；在"会话分析"页签中，可以查看智能体与用户对话的历史数据。

## 参数说明

安装脚本参数说明如下。

| 参数 | 是否必填 | 说明 |
| :--- | :--- | :--- |
| `--agent-id` | 是 | OpenCode 智能体 ID，取自 AgentArts 接入中心。 |
| `--domain-id` | 是 | 账号 domain ID。 |
| `--project-id` | 是 | 华为云项目 ID。 |
| `--endpoint` | 是 | APM 数据上报地址（endpoint:port）。 |
| `--token` | 是 | APM 接入凭证 Token。 |
| `--capture-message-content` | 否 | 是否采集 LLM 输入/输出内容，取值 true、false，默认 true；对应接入中心"Input/Output 上报"开关。 |

### 可选参数

以下参数不在官网手动接入命令中，但安装脚本仍支持（可通过 `--help` 查看），按需使用：

| 参数 | 说明 |
| :--- | :--- |
| `--aom-endpoint` | AOM 数据上报地址（host:port），与 `--aom-access-code`、`--aom-prometheus-id` 同时提供时启用 AOM 指标上报。 |
| `--aom-access-code` | AOM 接入凭证 Access Code。 |
| `--aom-prometheus-id` | AOM Prometheus 实例 ID。 |
| `--resource-type` | 智能体类型：agent（默认）、multiagents、workflow。 |
| `--opencode-plugins-dir` | 插件安装目录，默认 `~/.opencode/plugins/opencode-metrics`。 |
| `--metrics-dir` | 插件数据/配置根目录，默认 `~/.opencode-metrics`。 |
| `--opencode-config` | OpenCode 主配置文件路径，默认 `~/.config/opencode/opencode.json`。 |
| `--skip-register` | 只部署文件，不修改 opencode.json。 |

## 部署后的文件布局

安装脚本部署完成后的最终文件布局如下：

```text
~/.config/opencode/
└── opencode.json # OpenCode主配置（脚本自动追加plugin注册）
~/.opencode/
└── plugins/
    └── opencode-metrics/
        ├── plugin.mjs # 插件主程序（自包含全部依赖）
        └── package.json # 插件元数据
~/.opencode-metrics/ # 插件数据/配置根目录
├── config.json # 插件配置（含OTel上报参数）
└── data/
    └── logs/
        └── plugin-YYYY-MM-DD.log # 插件运行日志（按天滚动，自动创建）
```

## 配置说明

插件安装后，所有配置集中在 `~/.opencode-metrics/config.json` 中，由安装脚本根据传入参数自动生成，也可手动编辑。config.json 包含 OTel 上报参数、功能开关等，模板如下：

```json
{
  "version": "3.0.0",
  "enabled": true,
  "outputDir": "<用户主目录>/.opencode-metrics/data",
  "user.id": "",
  "collectInterval": 30000,
  "features": {
    "debug": false,
    "captureMessageContent": true
  },
  "otel": {
    "agentarts_agentops_otel_agent_apm_enable": true,
    "agentarts_agentops_otel_agent_aom_enable": false,
    "agent_domain_id": "<AGENT_DOMAIN_ID>",
    "agentarts_project_id": "<AGENTARTS_PROJECT_ID>",
    "agent_resource_id": "<AGENT_RESOURCE_ID>",
    "resource_type": "agent",
    "agentarts_agentops_apm_token": "<APM_TOKEN>",
    "agentarts_agentops_apm_exporter_endpoint": "<APM_ENDPOINT>",
    "agentarts_agentops_aom_access_code": "",
    "agentarts_agentops_aom_exporter_endpoint": "",
    "agentarts_agentops_aom_prometheus_id": ""
  }
}
```

| 参数 | 是否必填 | 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| version | 是 | - | 版本号。 |
| enabled | 是 | true | 插件总开关。false 时插件完全休眠，不采集、不上报。 |
| outputDir | 否 | 插件数据目录下 data 子目录 | 日志输出目录（日志文件 logs/plugin-YYYY-MM-DD.log），默认为 `<用户主目录>/.opencode-metrics/data`。 |
| user.id | 否 | 空 | 用户 ID（注入 user.id，Span 与 Metrics 均生效）。为空/不设置则兜底主机名。 |
| collectInterval | 否 | 30000 | 采集上报周期（ms），默认 30000（30 秒）。 |
| features.debug | 否 | false | debug 日志开关。为 true 时打印上报属性明细等 DEBUG 日志，排查问题时使用。 |
| features.captureMessageContent | 否 | true | 是否采集 Trace 输入/输出消息内容。为 false 时，Trace 各 Span 不携带 input.value、output.value、gen_ai.input.messages、gen_ai.output.messages、gen_ai.tool.call.arguments、gen_ai.tool.call.result 等内容属性。 |
| otel.agentarts_agentops_otel_agent_apm_enable | 是 | true | APM（Trace 调用链数据）上报开关。 |
| otel.agentarts_agentops_otel_agent_aom_enable | 否 | false | AOM（Metrics 指标数据）上报开关，三项 AOM 参数齐全时由脚本自动置为 true。 |
| otel.agent_domain_id | 是 | - | 账号 domain ID。 |
| otel.agentarts_project_id | 是 | - | 华为云项目 ID。 |
| otel.agent_resource_id | 是 | - | 智能体 ID。 |
| otel.resource_type | 否 | agent | 智能体类型：agent（单智能体）、multiagents（多智能体）、workflow（工作流）。 |
| otel.agentarts_agentops_apm_token | 是 | - | APM 接入凭证 Token。 |
| otel.agentarts_agentops_apm_exporter_endpoint | 是 | - | APM 数据上报地址。 |
| otel.agentarts_agentops_aom_access_code | 否 | - | AOM 接入凭证 Access Code，启用 AOM 指标上报时必填。 |
| otel.agentarts_agentops_aom_exporter_endpoint | 否 | - | AOM 数据上报地址，启用 AOM 指标上报时必填。 |
| otel.agentarts_agentops_aom_prometheus_id | 否 | - | AOM Prometheus 实例 ID，启用 AOM 指标上报时必填。 |

### 内容采集控制

默认情况下，插件会采集 trace 输入/输出消息内容。如需关闭（隐私或合规场景），在 config.json 中设置：

```json
"features": {
  "captureMessageContent": false
}
```

关闭后，trace 各 span 不携带 input.value、output.value、gen_ai.input.messages、gen_ai.output.messages、gen_ai.tool.call.arguments、gen_ai.tool.call.result 等内容属性。模型名、Token 用量、耗时、调用链结构、工具名称等非内容属性不受影响。

### 开启调试日志

排查问题时，在 config.json 中设置：

```json
"features": {
  "debug": true
}
```

开启后，日志中会打印 DEBUG 信息。排查完成后建议关闭，减少日志量。

### 用户 ID 注入

插件支持把用户标识注入到 user.id 属性中，用于按用户维度统计和过滤。在 config.json 中配置：

```json
"user.id": "<your-user-id>"
```

如果不设置或留空，插件会使用主机名作为兜底值。多用户共享主机时，建议显式设置以区分不同用户。

### 插件注册与路径格式

- opencode.json 是 OpenCode 的全局主配置文件，位于用户配置目录。注意是 `~/.config/opencode/`，不是 `~/.opencode/`。Linux/macOS 路径：`~/.config/opencode/opencode.json`；Windows 路径：`<用户主目录>\.config\opencode\opencode.json`。
- 安装脚本会自动追加 plugin 配置，并将 `~/.opencode/plugins/opencode-metrics/plugin.mjs` 转换为 file:// URL；编辑时只追加 plugin 数组条目，不要覆盖文件里已有的其他字段。
- file:// URL 斜杠数按平台区分：Windows 两个斜杠，如 `file://C:/Users/...`（使用正斜杠，盘符后没有额外的斜杠）；macOS/Linux 三个斜杠，如 `file:///Users/<用户名>/.opencode/plugins/opencode-metrics/plugin.mjs`。

### 服务名

插件会自动解析 `service.name`：`app` 取 `AgentArts`，`component` 优先取 `component_name`，未设置时取
`agent_resource_id`，最终形如 `AgentArts.<agent_resource_id>.default`，观测页可直接呈现，无需手工配置。

- AgentArts 归属由 `gen_ai.resource.id` 决定，接入时确保该属性为本智能体的 `agent_resource_id`。
- 请勿修改平台提供的插件文件；如观测页无数据，先确认安装的是最新版探针包。

## 卸载

> 以下卸载操作为写操作，经用户确认后执行。

官网未提供卸载章节，以下方式基于探针包内提供的卸载脚本。卸载脚本位于探针包解压目录（与 `install_opencode_probe.sh` / `install_opencode_probe.ps1` 同级），在该目录下执行：

```bash
# Linux / macOS
chmod +x ./uninstall_opencode_probe.sh
./uninstall_opencode_probe.sh --yes
```

```powershell
# Windows
.\uninstall_opencode_probe.ps1 -Yes
```

卸载脚本会移除 `~/.opencode/plugins/opencode-metrics/` 插件目录、删除 `~/.opencode-metrics/config.json`、
清理 `opencode.json` 中的插件注册条目（修改前自动备份），并删除日志文件；
可用 `--keep-config`、`--keep-logs`、`--keep-opencode-json` 保留对应内容，`--dry-run` 仅预览。
卸载完成后重启 OpenCode 使变更生效。

## 常见问题

### 插件未加载

现象：日志目录下没有生成 plugin-\*.log 文件，或者日志文件长时间为空。

排查步骤：

1. 确认 `~/.config/opencode/opencode.json` 中的 plugin 配置已经追加，路径格式正确。
2. 确认 plugin.mjs 文件存在于配置中指定的路径下。
3. 重启 OpenCode 后再次检查。
4. 如果 opencode.json 的 plugin 路径是 file:// URL，检查斜杠数量是否符合平台要求（Windows 两个斜杠，macOS/Linux 三个斜杠）。

### 页面指标为 0，但日志显示 SUCCESS

现象：日志中显示 `APM (Traces) export SUCCESS`，但 AgentArts 中查不到数据或数据为 0。

排查步骤：

1. 检查 config.json 中的 agent_resource_id 是否与 AgentArts 中绑定的 OpenCode 智能体 ID 一致。不一致会导致页面看不到数据。
2. 检查 agent_domain_id 和 agentarts_project_id 是否正确。
3. 检查 resource_type 是否与实际智能体类型一致（agent / multiagents / workflow）。

### 页面 Skill 数为 0

现象：AgentArts 平台中 Skill 相关指标为 0。

排查步骤：

1. 确认使用 OpenCode 执行任务过程中是否有调用 Skill。
2. 确认 Skill 调用走的是可被插件采集的路径。若 Skill 走 command 路径，可能不被采集。
3. 查看日志中是否有 skillCallCount.add 输出，确认 Skill 调用已被记录。

### 日志中出现 AOM export FAILED

现象：AOM 上报失败，日志中出现 AOM export FAILED。

排查步骤：

1. 检查 config.json 中 agentarts_agentops_aom_access_code 的值是否与 AgentArts 平台提供的一致。
2. 检查 agentarts_agentops_aom_exporter_endpoint 取值是否正确。
3. 检查网络连接，确保目标节点能访问 AOM 的 endpoint。

### ~/.config/opencode/ 与 ~/.opencode/ 目录混淆

opencode.json（OpenCode 全局主配置，用于注册 plugin）位于 `~/.config/opencode/`；`~/.opencode/plugins/` 是插件安装目录（存放 plugin.mjs 和 package.json）。
若误将 opencode.json 放到 `~/.opencode/` 下，plugin 注册不会生效。Linux/macOS 路径为 `~/.config/opencode/opencode.json`，Windows 路径为 `<用户主目录>\.config\opencode\opencode.json`。
