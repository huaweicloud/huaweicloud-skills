# MCP 服务器安装与注册（管理面）

> 何时读：skill 触发且 MCP 服务端未就绪时（动态安装流程，见第 1 节）；变更运行配置时。诊断报 `MCP_PERMISSION_DENIED` / `MCP_CLI_MISSING` / 连接失败时先读本文件。

## 1. 动态安装与注册范围（本技能默认行为）

skill 被 Supabase 生命周期管理及相关操作触发时，MCP 服务端**自动动态安装部署**——安装不是用户前置条件。agent 按本节流程完成安装部署；来源锁定与钉版见第 2、4 节。

### 1.1 安装部署流程（首次安装需用户确认）

| 步骤 | 动作 | 说明 |
|---|---|---|
| 1. 检测 | `tools/list` 无本服务端，或连接失败 | 进入安装部署流程 |
| 2. 方案确认（首次） | 向用户展示安装部署方案并确认 | 默认项目级注册到**当前会话项目**（「项目根」判定见 1.3）、检出目录、注册文件位置与写入的配置项清单（见 1.2）；确认后才执行。已有注册的后续会话检测通过即直接使用，不重复确认 |
| 3. 检出 | clone 并钉住已验证 commit 到**本项目独立目录** | `<项目根>/.mcp-servers/rds-supabase-fullstack`（命令见第 4 节，gitignore 见 1.4）；每项目独立一份，互不影响 |
| 4. 依赖 | 包目录内 `uv sync` | uv 经包管理器安装（见第 3 节） |
| 5. 注册 | 写入宿主的**项目级**配置（文件位置见 1.3） | env 只含项目级配置（区域/端点/项目 ID/请求注册表/本地执行记录），**不含凭据**（模板见第 5 节）。注册写入**不要求重启当前会话**——本会话按 1.5 直连调用，注册供未来会话原生使用（支持的宿主在会话内批准一次后原生工具即生效） |
| 6. 凭据 | 凭据从**用户级**读取（见 1.2） | 未配置则按 1.2「回退」引导用户带外配置后重启会话再验 |
| 7. 验证 | 按第 7 节三层验证（经 1.5 直连执行） | 通过后进入业务流程 |

### 1.2 注册范围与配置分层

**注册范围**：

| 范围 | 何时用 | 说明 |
|---|---|---|
| **项目级（默认）** | 用户未指定时——默认注册到当前会话项目 | 项目间隔离：注册、env、请求注册表与本地执行记录各自独立、互不串用 |
| 用户级 | 用户显式指定 | 注册与凭据环境跨项目共享，隔离性丧失；仅用户明确要求时使用 |
| 系统级 | 用户显式指定 | 同上，影响面更大；仅用户明确要求时使用 |

**配置分层**（动态安装与手动安装统一遵守）：

| 配置 | 层级 | 载体与说明 |
|---|---|---|
| 凭据：`HUAWEICLOUD_ACCESS_KEY` / `HUAWEICLOUD_SECRET_KEY` / `HUAWEICLOUD_SECURITY_TOKEN` | **用户级** | 操作员在自有 shell 环境（profile / direnv 等自有方式）配置，宿主进程继承给服务端——注册块与任何项目文件**不含凭据**（项目级 `.mcp.json` 常随仓库提交，凭据入内即成泄漏源） |
| 区域与项目：`HUAWEICLOUD_REGION`、`HUAWEICLOUD_PROJECT_ID`、`HUAWEICLOUD_MCP_RDS_SUPABASE_MGR_ENDPOINT` | 项目级 | 注册块 env；不同项目可操作不同区域 |
| 请求注册表：`HUAWEICLOUD_MCP_RDS_SUPABASE_MGR_REQUESTS_FILE` | 项目级 | 项目内 0600 文件（建议 `<项目根>/.mcp-secrets/rds-supabase-mgr-requests.json`）；字段契约见 [本地请求与字段契约](local-requests.md) |
| 本地执行记录：`HUAWEICLOUD_MCP_RDS_SUPABASE_MGR_STATE_FILE` | 项目级 | 项目内路径（建议 `<项目根>/.mcp-secrets/rds-supabase-mgr-state.sqlite3`），与其他项目隔离 |

**回退（配置缺失时的引导，注意体验）**：

