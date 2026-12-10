# Pi 框架接入观测

> 本文档属于 huawei-cloud-agentarts-otel-ingestion Skill，供 AI 助手按需加载。

观测功能支持对 Pi 框架（pi-agent-core / pi-coding-agent）开发的智能体进行可观测。Pi 探针是华为云 AgentArts 产品自研的 TypeScript 语言可观测采集探针，基于 OpenTelemetry 标准实现数据采集与上报能力。

本文介绍如何将 Pi 框架应用接入 AgentArts 的观测功能，以帮助用户实时了解 AI 应用运行状态，支持 **AI 辅助接入**（将接入提示词交给 AI 助手自动完成）与 **手动接入**（复制并运行命令自助完成）两种方式。

## 探针工作方式

Pi 探针以 npm 包形式安装到应用根目录，通过 `NODE_OPTIONS=--import` 预加载 `bootstrap.mjs`，在 Pi 应用进程内完成插桩与上报：

- 探针随 Pi 应用一起启动，运行在同一个 Node 进程中，不修改业务代码。
- 框架运行时的内部执行过程以结构化事件的形式供探针采集，探针把事件写成 JSONL 文件（本地旁路数据，默认目录 `.pi/events`）。
- 探针在同一进程内依据事件的 `operation_id` 与 `parent_operation_id` 重建出完整的 OpenTelemetry Span 调用链，并通过 OTLP 上报到 AgentArts。

接入后，以下能力将被自动监控：

- Agent 执行链路（agent/turn/step 的层级关系及各节点耗时）。
- LLM 调用（模型名称、Token 用量、输入/输出内容、首 Token 耗时 TTFT）。
- 工具调用（Tool name、参数、返回结果、调用耗时）。
- 会话生命周期（session.start/session.end）。
- 错误事件（error 事件及 is_error 标记）。

## 前提条件

| 依赖项 | 要求 |
| --- | --- |
| Node.js | >= 20.6 |
| Pi 框架 | 已安装 `@earendil-works/pi-agent-core` 与 `@earendil-works/pi-ai`，两包版本一致且 >= 0.85.0 |
| 应用目录 | 在应用根目录（含 `package.json`，且依赖中包含上述 Pi 框架包）下执行安装与启动命令 |

其他要求与说明：

- TS 探针运行在 Pi 应用进程内但不修改业务代码；JSONL 事件文件作为本地旁路数据写入默认目录 `.pi/events`。
- `auto` 模式下，Coding Extension 会通过全局标记自动让 Core 探针停止写入，不会产生重复事件。
- 不要设置 `OTEL_SERVICE_NAME`。APM 凭证齐备时，上报侧固定使用 `AgentArts.<智能体资源ID>.default` 作为服务名，其中的智能体资源 ID 取自 `PI_GEN_AI_RESOURCE_ID`，从而使每个智能体在 APM 侧各成独立服务。

费用说明：

