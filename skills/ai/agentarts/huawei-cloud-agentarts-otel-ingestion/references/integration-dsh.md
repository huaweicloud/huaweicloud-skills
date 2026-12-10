> 本文档属于 huawei-cloud-agentarts-otel-ingestion Skill，供 AI 助手按需加载。

# DeepSeek Harness 接入观测

本文介绍如何将 DeepSeek Harness 接入华为云 AgentArts 观测服务，实现调用链追踪。DeepSeek Harness（简称 DSH）是 DeepSeek AI 官方开源的智能体运行框架，适用于代码开发（理解仓库、修复问题、开发功能、运行测试）、日常工作（整理资料、分析数据、撰写文档）、资料查证（搜索交叉验证、标注来源）、后台任务（运行脚本、批量处理）等场景。

AgentArts 观测插件基于 OpenTelemetry 标准采集数据：插件在会话启动时通过 DSH 插件机制自动加载，读取 DSH 的运行事件流（Agent 回合、推理步骤、模型调用、工具调用、子智能体委派），整理成 OTel 格式后，在每轮对话结束后批量导出。

数据流转过程：

```text
DeepSeek Harness运行时
  ├── DSH会话启动
  │     └── 加载已启用插件（agentarts-instrumentation-dsh）
  │           └── 采集运行事件
  │                 ├── Agent回合（invoke_agent）
  │                 ├── 推理步骤（react step）
  │                 ├── 模型调用（chat）
  │                 └── 工具调用（execute_tool）
  │
  └── Trace数据 ──OTLP gRPC──→ APM（调用链）
                                         │
                                         ▼
                               AgentArts观测平台展示
```

接入后，以下能力将被自动监控：

- Agent 执行链路（invoke_agent）：Agent 回合的完整生命周期。
- 推理步骤（react step）：每轮"模型推理 + 工具调用"的详细过程。
- LLM 调用（chat）：模型名称、Token 用量、缓存 Token、输入/输出内容、首 Token 时延（TTFT）。
- 工具调用（execute_tool）：工具名称、输入参数、返回结果、执行耗时。
- 子智能体委派：子 Agent 链路嵌套在父链路之下（父 turn 结束前启动的子 agent 串联到父 trace）。

支持两种接入方式：

- **AI 辅助接入**：将接入提示词交给 AI 编码助手自动完成（在接入中心复制提示词，粘贴到智能体对话框）。
- **手动接入**：复制并运行命令自助完成。

## 前提条件

- 已安装 DeepSeek Harness（桌面客户端或 CLI），DSH 版本 >= 0.2.1-rc.2。未安装时，可通过官方桌面客户端安装，或安装 Node.js 后执行 `npx @deepseek-ai/dsh web` 启动 Web UI，Node.js 版本 >= 24.9.0。
- 操作系统为 Windows 10 及以上 / Linux / macOS；执行配置脚本需要 Windows PowerShell 5.1 及以上，或 Linux/macOS 的 bash。
- DSH 有 desktop 与 web 两种运行形态：desktop 即上述桌面客户端，web 即上述 CLI 方式（`dsh web` 命令启动）。通过手动方式安装时，不同形态安装略有差异，详见步骤 3'。