- **凭据缺失**（服务端启动报 `MCP_INVALID_ARGS`，或工具报 `MCP_PERMISSION_DENIED`）：说明"凭据在用户级 shell 环境配置、项目文件中不存在凭据"，引导用户自行配置后重启宿主会话再验——**不在对话中收集 AK/SK**。
- **区域等非秘密项缺失**：非秘密，直接在对话中问询用户，写入项目级注册。
- **请求注册表未预置**：按 [本地请求与字段契约](local-requests.md) 指引操作员预置（0600）；秘密字段一律在文件内填写。
- **GUI 宿主不继承 shell 环境**：凭据无法走用户级进程继承——改用**用户级注册**承载凭据（经宿主自带的用户级凭据/环境机制）。项目级文件一律不得写入凭据：gitignore 只防提交，不防本地泄漏、误同步与备份扩散；此为与 1.2 分层、SKILL.md 安全边界一致的红线，无例外。

### 1.3 各宿主的项目级配置文件位置

**「项目根」判定**（本文所有 `<项目根>` 同此定义）：指**宿主会话当前打开的项目/工作区根目录**，即宿主加载项目级配置（下表文件）的目录，跟随宿主的项目概念，不由 agent 另行猜测：

- 当前目录在项目子目录时，向上回到该根；嵌套仓库场景以宿主实际加载配置的那一层为准
- 判别不准（多级工作区、无既有宿主配置可参照）时，在 1.1 第 2 步方案确认环节向用户问明，不默认选择
- 历史安装位置不构成判定依据——不得因其他目录存在同类安装而改选他处

| 宿主 | 项目级配置 | 备注 |
|---|---|---|
| Claude Code | `<项目根>/.mcp.json` | 写入后需在会话内批准一次 |
| opencode | `<项目根>/opencode.json`（或 `<项目根>/.opencode/opencode.json`）的 `mcp` 段——服务名直接作键、无嵌套层 | `command` 为数组、环境字段为 `environment`（模板见 5.2） |
| Cursor | `<项目根>/.cursor/mcp.json` | 通用 `mcpServers` 格式 |
| VS Code (Copilot) | `<项目根>/.mcp.json` | 通用格式 |
| CodeArts | 项目级 `mcp_settings.json` | 改既有条目需手动重启 |

### 1.4 项目内目录与 .gitignore

动态安装使用项目内两个目录，写入前检查 `.gitignore`（缺失则追加；追加属于项目文件修改，在 1.1 第 2 步方案确认环节一并说明）：

```gitignore
.mcp-servers/
.mcp-secrets/
```

- `.mcp-servers/`：服务端源码检出（钉版 commit）与依赖环境——体积较大，绝不提交。
- `.mcp-secrets/`：请求注册表（0600）与本地执行记录——绝不提交。

### 1.5 本会话零重启直连（agent 自行处理）

注册写入后**不要求重启当前会话**。宿主的原生工具面要到新会话（或宿主支持时的会话内批准）才生效——在此之前，agent 直接以 stdio 调用服务端完成本会话全部操作，业务不中断、自动化流程不中断：