- 在 AgentArts 观测界面查看数据不收费。
- 数据上报会产生费用：调用链上报到 APM（应用性能管理服务），费用明细请参考 [APM计费说明](https://support.huaweicloud.com/price-apm2/apm_07_0019.html)。APM 按需计费并有一定量的免费额度，超出后按实际使用量收费。

## 接入步骤

### 步骤 1：进入接入中心

1. 登录 [AgentArts 智能体平台](https://console.huaweicloud.com/agentarts/)，在左侧导航选择"观测与优化 > 观测"。
2. 单击"接入中心"页签，选择"Pi"卡片，进入接入页。

### 步骤 2：进行接入配置

在接入页左侧"接入配置"区域，按实际环境选择。

**表 1** 接入配置说明

| 配置项 | 取值 | 说明 |
| --- | --- | --- |
| 操作系统 | macOS / Linux / WSL；Windows | 选择不同系统，页面右侧接入命令自动切换为 bash 或 PowerShell 语法。 |
| 连接方式 | 公网连接；内网连接 | 按智能体运行环境的网络情况选择。两种方式仅上报 endpoint 地址不同：选择内网连接时，平台提供内网对接地址，其余配置（Token、凭证、资源归属等）均不变。 |
| 采集项 > Trace 数据 | 勾选 | 调用链数据。 |
| 采集项 > Metric 数据 | 勾选 | 指标数据。 |
| Input/Output 上报 | 开/关 | 是否采集大模型的输入/输出内容。 |

输入 Agent 名称，单击"生成 APP Key"。随后，平台将生成该智能体相关的接入信息配置。

### 步骤 3：安装探针

macOS / Linux / WSL 环境：

```bash
# 在应用根目录下执行（目录不对直接报错退出，不会静默 0 条上报）
APP_DIR="$(pwd)"
if [ ! -f "$APP_DIR/package.json" ]; then
  echo "当前目录不是应用根目录（$APP_DIR 下没有 package.json），请先 cd 到应用根目录后重试。" >&2
  exit 1
fi

# 下载并安装探针包（运行时依赖已全部内置，离线安装不需要访问 npm 仓库）
# 下载地址由接入页提供；保留下发包的真实文件名，先截掉 URL 上的 ?AccessKeyId=...&Signature=... 查询串
PROBE_URL="https://obs-apm2-cn-southwest-2.obs.cn-southwest-2.myhuaweicloud.com/PYTHON/version.26.11.30/huaweicloud-opentelemetry-instrumentation-pi-1.0.1.tgz"
TGZ="$APP_DIR/$(basename "${PROBE_URL%%[?#]*}")"
curl -fL "$PROBE_URL" -o "$TGZ"

# 安装探针（自包含 tgz）
npm install "$TGZ"

# 校验探针已落地（bootstrap.mjs 与 patch.js 都在 node_modules 内的探针包目录下）
test -f node_modules/huaweicloud-opentelemetry-instrumentation-pi/bootstrap.mjs && echo "bootstrap.mjs ok"
test -f node_modules/huaweicloud-opentelemetry-instrumentation-pi/pi_node/pi_agent_core/dist/src/patch.js && echo "patch.js ok"
```

Windows（PowerShell）环境：

```powershell
# 在应用根目录下执行（目录不对直接报错退出，不会静默 0 条上报）
# PowerShell 5.1 默认按 GBK 处理字符串，中文会乱码；切到 UTF-8 代码页。PowerShell 7 默认即 UTF-8，此行无副作用可保留。
chcp 65001 > $null
$AppDir = (Get-Location).Path
if (-not (Test-Path (Join-Path $AppDir "package.json"))) {
  throw "当前目录不是应用根目录（$AppDir 下没有 package.json），请先 cd 到应用根目录后重试。"
}

# 下载并安装探针包（运行时依赖已全部内置，离线安装不需要访问 npm 仓库）
# 下载地址由接入页提供；保留下发包的真实文件名，先截掉 URL 上的签名查询串
$ProbeUrl = "https://obs-apm2-cn-southwest-2.obs.cn-southwest-2.myhuaweicloud.com/PYTHON/version.26.11.30/huaweicloud-opentelemetry-instrumentation-pi-1.0.1.tgz"
$Tgz = Join-Path $AppDir (Split-Path (($ProbeUrl -split '[?#]')[0]) -Leaf)
Invoke-WebRequest -Uri $ProbeUrl -OutFile $Tgz

# 安装探针（自包含 tgz）
npm install "$Tgz"

# 校验探针已落地（期望输出 True）
Test-Path ".\node_modules\huaweicloud-opentelemetry-instrumentation-pi\bootstrap.mjs"
Test-Path ".\node_modules\huaweicloud-opentelemetry-instrumentation-pi\pi_node\pi_agent_core\dist\src\patch.js"
```

说明：探针包名为 `huaweicloud-opentelemetry-instrumentation-pi`，当前版本 1.0.1（发布目录 `version.26.11.30`）。请勿重命名下载的 tgz 文件，否则 `npm install` 可能无法识别安装路径。

### 步骤 4：配置环境变量

环境变量由 Pi 应用进程统一读取，应用信息与上报凭证需在同一个终端中配置。

macOS / Linux / WSL 环境：

```bash
# 接入前清空残留的 NODE_OPTIONS（避免上一轮接入或别的 --import 残留干扰本次探针加载）
unset NODE_OPTIONS 2>/dev/null

# 探针基本配置
export PI_INSTRUMENTATION_MODE=core           # 必设：残留 coding/off 会让预加载直接不装探针（静默失败）
export PI_JSONL_DIR="$PWD/.pi/events"          # JSONL 事件输出目录（本地旁路数据）
export PI_EXPORTER=otlp                        # 只想本地重建不上报时改成 console
export PI_DEBUG=true                           # 接入阶段建议开启，便于排查
export PI_REPORTER=inline                      # 保持默认 inline（进程内上报）

# 内容采集开关（对应接入页"Input/Output 数据采集"开关）：默认 true，上报 LLM 输入/输出消息正文
export OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT="true"

# 智能体归属信息
export PI_DOMAIN_ID="<your-domain-id>"
export PI_PROJECT_ID="<your-project-id>"
export PI_GEN_AI_RESOURCE_ID="<your-agent-id>"
export PI_AGENT_NAME="<your-agent-name>"

# 上报凭证（同一个进程读取）
export agentarts_project_id="<your-project-id>"
export agentarts_agentops_otel_agent_apm_enable=true
export agentarts_agentops_apm_token="<apm-token>"
export agentarts_agentops_apm_exporter_endpoint="<apm-exporter-endpoint>"

# 通过 --import 预加载 bootstrap.mjs（路径取 realpath）
BOOT_URL="file://$(realpath ./node_modules/huaweicloud-opentelemetry-instrumentation-pi/bootstrap.mjs)"
# NODE_OPTIONS 追加而不是覆盖；它会继承给子 node 进程，子进程不需要探针时在该子进程调用处清空
export NODE_OPTIONS="${NODE_OPTIONS} --import ${BOOT_URL}"
```

Windows（PowerShell）环境：

```powershell
# 接入前清空残留的 NODE_OPTIONS
Remove-Item Env:NODE_OPTIONS -ErrorAction SilentlyContinue

# 探针基本配置
$env:PI_INSTRUMENTATION_MODE = "core"
$env:PI_JSONL_DIR = Join-Path $AppDir ".pi\events"
$env:PI_EXPORTER = "otlp"
$env:PI_DEBUG = "true"
$env:PI_REPORTER = "inline"

# 内容采集开关
$env:OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT = "true"

# 智能体归属信息
$env:PI_DOMAIN_ID = "<your-domain-id>"
$env:PI_PROJECT_ID = "<your-project-id>"
$env:PI_GEN_AI_RESOURCE_ID = "<your-agent-id>"
$env:PI_AGENT_NAME = "<your-agent-name>"

# 上报凭证
$env:agentarts_project_id = "<your-project-id>"
$env:agentarts_agentops_otel_agent_apm_enable = "true"
$env:agentarts_agentops_apm_token = "<apm-token>"
$env:agentarts_agentops_apm_exporter_endpoint = "<apm-exporter-endpoint>"

# 路径使用正斜杠
$BootUrl = "file:///" + ((Join-Path $AppDir "node_modules\huaweicloud-opentelemetry-instrumentation-pi\bootstrap.mjs").Replace('\','/'))
# NODE_OPTIONS 追加而不是覆盖
$env:NODE_OPTIONS = "$env:NODE_OPTIONS --import $BootUrl"
```

关键说明：

- `PI_INSTRUMENTATION_MODE` 必须设为 `core`（SDK 形态应用）。残留 `coding` 或 `off` 会让预加载静默不装探针。
- `PI_REPORTER` 保持默认 `inline`；设成 `collector` 什么都不会上报（JSONL 落盘不受影响）。
- 不要设置 `OTEL_SERVICE_NAME`，否则会覆盖平台约定的服务名 `AgentArts.<智能体资源ID>.default`。
- `PI_AGENT_NAME` 须与平台智能体列表中的名称完全一致；`PI_GEN_AI_RESOURCE_ID` 须与接入页生成的智能体 ID 一致，否则数据无法归属到对应智能体。

### 步骤 5：启动前自检

在正式启动 Pi 智能体前，先用一条最小命令单独跑一次 `bootstrap.mjs`：输出 "Agent patched successfully" 说明它能正常找到并挂载探针，可以继续后续步骤；失败则先停下排查，不要带着问题启动。

macOS / Linux / WSL 环境：

```bash
node --import "$BOOT_URL" -e '0'
```

Windows（PowerShell）环境：

```powershell
node --import $BootUrl -e "0"
```

### 步骤 6：启动 Pi 智能体并验证

打开交互会话（默认启动方式）：逐行输入提示词，每输入一条产生一条调用链；输入 exit/quit/q 退出。

```bash
# 启动应用（src/app.ts 替换为实际入口文件与参数）
node --import tsx src/app.ts --interactive
```

`src/app.ts` 是您的 Pi 智能体应用入口文件，即包含业务逻辑的主程序。

验证四条（全部通过即接入成功）：

1. 终端出现 `[huawei-pi] bootstrap: Agent patched successfully`（探针挂载成功）。
2. 事件目录生成事件文件：`ls $PI_JSONL_DIR` 可见 `pi-agent-core-<pid>-<uuid>-00000.jsonl`，且首行包含 `schema_version=1.0`。
3. 启动后出现 `[pi][otel] APM=on, AOM=off, reporter=inline`（APM 上报通道就绪）。
4. 应用产生调用后，同一终端出现 `[pi][otel] [trace] export result: code=0, error=none`（上报成功）。

## 环境变量说明

**表 2** 环境变量说明

| 环境变量 | 说明 | 是否必填 | 默认值 / 示例 |
| --- | --- | --- | --- |
| PI_INSTRUMENTATION_MODE | 探针工作模式：core（SDK 形态应用，接入命令中设置）/ coding（遗留）/ off（关闭）。残留 coding/off 会让预加载静默不装探针。 | 是 | core |
| PI_JSONL_DIR | JSONL 事件输出目录，TS 探针写入（同时作为本地旁路数据保留）。 | 是 | .pi/events |
| PI_EXPORTER | 上报后端：otlp（上报到云上）/ console（仅本地重建打印，调试用）。 | 是 | otlp |
| PI_DOMAIN_ID | 账号 domain ID。 | 是 | your-domain-id |
| PI_PROJECT_ID | 华为云项目 ID。 | 是 | your-project-id |
| PI_GEN_AI_RESOURCE_ID | 智能体 ID。 | 是 | your-agent-id |
| PI_AGENT_NAME | 智能体名称，须与平台智能体列表名称完全一致。 | 是 | your-agent-name |
| agentarts_project_id | 华为云项目 ID（上报凭证组，与 PI_* 由 Pi 应用进程统一读取）。 | 是 | your-project-id |
| agentarts_agentops_otel_agent_apm_enable | 是否启用 APM Trace。 | 是 | true |
| agentarts_agentops_apm_token | APM 接入凭证 Token。 | 是 | your-apm-token |
| agentarts_agentops_apm_exporter_endpoint | APM 上报地址。 | 是 | apm-endpoint |
| OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT | 是否采集 LLM 的输入/输出内容（对应接入页"Input/Output 数据采集"开关）。 | 是 | true |
| PI_REPORTER | 上报模式：inline（进程内上报，默认）。 | 否 | inline |
| PI_DEBUG | 是否输出探针内部日志。设为 true 时输出 Agent patched successfully 等详细日志，便于排查问题；接入阶段建议 true。 | 否 | false |
| PI_REDACT_SECRETS | 是否对疑似密钥（API Key、Token 等）做脱敏处理（打码为 [REDACTED]）后再写入事件文件。 | 否 | true |
| PI_MAX_STRING_BYTES | 事件中单个字符串的最大字节数，超长部分截断。 | 否 | 16384（16KB） |
| PI_MAX_FILE_BYTES | 单个 JSONL 文件的分段大小，写满后滚动生成新文件段。 | 否 | 67108864（64MB） |
| OTEL_METRIC_EXPORT_INTERVAL | 指标上报周期（毫秒），仅进程正常退出（beforeExit）时 flush 最后一批。 | 否 | 60000 |

## 示例代码

官网示例展示了一个基于 Pi Agent Core 框架创建的 Agent，配置 `read_file` 与 `list_files` 两个工具，并通过 `bootstrap.mjs` 预加载 TS 探针接入可观测。项目依赖如下：

```json
{
  "name": "pi-core-agent-demo",
  "version": "1.0.0",
  "private": true,
  "type": "module",
  "scripts": {
    "start": "tsx src/app.ts"
  },
  "dependencies": {
    "@earendil-works/pi-agent-core": "^0.85.1",
    "@earendil-works/pi-ai": "^0.85.1"
  },
  "devDependencies": {
    "tsx": "^4.0.0",
    "typescript": "^5.9.0",
    "@types/node": "^22.0.0"
  }
}
```

`src/app.ts`（Agent 主程序，不含探针代码）、`src/tools.ts`（工具定义）与完整运行步骤请参考官网 [Pi接入观测](https://support.huaweicloud.com/ops-agentarts/agentarts_14_0162.html) 的"示例代码"章节。

## 查看监控数据

数据上报成功后，在 AgentArts 控制台"观测与优化 > 观测 > 智能体列表"页面，单击对应的智能体名称查看：

- "调用链分析"：查看 Agent / LLM / Tool 各 Span 的层级关系与耗时。
- "指标分析"：查看 Token 消耗、模型调用次数、平均耗时、成功率等。
- "会话分析"：按会话串联并还原多轮对话上下文。

## 卸载

官网未单独提供 Pi 探针的卸载章节，以下步骤按安装方式回退（若平台提供更新的卸载指引，以平台最新指引为准）：

1. 停止正在运行的 Pi 应用。
2. 从启动脚本或当前终端中移除 `NODE_OPTIONS` 里的 `--import .../bootstrap.mjs`，并清理 `PI_*`、`agentarts_*` 环境变量。
3. 卸载探针包：

   ```bash
   npm uninstall huaweicloud-opentelemetry-instrumentation-pi
   ```

4. 按需删除 `PI_JSONL_DIR` 指向的事件目录及下载的 tgz 安装包。

## 常见问题

- **没有出现 `Agent patched successfully` 怎么办？**
  确认 `PI_INSTRUMENTATION_MODE` 为 `core`（不是 `off` / `coding`）、`NODE_OPTIONS` 中已追加 `--import` 且路径存在，并确认 Node.js 版本 >= 20.6。启动前自检命令失败时先不要启动应用。

- **Trace 上报成功，但控制台智能体详情看不到数据？**
  检查 `PI_GEN_AI_RESOURCE_ID` 是否与接入页生成的智能体 ID 一致、`PI_AGENT_NAME` 是否与平台智能体列表名称完全一致。另请确认没有设置 `OTEL_SERVICE_NAME`。

- **完全没有数据上报？**
  确认 `PI_EXPORTER=otlp`、`agentarts_agentops_otel_agent_apm_enable=true`，并检查 `agentarts_agentops_apm_token`、
  `agentarts_agentops_apm_exporter_endpoint` 是否填写正确且无多余空格。开启 `PI_DEBUG=true` 查看探针内部日志，
  并观察是否有 `export result: code=0, error=none`。

- **设置 `PI_REPORTER=collector` 后没有任何上报？**
  该模式下不会上报数据（JSONL 仍正常落盘）。请保持默认值 `inline`。

- **可以同时接入 pi-agent-core 与 pi-coding-agent 两套探针吗？**
  不可以，否则可能产生重复事件。`auto` 模式下 Coding Extension 会通过全局标记自动让 Core 探针停止写入。

- **JSONL 事件文件必须保留吗？**
  JSONL 是本地旁路数据，默认写入 `.pi/events`，用于本地排查与重建；上报由同一进程内的探针完成，不依赖外部采集器读取该文件。
