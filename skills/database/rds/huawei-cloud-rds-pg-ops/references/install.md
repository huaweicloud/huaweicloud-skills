# MCP 服务器安装与注册

> 何时读：首次接入本技能族、或需要在新的宿主（Claude Code/Cursor）注册 MCP 服务器时。

## 安装（唯一方式）

安装使用 PyPI 正式发布包 `mcp-huaweicloud-rds-pg`（要求 Python ≥ 3.10），始终使用最新发布版本，文档不锁定具体版本号（生产环境如需锁定用 `@<version>`，版本号以 PyPI 实际发布为准）。前置条件：本机已安装 uv（`uvx` 命令在 PATH 中）。安装方式唯一，见下。

```bash
# 安装与运行（唯一方式）：PyPI 发布包。uvx 按需动态拉起——首次运行解析并缓存运行环境，
# 本地已存在时直接复用，不重复下载或创建
uvx mcp-huaweicloud-rds-pg@latest

# 可选持久化安装（全局命令、跨项目可见），更新加 --reinstall
uv tool install mcp-huaweicloud-rds-pg
```

工具清单以运行时 `tools/list` 的返回结果为准（工具集随版本演进），不得凭记忆猜测工具名或参数。

## 环境变量

| 变量 | 必填 | 说明 |
|---|---|---|
| `HUAWEICLOUD_ACCESS_KEY` / `HUAWEICLOUD_SECRET_KEY` | ✅ | IAM 凭证（带外注入，不得写入版本库） |
| `HUAWEICLOUD_REGION` | ✅ | 如 cn-north-4 |
| `HUAWEICLOUD_PROJECT_ID` | 可选 | 缺省经 IAM 自动解析 |
| `HUAWEICLOUD_MCP_READ_ONLY` | 建议首跑 true | 拦截一切写操作 |
| `RDS_PG_ENABLE_WRITES` | 写操作前 true | 两段式提交开关 |
| `RDS_PG_STATE_FILE` | 可选 | PlanStore 路径（默认 ~/.local/state/huaweicloud-rds-pg/plans.sqlite3） |
| `HUAWEICLOUD_MCP_PROTECTED_IDS/NAMES` | 可选 | 生产实例保护规则（读放行写拦截） |
| `HUAWEICLOUD_MCP_AUDIT_FILE` | 可选 | 审计 JSONL 文件（stderr 始终输出） |

## Claude Code 注册（项目级 .mcp.json）

注册示例（stdio，uvx 拉起；真实密钥必须通过带外方式注入，不得写入版本库）：

```json
{
  "mcpServers": {
    "rds-pg": {
      "type": "stdio",
      "command": "uvx",
      "args": ["mcp-huaweicloud-rds-pg@latest"],
      "env": {
        "HUAWEICLOUD_ACCESS_KEY": "...",
        "HUAWEICLOUD_SECRET_KEY": "...",
        "HUAWEICLOUD_REGION": "cn-north-4"
      }
    }
  }
}
```

生产环境如需锁定（避免 `@latest` 静默升级改变工具行为）：`"args": ["mcp-huaweicloud-rds-pg@<version>"]`，版本号以 PyPI 实际发布为准。

## 启动方式

```bash
uvx mcp-huaweicloud-rds-pg@latest                       # stdio（注册后宿主自动拉起）
uvx mcp-huaweicloud-rds-pg@latest -t streamable-http   # HTTP :8000（/health 探活）
```

## 首次接入验证序列

1. `list_pg_instances` → 只读通路 OK（返回 PG 实例列表）
2. `show_pg_quotas` → 配额可见
3. READ_ONLY=true 下调 `reboot_pg_instance` → 应返回 MCP_READ_ONLY（护栏生效）
4. 放开写开关后跑一次预览（confirm=false）→ confirmation_required + plan_id（两段式生效）