- **调用方式**：在 Bash 中以 `uv --directory <项目根>/.mcp-servers/rds-supabase-fullstack/server/mcp_huaweicloud_rds_supabase_mgr run …` 启动服务端，用临时 MCP 客户端代码（`mcp` SDK 已是服务端依赖，检出目录 venv 内即可用）完成 initialize → tools/call → 退出；agent 自行编写与运行这类临时调用代码，无需固定桥脚本。**客户端必须显式传递全量环境**——Python SDK 经 `StdioServerParameters(..., env=dict(os.environ))` 传入，否则触发下条的剥离陷阱。
- **关键事实（可依赖）**：服务端跨进程无状态——两段式计划持久在 `HUAWEICLOUD_MCP_RDS_SUPABASE_MGR_STATE_FILE` 指向的 SQLite、请求注册表为 0600 文件、任务在云端；`plan_id` 的预览与 `confirm=true` 确认可在不同进程间接力，`request_ref`/`delivery_ref` 同理。实测冷启动+MCP 握手 <1s、单次调用几十毫秒。
- **env 注入**：同 1.2 分层——凭据与区域经 agent 进程环境进入服务端，**前提是客户端显式传全量环境**（上一条）：mcp SDK 的 stdio 客户端默认只给子进程 PATH/HOME/SHELL/TERM/USER 等安全子集（防环境泄漏的刻意设计），`HUAWEICLOUD_*` 会被静默剥离；区域/请求注册表/本地执行记录按项目级注册同款值逐调用注入。**排错特征**：shell 已 export 区域与凭据、服务端却报 `MCP_INVALID_ARGS`（"Set HUAWEICLOUD_REGION"）——是客户端剥了环境，不是配置缺失。
- **长等待纪律**：直连模式下不用 `wait_operation_job_complete`（单次 Bash 最长阻塞 1 小时），改用 `show_operation_job_status` 轮询——提交后先查一次抓秒级失败，之后按节奏/用户过问再查。
- **输出纪律**：直连调用输出工具 JSON 信封（机器可读证据，同 1.4 的注册路径一致）；服务端 stderr 为审计输出，回显时注意不含敏感值；退出码非 0 按错误信封处置，不盲目重试写操作。
- **凭据缺失仍走 1.2 回退**（`MCP_PERMISSION_DENIED` 或启动报 `MCP_INVALID_ARGS`）：引导用户级配置后重启宿主会话——凭据进入 agent 进程环境只能随会话启动，该重启源于凭据注入，与 MCP 注册无关。

## 2. 服务与安装来源

| 项 | 值 |
|---|---|
| 包名 / 可执行入口 | `mcp-huaweicloud-rds-supabase-mgr`（入口同名） |
| 版本 / 许可证 | 0.1.0 / MIT |
| Python | ≥ 3.10 |
| 传输 | stdio（默认） / Streamable HTTP（`-t streamable-http`） |

安装来源唯一且锁定：

- ✅ **唯一来源：rds-supabase-fullstack 仓库检出**（https://github.com/huaweicloud/rds-supabase-fullstack ，包位于 `server/mcp_huaweicloud_rds_supabase_mgr/`，检出后钉住已验证 commit，见第 4 节）。依赖 `huaweicloud-mcp-core` 经 `tool.uv.sources` 钉死仓库内本地路径，依赖解析必须以该仓库检出为根，`uv sync` / `uv run` 须在包目录内执行。
- ❌ 该包**未发布到 PyPI**：`uvx mcp-huaweicloud-rds-supabase-mgr@latest` 拉不起本服务；PyPI 上的同名第三方包不是本服务，**禁止安装**——装上即错装，工具清单与安全护栏均不受本仓库约束。

## 3. 前置条件

| 项 | 要求 |
|---|---|
| Python | 3.10+ |
| 包管理器 | uv（安装命令见下） |
| 华为云凭证 | IAM AK/SK，**用户级**带外配置、经宿主进程环境注入（分层规则见第 1 节，变量表见第 6 节）；可选 STS `HUAWEICLOUD_SECURITY_TOKEN` |
| KooCLI | 本机已安装且**已接受首次运行隐私协议**。硬依赖：安全组、EIP、OBS、SCM 证书、实例目录发现、网络发现与两条创建流程工具均经服务端内嵌 KooCLI 通道执行——二进制缺失报 `MCP_CLI_MISSING`，隐私协议未接受报 `MCP_CLI_BLOCKED`。安装与验收按 [CLI 安装指南](cli-installation-guide.md) |
| 本地请求注册表 | 操作员预置的 0600 JSON 文件，敏感字段经别名引用（字段契约见 [本地请求与字段契约](local-requests.md)） |

安装 uv（经包管理器安装，制品完整性由包管理器校验；本包一律不采用"远程脚本直接管道进 shell"的安装方式）：

```bash
# macOS（Homebrew）
brew install uv

# Linux / macOS（Python 3.10+ 已具备，pipx 或 pip 任一）
pipx install uv
# 或：python3 -m pip install --user uv
```

```powershell
# Windows（winget）
winget install astral-sh.uv
```

- ✅ 生产环境钉住具体版本：`pipx install uv==0.13.7`、`winget install astral-sh.uv --version 0.13.7`（示例为 2026-12-02 验证过的版本；升级前先复核配套服务端）
- ❌ 将远程安装脚本直接管道进 shell 执行——未经校验的安装器脚本不得执行（供应链红线）

