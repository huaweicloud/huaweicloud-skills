# MCP 数据面服务器接入（mcp-installation-guide.md）

> 何时读：首次将数据面 MCP 接入项目、排查 MCP 连接问题，或需要核对工具清单与只读控制时。

## 定位与分发

本技能为应用开发与平台排错的只读用法层指导；数据面操作（查询、SQL 执行、用户管理、存储配置）经 `mcp_huaweicloud_rds_supabase` MCP 服务器（服务器版本 0.1.0）执行。

安装方式以**本项目的正式发布**为准：发布前一律按方式一源码运行。可访问 `https://pypi.org/pypi/mcp-huaweicloud-rds-supabase/json` 辅助确认——但返回 200 仅代表该名称存在于注册表，不证明发行方可信（该包将接收 service_role 密钥），不可仅凭 200 改用方式三；404 表示未发布。当前状态：未发布（404），后续以项目发布声明为准。

历史废弃包声明：PyPI 检索可能命中旧发行 `mcp-server-huaweicloud-rds-supabase`（0.4.5）。该包已废弃——入口名、环境变量契约与工具集均与当前服务器不一致，**禁止安装或使用**；命中它不代表当前服务器已发布，不得据此改用旧包或旧环境变量。安装一律按本节方式执行。安装方式按优先级排列：

```bash
# 方式一（当前可用）：rds-supabase-fullstack 仓库源码，<repo> 为仓库检出根目录
git clone https://github.com/huaweicloud/rds-supabase-fullstack.git
uv --directory <repo>/server/mcp_huaweicloud_rds_supabase run mcp-huaweicloud-rds-supabase

# 方式二：huaweicloud-mcp 仓库源码（once the server is available there）
git clone https://github.com/huaweicloud/huaweicloud-mcp.git
uv --directory <repo>/server/mcp_huaweicloud_rds_supabase run mcp-huaweicloud-rds-supabase

# 方式三（本项目正式发布后可用）：PyPI 包。uvx 按需动态拉起——首次运行解析并缓存运行环境，
# 本地已存在时直接复用，不重复下载或创建；生产环境固定版本 @<version>，
# 避免 @latest 静默升级改变工具行为
uvx mcp-huaweicloud-rds-supabase@latest
uv tool install mcp-huaweicloud-rds-supabase   # 可选持久化安装（跨项目可见；需项目级隔离时用方式一注册），更新加 --reinstall
```

工具清单以运行时 `tools/list` 的返回结果为准（工具集随上游演进），不得凭记忆猜测工具名或参数（见 SKILL.md Core Commands 一节）。

## 注册示例（stdio）

通用格式（主流客户端一致：顶层 `mcpServers`、字符串 `command`、数组 `args`、对象 `env`；各客户端字段名略有差异，以其自身配置格式为准）。真实密钥必须通过带外方式注入，不得写入版本库。

源码方式注册（当前）：

```json
{
  "mcpServers": {
    "rds-supabase": {
      "type": "stdio",
      "command": "uv",
      "args": ["--directory", "<repo>/server/mcp_huaweicloud_rds_supabase", "run", "mcp-huaweicloud-rds-supabase"],
      "env": {
        "HUAWEICLOUD_MCP_RDS_SUPABASE_URL": "http(s)://<rds_supabase_eip>:<rds_supabase_port>",
        "HUAWEICLOUD_MCP_RDS_SUPABASE_ANON_KEY": "<anon-key>",
        "HUAWEICLOUD_MCP_RDS_SUPABASE_SERVICE_ROLE_KEY": "<service-role-key>"
      }
    }
  }
}
```

包发布后改用 uvx 形式（`env` 不变）：`"command": "uvx", "args": ["mcp-huaweicloud-rds-supabase@latest"]`。

`HUAWEICLOUD_MCP_READ_ONLY` 默认为 `false`（未设置时服务器即视为 false，写操作与 SQL 通道开箱可用，无需为执行类操作改配置）：服务器将 `execute_sql` 归类为写类工具，设为 `true` 后 `execute_sql` 被整体拦截（含 `read_only=true` 的只读调用），SQL 通道不可用。仅在完全不需要 SQL 通道的场景显式设为 `true`。

## 接入要点（实例就绪后）

1. 由用户或其流程接入，写入项目级 MCP 配置（不使用用户级或系统级配置，避免影响无关项目）。
2. 必需环境变量：`HUAWEICLOUD_MCP_RDS_SUPABASE_URL`（网关地址）、`HUAWEICLOUD_MCP_RDS_SUPABASE_ANON_KEY`、`HUAWEICLOUD_MCP_RDS_SUPABASE_SERVICE_ROLE_KEY`。
   - `HUAWEICLOUD_MCP_RDS_SUPABASE_SERVICE_ROLE_KEY` 为 SQL 执行与用户管理所必需（缺失时此类工具返回 `MCP_CONFIG_ERROR`），可绕过 RLS，只允许保存在可信环境（MCP 服务器环境或 FunctionGraph 函数环境变量），严禁进入前端代码。
   - 本地类工具（`get_project_url` 等）无需该密钥。
3. 首次接入保持 `HUAWEICLOUD_MCP_READ_ONLY` 为默认 `false`（写操作开箱可用）：服务器将 `execute_sql` 归类为写类工具，设为 `true` 会把 `execute_sql` 整体拦截（含 `read_only=true` 的只读调用），按文档执行版本核验等 SQL 步骤会直接被拒。连通性验证用第 4 步的 `get_project_url` + `list_tables`；需要约束单条 SQL 时改用 `read_only` 参数。
4. 注册后重启客户端并确认连接：`get_project_url` 返回所配置的网关地址，再执行一次 `list_tables` 确认 REST 通道与密钥可用。

## 两层只读控制

| 层 | 机制 | 作用范围 |
|---|---|---|
| 语句层 | `execute_sql` 的 `read_only` 参数 | 单次调用仅允许白名单语句：SELECT、WITH、VALUES、TABLE、EXPLAIN |
| 服务器层 | `HUAWEICLOUD_MCP_READ_ONLY` 环境变量（默认 `false`） | 拦截全部写类工具 |

注意：`execute_sql` 在服务器侧归类为写类工具，服务器层开关设为 `true` 后 `execute_sql` 会被整体拦截——包括带 `read_only=true` 的只读调用。两层是并列选择而非叠加：开关默认 `false`，写操作与 SQL 通道开箱可用；需要约束单条 SQL 时用语句层参数，仅在完全不需要 SQL 的场景才将服务器层开关设为 `true`。

## 连接排查

按以下顺序执行；确认当前层无异常后，再进入下一层。

1. 网关可达性：`curl -so /dev/null -w "%{http_code}" <HUAWEICLOUD_MCP_RDS_SUPABASE_URL>/rest/v1/`，返回 401 或 200 均表示网关服务正常。
2. 客户端配置：核对 `HUAWEICLOUD_MCP_RDS_SUPABASE_URL` 与密钥取值。
3. 工具不可见：检查 MCP 客户端配置与服务器进程状态。
4. 权限/工具报错：报 `MCP_READ_ONLY` 表示服务器层只读开关拦截了写类工具（`execute_sql` 全部调用，含只读语句）；报 `MCP_CONFIG_ERROR` 表示 service_role 密钥缺失。先排除这两类配置原因，再验证 service_role 密钥的有效性。

## 未接入时的能力边界

MCP 未接入时，本技能的客户端集成、认证排查、文档查询等开发指导仍然可用；涉及平台查询与 SQL 执行的操作，应如实告知用户先接入数据面 MCP，再执行相关操作。
