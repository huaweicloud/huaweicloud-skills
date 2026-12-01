# MCP 安装与配置

## 概述

本文用于安装 `mcp_huaweicloud_gaussdb` `0.1.1`、将其注册到 MCP 客户端，并验证凭证读取。
需要 Python 3.10+ 和 `uv`。服务使用 MCP Python SDK `>=2.2,<3`。运行时
`initialize` 与 `tools/list` 是版本和能力的权威来源。

## 安装方式

### 安装指定版本

[GaussDB MCP 0.1.1](https://pypi.org/project/mcp-huaweicloud-gaussdb/0.1.1/) 已发布到 PyPI。
`uvx` 会自动安装 `huaweicloud-mcp-core>=1.0,<2` 及其他依赖。

```bash
HUAWEICLOUD_MCP_READ_ONLY=true uvx mcp_huaweicloud_gaussdb@0.1.1
```

在 MCP 客户端中注册同名服务。示例使用北京四（`cn-north-4`），请按实际目标区域设置
`HUAWEICLOUD_REGION`。该环境变量可独立覆盖凭证文件中的区域。

```json
{
  "mcpServers": {
    "huaweicloud-gaussdb": {
      "command": "uvx",
      "args": ["mcp_huaweicloud_gaussdb@0.1.1"],
      "env": {
        "HUAWEICLOUD_REGION": "cn-north-4",
        "HUAWEICLOUD_MCP_READ_ONLY": "true"
      }
    }
  }
}
```

## 凭证配置

凭证按以下优先级成套选择 AK/SK/STS Token；某来源不完整时不得拼接其他来源。Region 可独立覆盖：

1. `HUAWEICLOUD_ACCESS_KEY`、`HUAWEICLOUD_SECRET_KEY`、
   `HUAWEICLOUD_SECURITY_TOKEN`、`HUAWEICLOUD_REGION`。
2. `HUAWEICLOUD_MCP_CREDENTIALS_FILE` 指向的 MCP 自管 JSON 文件。
3. `~/.config/huaweicloud/credentials.json` 中的 huaweicloud-devkit S1 凭证。

devkit 字段映射为：

| devkit S1 | MCP 设置 |
|---|---|
| `ak` | `access_key` |
| `sk` | `secret_key` |
| `securityToken` | `security_token` |
| `region` | `region` |

Project ID 和 Domain ID 不从 devkit S1 读取。缺少 Project ID 时，MCP 使用 IAM 项目列表
按区域自动发现。仅在自动发现无法唯一匹配时才设置 `HUAWEICLOUD_PROJECT_ID`。

可用的控制变量：

| 变量 | 用途 |
|---|---|
| `HUAWEICLOUD_DEVKIT_CREDENTIALS_FILE` | 覆盖 devkit S1 默认路径 |
| `HUAWEICLOUD_SKIP_DEVKIT_CREDENTIALS=1` | 禁用 devkit 凭证回退 |
| `HUAWEICLOUD_MCP_READ_ONLY=true` | 阻断所有 WRITE 和 DANGEROUS 工具 |
| `HUAWEICLOUD_MCP_GUARDRAILS_CONFIG` | 指定安全护栏 YAML |
| `HUAWEICLOUD_MCP_PROTECTED_IDS` | 保护资源 ID，逗号分隔 |
| `HUAWEICLOUD_MCP_PROTECTED_NAMES` | 保护资源名称，逗号分隔 |
| `HUAWEICLOUD_MCP_PROTECTED_TAGS` | 保护标签，例如 `environment=production` |
| `HUAWEICLOUD_MCP_AUDIT_FILE` | JSONL 审计文件路径 |

MCP 自管凭证文件在 Linux/macOS 上必须是普通文件且权限为 `0600`。devkit S1 由 devkit 管理，
读取时不强制 `0600`。两种文件都会在每次工具调用时重新读取，因此凭证轮换无需重启 MCP。

## 安全要求

✅ 正确：

- 在客户端环境或受控凭证文件中配置凭证。
- 优先使用 IAM 用户或临时 SecurityToken。
- 先启用只读模式完成联通验证。

❌ 错误：

- 让用户在对话中粘贴 AK/SK、SecurityToken 或数据库密码。
- 把真实凭证写入 MCP 配置示例、Skill、脚本或 Git 仓库。
- 通过打印环境变量检查凭证内容。

## 验证

1. 启动 MCP 后确认客户端能列出工具。
2. 调用 `list_instances(limit=1)`；无实例时空列表也表示认证和区域路由成功。
3. 调用 `discover_create_options(limit=1)` 验证 IAM Project 自动发现与 VPC 只读权限。
4. 使用[启动与只读护栏验证](verification-method.md)的本地脚本，确认写操作在访问云端前被拒绝。

如果返回 `MCP_CREDENTIAL_ERROR`，只检查凭证来源是否存在、字段名、region 和文件权限，不输出
任何凭证值。如果返回权限错误，按 `iam-policies.md` 补充最小权限后再验证。

HTTP 默认仅监听 `127.0.0.1`。绑定非回环地址需配置至少 32 字符的 `HUAWEICLOUD_MCP_HTTP_TOKEN`、精确的 `MCP_SERVER_ALLOWED_HOSTS`；浏览器接入需配置 `MCP_SERVER_ALLOWED_ORIGINS`。客户端每次请求携带 `Authorization: Bearer <token>`，远程流量经 HTTPS 网关转发。这是接入 Token 校验，不是 OAuth 授权服务器。