## 4. 启动与自检（源码检出方式）

> 动态安装按下方命令原样执行——clone 目标即 1.1 第 3 步的项目内目录 `<项目根>/.mcp-servers/rds-supabase-fullstack`。手动安装时检出位置自选，但须与注册模板 args 中的路径一致。

```bash
git clone https://github.com/huaweicloud/rds-supabase-fullstack.git "<项目根>/.mcp-servers/rds-supabase-fullstack"
cd "<项目根>/.mcp-servers/rds-supabase-fullstack"
git checkout f93cde8d0e40fdec1f55c01c002ad34baa3e6aa1   # 钉住已验证 commit（服务端 0.1.0，2026-12-02 核对）
cd server/mcp_huaweicloud_rds_supabase_mgr
uv sync
uv run mcp-huaweicloud-rds-supabase-mgr --help
```

> 钉住的 commit 为本文档编写时验证过的版本；升级服务端时先在上游仓确认目标 commit（变更日志/评审），更新本行的 SHA 后再同步更新 skill 内容。

诊断 CLI（在包目录内执行；不提交云写操作，摘要不含资源值与凭据）：

```bash
uv run python -m mcp_huaweicloud_rds_supabase_mgr.diagnostics check    # 本地配置语法
uv run python -m mcp_huaweicloud_rds_supabase_mgr.diagnostics offline  # 不触网自检
uv run python -m mcp_huaweicloud_rds_supabase_mgr.diagnostics discover # 用凭据列 IAM 项目与候选入口，输出 suggested_env
uv run python -m mcp_huaweicloud_rds_supabase_mgr.diagnostics discover --probe              # 追加只读可达性探测
uv run python -m mcp_huaweicloud_rds_supabase_mgr.diagnostics readonly --allow-cloud-read  # 已授权环境的真实只读检查
```

`discover` 产出的 `suggested_env` 供勾选后回填注册配置；显式配置的 `HUAWEICLOUD_MCP_RDS_SUPABASE_MGR_ENDPOINT` 优先。探测可达不等于权限与生产验收。

传输模式：stdio 为默认，本地使用首选。`-t streamable-http` 切远程模式：服务端默认监听 `0.0.0.0:8000`（端点 `/mcp`）——**本地/单机使用必须显式设 `MCP_SERVER_HOST=127.0.0.1`**，对外监听属于显式选择的远程部署场景。**HTTP 模式无内置鉴权**——远程暴露前必须限定可信网络并前置 HTTPS 终结网关与客户端认证；本地使用一律走 stdio。

## 5. 宿主注册模板

### 5.1 通用 stdio（Claude Desktop / Claude Code / Cursor / Windsurf / Cline / Trae / Gemini CLI / VS Code Copilot）

**注册块不含凭据**：`HUAWEICLOUD_ACCESS_KEY` / `HUAWEICLOUD_SECRET_KEY`（可选 `HUAWEICLOUD_SECURITY_TOKEN`）在用户级 shell 环境配置、由宿主进程继承注入（分层规则见第 1 节）；❌ 把凭据写进项目级注册文件（`.mcp.json` 常随仓库提交）。顶层 `mcpServers`、`command` 字符串 + `args` 数组 + `env` 对象：

```json
{
  "mcpServers": {
    "mcp_huaweicloud_rds_supabase_mgr": {
      "type": "stdio",
      "command": "uv",
      "args": ["--directory", "<rds-supabase-fullstack 仓库检出绝对路径，动态安装默认 <项目根>/.mcp-servers/rds-supabase-fullstack>/server/mcp_huaweicloud_rds_supabase_mgr", "run", "mcp-huaweicloud-rds-supabase-mgr"],
      "env": {
        "HUAWEICLOUD_REGION": "<区域，项目级>",
        "HUAWEICLOUD_MCP_RDS_SUPABASE_MGR_REQUESTS_FILE": "<项目内 0600 请求注册表绝对路径，如 <项目根>/.mcp-secrets/rds-supabase-mgr-requests.json>",
        "HUAWEICLOUD_MCP_RDS_SUPABASE_MGR_STATE_FILE": "<项目内本地执行记录绝对路径，如 <项目根>/.mcp-secrets/rds-supabase-mgr-state.sqlite3>"
      }
    }
  }
}
```