> 注意：
>
> - 在 AgentArts 观测界面查看数据不收费，但数据上报会产生费用，调用链上报到 APM（应用性能管理服务），费用明细请参考 [APM 计费说明](https://support.huaweicloud.com/price-apm2/apm_07_0019.html)。计费方式是按需计费，并有一定量的免费额度，超出后按实际使用量收费。

## 接入步骤

> 以下安装与配置命令均为写操作，经用户确认后执行。

### 步骤 1：进入接入中心

1. 登录 [AgentArts 智能体平台](https://console.huaweicloud.com/agentarts/)，在左侧导航选择"观测与优化 > 观测"。
2. 单击"接入中心"页签，选择"DeepSeek Harness"卡片，进入接入页。

### 步骤 2：进行接入配置

1. 在接入页左侧"接入配置"区域，按实际环境选择。

   | 配置项 | 取值 | 说明 |
   | :--- | :--- | :--- |
   | 操作系统 | macOS / Linux / WSL；Windows | 选择不同系统，页面右侧接入命令自动切换为 bash 或 PowerShell 语法。 |
   | 连接方式 | 公网连接；内网连接 | 按智能体运行环境的网络情况选择。两种方式仅上报 endpoint 地址不同：选择内网连接时，平台提供内网对接地址，其余配置（Token、凭证、资源归属等）均不变。 |
   | 采集项 > Trace 数据 | 勾选 | 调用链数据。 |
   | 采集项 > Metric 数据 | 勾选 | 指标数据。 |
   | Input/Output 上报 | 开/关 | 是否采集大模型的输入/输出内容。 |

2. 输入 Agent 名称，单击"生成 APP Key"。随后，平台将生成该智能体相关的接入信息配置。

> 实体创建方式：建议直接在本页输入名称生成 APP Key，平台会按 DSH 类型创建实体（`agent_type=deepseekharness`）
> 并下发探针下载地址，控制台按框架筛选时可对应上。
>
> 若改用 API 方式自建实体（`CreateOpsAgentObservation --resource_type=agent`），实体类型会是 `agent`、无探针下载地址；
> 此时数据仍按 `gen_ai.resource.id` 正确归属、可在智能体列表查到调用链，但按框架筛选可能对不上。

### 步骤 3：接入探针方式一，AI 辅助接入

AI 辅助接入，是将探针安装的提示词复制到智能体代理中，为智能体快速添加观测功能。

1. 在接入中心页面复制提示词，将完整的提示词粘贴到您的智能体对话框中并发送。
2. 提示词中已经包含探针下载步骤，等待智能体安装完成探针后，与智能体进行对话，产生输入输出后，观测数据会被 AgentArts 平台采集呈现。

### 步骤 3'：接入探针方式二，手动安装

#### 确认 DeepSeek Harness 形态

DSH 有 desktop 与 web 两种形态（即桌面客户端或 CLI），安装与重启方式不同，安装插件前请先确认当前形态。

| 判断依据 | desktop 形态 | web 形态 |
| :--- | :--- | :--- |
| 启动方式 | 双击桌面客户端启动 | 命令行执行 `dsh web` 启动 |
| profile 名称 | desktop | web |
| 插件安装方式 | 客户端内 Plugins > Discover（插件市场） | `dsh plugin --profile web add` 命令 |
| 配置方式 | 相同（运行配置脚本，见步骤 4） | 相同（运行配置脚本，见步骤 4） |
| 重启方式 | 完全退出客户端（含系统托盘）后重新打开 | 终止并重新执行 `dsh web` |

#### 安装插件

##### desktop 形态

打开 DeepSeek Harness，进入插件页面。搜索 **agentarts-instrumentation-dsh** 插件，按照指引完成安装、启用。

探针安装完成后，参考后续"步骤 4：配置环境变量"，继续操作。

##### web 形态

执行以下命令安装探针插件。探针安装完成后，参考后续"步骤 4：配置环境变量"，继续操作。

macOS/Linux/WSL：

```bash
# 安装插件（web 形态）
dsh plugin --profile web add "agentarts-instrumentation-dsh"
# 确认安装结果（dsh.profile.bundles 列表中应出现插件名；仅在 dependencies 中出现不算成功）
grep -A8 '"bundles"' ~/.dsh/profiles/web/package.json
```

Windows（PowerShell）：

```powershell
# 安装插件（web 形态）
dsh plugin --profile web add "agentarts-instrumentation-dsh"
# 确认安装结果（dsh.profile.bundles 列表中应出现插件名；仅在 dependencies 中出现不算成功）
$pkg = [IO.File]::ReadAllText("$env:USERPROFILE\.dsh\profiles\web\package.json", [Text.Encoding]::UTF8) | ConvertFrom-Json
$pkg.dsh.profile.bundles
```

### 步骤 4：配置环境变量

无论哪种形态，本步骤均需执行，探针插件安装后不会自动上报，必须完成本步骤写入接入信息。各环境变量参数取值请在 AgentArts 平台获取。

Token 经 `DSH_AGENTARTS_APM_TOKEN` 环境变量传入，凭据不进命令历史与参数表；随后运行 configure 脚本写入接入配置，脚本路径区分 desktop / web profile；最后执行 `status` 子命令自检（不打印凭据）。

- configure 脚本不接受 `DomainId`/`ProjectId`（插件也不上报 `domain.id`、`gen_ai.project.id` 属性），按下方命令配置即可。
- `Endpoint` 必须带 `https://` 协议头（公网 443），只写 `host:port` 会连接失败。
- `ResourceType` 与实体类型保持一致：接入中心创建的 DSH 实体为 `deepseekharness`，缺省为 `agent`。
- 以安装后的脚本 `--help` 为准；官网页面参数表可能滞后（仍列 `-DomainId`/`-ProjectId` 与 `host:port` 写法），提示参数不存在的忽略即可。

#### desktop 形态

Windows（PowerShell）：

```powershell
# ===== 配置环境变量（凭据不进命令历史与参数表）=====
$env:DSH_AGENTARTS_APM_TOKEN = "<apm-token>"
# ===== 写入接入配置（脚本路径为 desktop profile）=====
$script = "$env:USERPROFILE\.dsh\profiles\desktop\node_modules\agentarts-instrumentation-dsh\configure\dsh-agentarts-plugin.ps1"
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
powershell -NoProfile -ExecutionPolicy Bypass -File $script `
  -AgentId <your-agent-id> `
  -ResourceType deepseekharness `
  -Endpoint "https://apm-access.<region>.myhuaweicloud.com" `
  -AgentName "<your-agent-name>" `
  -CaptureMessageContent true
# ===== 自检（不打印凭据）=====
powershell -NoProfile -ExecutionPolicy Bypass -File $script status
```

macOS：

```bash
# ===== 配置环境变量（凭据不进 shell 历史与参数表）=====
export DSH_AGENTARTS_APM_TOKEN="<apm-token>"
# ===== 写入接入配置（脚本路径为 desktop profile）=====
SCRIPT=~/.dsh/profiles/desktop/node_modules/agentarts-instrumentation-dsh/configure/dsh-agentarts-plugin.sh
bash "$SCRIPT" \
  --agent-id <your-agent-id> \
  --resource-type deepseekharness \
  --endpoint "https://apm-access.<region>.myhuaweicloud.com" \
  --agent-name "<your-agent-name>" \
  --capture-message-content true
# ===== 自检（不打印凭据）=====
bash "$SCRIPT" status
```

#### web 形态

macOS/Linux/WSL：

```bash
# ===== 配置环境变量（凭据不进 shell 历史与参数表）=====
export DSH_AGENTARTS_APM_TOKEN="<apm-token>"
# ===== 写入接入配置 =====
SCRIPT=~/.dsh/profiles/web/node_modules/agentarts-instrumentation-dsh/configure/dsh-agentarts-plugin.sh
bash "$SCRIPT" \
  --agent-id <your-agent-id> \
  --resource-type deepseekharness \
  --endpoint "https://apm-access.<region>.myhuaweicloud.com" \
  --agent-name "<your-agent-name>" \
  --capture-message-content true
# ===== 自检（不打印凭据）=====
bash "$SCRIPT" status
```

Windows（PowerShell）：

```powershell
# ===== 配置环境变量（凭据不进命令历史与参数表）=====
$env:DSH_AGENTARTS_APM_TOKEN = "<apm-token>"
# ===== 写入接入配置 =====
$script = "$env:USERPROFILE\.dsh\profiles\web\node_modules\agentarts-instrumentation-dsh\configure\dsh-agentarts-plugin.ps1"
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
powershell -NoProfile -ExecutionPolicy Bypass -File $script `
  -AgentId <your-agent-id> `
  -ResourceType deepseekharness `
  -Endpoint "https://apm-access.<region>.myhuaweicloud.com" `
  -AgentName "<your-agent-name>" `
  -CaptureMessageContent true
# ===== 自检（不打印凭据）=====
powershell -NoProfile -ExecutionPolicy Bypass -File $script status
```

### 步骤 5：重启 DeepSeek Harness

新安装的插件需要重启 DSH 加载生效。`dsh web` 是前台进程，需要在运行它的终端按 Ctrl+C 终止后重新启动。

**desktop 形态**：请完全退出客户端（含系统托盘）后重新打开。

**web 形态**：

macOS/Linux/WSL：

```bash
# Ctrl+C 终止后重新启动
dsh web
# 若为后台启动：
#   pkill -f "dsh web" || true
```

Windows（PowerShell）：

```powershell
# 在运行 dsh web 的窗口按 Ctrl+C 终止，然后重新启动
dsh web
# 若 dsh web 是后台启动的，先结束该进程再启动（谨慎：会终止当前会话）
#   Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*dsh*web*' } | Select-Object ProcessId,CommandLine
```

## 验证数据上报

1. 确认插件已加载。重启 DSH 后查看日志，出现以下内容说明加载成功：

   ```text
   [agentarts-dsh] plugin starting, version: 1.0.2
   [agentarts-dsh] config loaded: {... "apmEnabled":true ...}
   [agentarts-dsh] APM (Traces) initialized {"endpoint":"..."}
   [agentarts-dsh] plugin loaded successfully
   ```

   调用链在每轮对话结束后会批量导出，对应插件日志路径如下：

   ```text
   Windows : %USERPROFILE%\.dsh\plugins\agentarts-instrumentation-dsh\data\logs\plugin-YYYY-MM-DD.log
   Linux   : ~/.dsh/plugins/agentarts-instrumentation-dsh/data/logs/plugin-YYYY-MM-DD.log
   ```

2. 确认数据上报。发起一轮真实对话（发送问题，等待回答完成），等待 60~90 秒后查看日志，出现以下内容说明上报成功：

```text
[agentarts-dsh] APM (Traces) exporting {"spanCount":9,...}
[agentarts-dsh] APM (Traces) export SUCCESS {"spanCount":9,...}
```

## 配置参数说明

插件安装后，配置集中在 `~/.dsh/plugins/agentarts-instrumentation-dsh/config.json` 文件中，主要字段说明如下。

| 字段 | 说明 | 默认值 |
| :--- | :--- | :--- |
| enabled | 插件总开关。设为 false 时插件完全停止采集，不上报任何数据。 | true |
| agent_name | 智能体名称，用于平台侧识别与管理该智能体。 | - |
| user.id | 用户标识，用于按用户维度统计；留空时自动取主机名。 | 空 |
| outputDir | 日志与数据目录（插件日志写入该目录下的 data/logs）。 | 插件数据目录 |
| otel.agentarts_agentops_otel_agent_apm_enable | 是否上报调用链（Trace）。设为 false 时不建立 APM 通道。 | true |
| otel.agentarts_agentops_apm_exporter_endpoint | APM 上报地址，取接入页提供的 endpoint（必须带 `https://` 协议头）。 | - |
| otel.agentarts_agentops_apm_token | APM 接入凭证 Token。 | - |
| otel.agent_domain_id | 账号 domain ID。当前版本不再写入、也不上报该属性（无需配置）。 | - |
| otel.agentarts_project_id | 华为云项目 ID。当前版本不再写入、也不上报该属性（无需配置）。 | - |
| otel.agent_resource_id | Agent 资源 ID（即平台上的"智能体 ID"），用于数据归属到具体智能体。 | - |
| otel.resource_type | 资源类型，与实体 `agent_type` 一致（agent / deepseekharness / multiagents / workflow）。 | agent |
| features.captureMessageContent | 是否采集模型消息内容（输入/输出正文）。设为 false 时只上报调用链结构，不含内容文本。 | true |
| features.linkSubagentTrace | 是否把子 agent 串联到父 trace。设为 false 时子 agent 成为独立 Trace。 | true |
| features.debug | 是否输出 DEBUG 明细日志，排查问题时开启。 | false |
| features.logRetentionDays | 日志保留天数。设为 0 时关闭自动清理。 | 14 |

## 安全与隐私

插件会把 DSH 运行时数据发送到 AgentArts，默认会上报会话内容（gen_ai.input.messages、gen_ai.output.messages、系统提示词、工具调用参数与结果等）。若会话中可能出现敏感信息，请将 features.captureMessageContent 设为 false（热生效），或执行 -NoMessageContent 参数；关闭后仍上报调用链结构，但不含内容文本。

凭据以明文存放在 config.json 中，配置脚本会自动收紧文件权限（Windows 移除继承、仅当前用户可访问；Linux/macOS 收紧为仅属主可读写，即 600 权限），并对历史备份做同样处理，最多保留 5 份。请勿将该文件提交至代码仓库。

### 服务名与插件版本（重要）

插件会自动携带 `agent_resource_id`（`AgentArts.<agent_resource_id>.default`），无需额外配置，观测页可直接呈现。
若观测页查不到数据，先升级到最新插件并重启：

```bash
dsh plugin --profile <profile> add agentarts-instrumentation-dsh@latest
```

请勿手工修改平台提供的插件文件。

## 卸载

> 卸载为写操作，经用户确认后执行。

**web 形态**执行以下命令卸载插件：

```bash
dsh plugin --profile web remove agentarts-instrumentation-dsh
```

**desktop 形态**请在客户端 Plugins 页卸载。

配置文件不随卸载删除，如需清理请手动删除 `~/.dsh/plugins/agentarts-instrumentation-dsh/` 目录。

## 常见问题

### 装完插件后没有数据

按步骤排查：插件是否安装成功（dsh.profile.bundles 是否含插件名）→ 配置是否完成（config.json 存在且 otel 段有值，可执行脚本 status 子命令查看）→ 是否已重启 DSH。

### desktop 形态下执行 dsh plugin --profile desktop add 被拒绝

desktop profile 由桌面客户端独占管理，属预期行为，请按步骤 3' 的 desktop 形态操作：先下载探针包，再在客户端 Plugins 页面添加。

### Windows 提示"无法加载文件，因为在此系统上禁止运行脚本"

在同一窗口执行 `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`；若脚本来自网络下载，还需执行 `Unblock-File .\dsh-agentarts-plugin.ps1` 解除网络标记。

### 调用链无数据

1. 确认 agentarts_agentops_otel_agent_apm_enable 为 true，APM 地址与 Token 已配置（脚本 status 子命令确认 APM 为 on）。
2. 确认本机可访问 APM 端点。
3. 确认已完成至少一轮对话（对话结束后才批量导出）。
4. 查看日志是否有 APM (Traces) export SUCCESS。

### 日志出现 DEADLINE_EXCEEDED / UNAVAILABLE

弱网下首次建链可能超时。插件已内置 30 秒超时与最多 3 次重试（退避 2s/8s），看到 export failed, retrying 后跟 SUCCESS 属正常重试，数据不会丢失。

### 看不到 LLM 输入/输出内容

确认 features.captureMessageContent 为 true（或安装时未传 --capture-message-content false）。

### 子 agent 与父对话不在同一条调用链

子 agent 以父 turn 进行中的 root span 为父；若子 agent 在父 turn 结束后才启动，会形成独立 trace，此时仍可按 span 上的 dsh.session.parent_id 属性过滤聚合。

### DSH 升级后插件失效

按官方说明：升级后重新安装插件并重新执行接入配置即可恢复；若插件依赖在升级中被清理，安装脚本会自动补装。操作后可参照"验证数据上报"确认插件加载与导出正常。