`<rds-supabase-fullstack 仓库检出绝对路径>` 为仓库根的绝对路径，该目录下应能看到 `server/mcp_huaweicloud_rds_supabase_mgr/`。

### 5.2 opencode 变体

opencode 的项目级注册在 `<项目根>/opencode.json`（或 `<项目根>/.opencode/opencode.json`）的 `mcp` 段：**服务名直接作为 `mcp` 的键，没有 `mcp.servers` 之类的嵌套层**；`command` 为**数组**、环境字段名为 `environment`（凭据同样不入注册块，见 5.1 说明）。2026-12-02 对照在运行的 opencode 实例注册与官方 schema 双核对；启动命令与 env 已经 stdio 直连实测：

```json
{
  "mcp": {
    "mcp_huaweicloud_rds_supabase_mgr": {
      "type": "local",
      "command": ["uv", "--directory", "<rds-supabase-fullstack 仓库检出绝对路径>/server/mcp_huaweicloud_rds_supabase_mgr", "run", "mcp-huaweicloud-rds-supabase-mgr"],
      "enabled": true,
      "environment": {
        "HUAWEICLOUD_REGION": "<区域，项目级>",
        "HUAWEICLOUD_MCP_RDS_SUPABASE_MGR_REQUESTS_FILE": "<项目内 0600 请求注册表绝对路径>",
        "HUAWEICLOUD_MCP_RDS_SUPABASE_MGR_STATE_FILE": "<项目内本地执行记录绝对路径>"
      }
    }
  }
}
```

### 5.3 Streamable HTTP

先按第 4 节启动服务（凭据在启动服务的 shell 中来自用户级环境，随服务进程注入），再注册；opencode 将 `"type"` 改为 `"remote"`：

```json
{
  "mcpServers": {
    "mcp_huaweicloud_rds_supabase_mgr": {
      "type": "http",
      "url": "http://127.0.0.1:8000/mcp"
    }
  }
}
```

### 5.4 客户端差异与重启纪律

- Claude Code：项目级 `.mcp.json` 会话内批准一次即连。
- VS Code Copilot：项目 `.mcp.json` 或用户级 `~/.copilot/mcp-config.json`。
- CodeArts：项目级 `mcp_settings.json`，修改既有条目后须手动重启会话才生效。
- **不热加载**：凭据、区域、请求注册表等全部环境变量变更后必须重启宿主会话，由客户端重新启动服务进程。
- 注册模板建议预置 `HUAWEICLOUD_MCP_RDS_SUPABASE_MGR_REQUESTS_FILE`：创建、改密、存储对接等写操作的敏感字段都经它引用，未配置时首次调用报 `Local request file is not configured`。

## 6. 环境变量

分层规则：**凭据（AK / SK / SECURITY_TOKEN）在用户级环境配置并经宿主进程继承；区域、端点、项目 ID、请求注册表与本地执行记录为项目级注册配置**（详见第 1 节）。表中「必填」指服务端启动所需，与配置层级无关。

| 变量 | 必填 | 用途 |
|---|---|---|
| `HUAWEICLOUD_ACCESS_KEY` | ✅ | 账号 AK；凭据只经环境变量注入，不作为工具参数 |
| `HUAWEICLOUD_SECRET_KEY` | ✅ | 账号 SK |
| `HUAWEICLOUD_REGION` | ✅ | 连接级区域：RDS 入口推导、IAM 项目发现与 KooCLI 通道共用；切换须改配置并重启宿主会话 |
| `HUAWEICLOUD_SECURITY_TOKEN` | 可选 | STS 临时凭据 token |
| `HUAWEICLOUD_PROJECT_ID` | 可选 | 目标项目 ID；缺省经 IAM 按区域自动发现（需项目列表权限），子项目账号显式配置 |
| `HUAWEICLOUD_MCP_RDS_SUPABASE_MGR_ENDPOINT` | 可选 | 原生 RDS HTTPS 入口；缺省按区域推导 `https://rds.<region>.myhuaweicloud.com` |
| `HUAWEICLOUD_MCP_RDS_SUPABASE_MGR_REQUESTS_FILE` | 可选 | 敏感请求注册表（操作方预置 0600 JSON），写工具敏感字段经别名引用 |
| `HUAWEICLOUD_MCP_RDS_SUPABASE_MGR_STATE_FILE` | 可选 | 本地执行记录 SQLite 路径（含两段式计划，见下）；默认用户本地状态目录 |
| `HUAWEICLOUD_MCP_RDS_SUPABASE_MGR_ORDER_SERVICE_TYPE` | 可选 | 订单 BSS 服务类型码（service_type_code）门禁值，缺省 `hws.service.type.rds`。订单工具只处理匹配该值的 Supabase 订单（其他/混合产品订单被拒）；真实 Supabase 订单因类型码不符被误拒时，由操作员按费用中心订单原始响应中的 service_type_code 设置并重启——[订单场景](orders.md)有处置流程 |
| `HUAWEICLOUD_MCP_READ_ONLY` | 可选 | 默认 **false**；`true` 拦截所有 WRITE/DANGEROUS 工具。客户按安全场景自主开启，变更须重启 |
| `HCLOUD_BIN` | 可选 | KooCLI 二进制路径覆盖，缺省自动定位 |
| `HUAWEICLOUD_MCP_PROTECTED_IDS` / `HUAWEICLOUD_MCP_PROTECTED_NAMES` / `HUAWEICLOUD_MCP_PROTECTED_TAGS` | 可选 | 护栏保护名单：资源 ID / 名称 / 标签（逗号分隔），命中即 block |
| `HUAWEICLOUD_MCP_GUARDRAILS_CONFIG` | 可选 | 复杂护栏规则 YAML 路径（按工具、风险、资源 ID/名称/标签执行 block/confirm/warn） |
| `HUAWEICLOUD_MCP_AUDIT_FILE` | 可选 | 审计 JSONL 文件路径；审计始终开启，默认写 stderr |
| `MCP_SERVER_HOST` / `MCP_SERVER_PORT` | 可选 | streamable-http 监听地址/端口。服务端默认 `0.0.0.0:8000`（端点 `/mcp`）——本地使用务必显式设 `MCP_SERVER_HOST=127.0.0.1`，对外监听仅限远程部署场景 |
| `REQUESTS_CA_BUNDLE` / `NO_PROXY` | 可选 | macOS 本地 MITM 代理处置：将华为云域加入代理例外（如 `NO_PROXY=.myhuaweicloud.com`）或指定可信 CA 捆绑文件，避免 `CERTIFICATE_VERIFY_FAILED` |

**本地执行记录（计划存储）**：写操作的两段式计划（预览返回 `plan_id`，十分钟内确认有效）与本地执行记录持久化在 `HUAWEICLOUD_MCP_RDS_SUPABASE_MGR_STATE_FILE` 指向的 SQLite——目录 0700、文件 0600，跨重启保持同一记录；同一意图未完结的执行会被拒绝重发（防重放）。多客户端或容器部署共用服务时，须固定该文件所在卷的路径。

## 7. 注册后三层验证

| 层 | 动作 | 通过标准 |
|---|---|---|
| ① 进程层 | 包目录内执行 `diagnostics check` 与 `diagnostics offline` | 不碰云：配置语法与 stdio 两段式协议自检通过 |
| ② 注册层 | 客户端调 `get_supabase_capabilities` | 返回能力边界，`active_region` 与预期局点一致 |
| ③ 云端层 | 客户端调 `list_supabase_applications`（limit=1） | 返回真实数据——凭据、端点与项目全通 |

工具面板应列出 58 个工具；实际数量以运行时 `tools/list` 返回为准。

## 8. 凭据安全

- ✅ 凭据在**用户级**环境配置（宿主进程继承注入）；项目级注册块与项目文件不含凭据；本地请求注册表 0600
- ❌ 把凭据写进任何项目级文件——含 gitignore 的注册文件（gitignore 只防提交，不防本地泄漏、误同步与备份扩散；项目级 `.mcp.json` 还常随仓库提交）
- ❌ 在对话、issue、日志或文档中粘贴 AK/SK 或密码
- ❌ 把长期管理员凭证配到 MCP 客户端——生产用临时安全凭证（STS）或受限 IAM 用户
- 输出脱敏始终开启、不可关闭
