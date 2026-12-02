# IAM 权限策略（iam-policies.md）

> 何时读：为运行本技能的账号规划最小授权时；管理面只读诊断被 403 拒绝时；或需要区分 IAM 权限与 Supabase 密钥 / RLS 权限两类报错时。

## 1. 边界声明：本技能不调用云管理面写 API

本技能是只读知识层。所有数据面操作（查询、SQL 执行、用户管理、存储配置）经 `mcp-huaweicloud-rds-supabase` 数据面 MCP 服务器、Kong 网关、PostgREST / GoTrue / Storage 执行，凭据为 Supabase JWT（`anon` / `service_role`），而非 IAM AK/SK。

- 本技能不直接调用 RDS / CES 等云服务 OpenAPI 与 KooCLI，不创建、修改或删除任何云资源（实例、备份、EIP、安全组、参数模板、用户与密钥）。
- 因此运行本技能本身不需要任何 IAM 写权限。下方 IAM 授权项仅服务于平台运维方在管理面进行只读诊断的辅助场景，属可选能力；缺少授权不影响客户端集成、认证排查与数据面操作。
- 硬性约束：不得为解决 RLS / GRANT 报错而调用云管理面写 API（如授权项 `rds:instance:update`、`rds:databasePrivilege:grant`）。数据面权限问题只能在数据库层通过 SQL（`GRANT`、RLS 策略）解决，见 SKILL.md 症状路由表。

## 2. 两类权限模型辨析

数据面与云管理面是两套独立的权限体系，报错文案相似但处置方式完全不同：

| 维度 | 数据面（本技能主路径） | 云管理面（本技能范围外） |
|---|---|---|
| 入口 | Kong 网关（`HUAWEICLOUD_MCP_RDS_SUPABASE_URL`），HTTP 协议 | RDS / CES OpenAPI、控制台、KooCLI |
| 凭据 | Supabase JWT：`anon` / `service_role` 密钥 | IAM AK/SK 与 IAM 身份策略 |
| 授权模型 | PostgreSQL `GRANT`、RLS 策略、两层只读开关 | IAM 细粒度授权项（`服务:资源:动作`） |
| 典型报错 | PostgREST `42501 permission denied`、表不可见、空结果 | `403 DBS.280015`、`401 APIGW.0301` |
| 处置方式 | SKILL.md 症状路由表、[verification-method.md](verification-method.md) | 本文件第 3、6 节 |

`42501 permission denied` 一律属于数据库层问题：按错误文本给出的 `GRANT` 提示执行，或先检查 `get_rls_status` / `list_rls_policies`，不应增加 IAM 授权项。

## 3. 管理面只读诊断的最小权限

下表列出本技能涉及的诊断场景所需的最小只读授权项。授权项名称取自 IAM 授权项 schema（rds 服务 151 条、ces 服务 293 条）逐条核对命中，未按命名规律推断；资源列给出该授权项的 URN 模板。

| 诊断动作 | 对应管理面操作 | 细粒度授权项 | 资源 |
|---|---|---|---|
| 列实例 / 查实例详情 | ListInstances / ShowInstance | `rds:instance:listAll` / `rds:instance:get` | `rds:<region>:<account-id>:instance:<instance-id>`（`listAll` 不绑定资源） |
| 查实例参数（核实 `pg_stat_statements` / `pg_cron` 是否开启） | ShowConfiguration | `rds:instance:getParameter` | instance URN |
| 慢日志 | ShowSlowLog | `rds:log:getSlowLogs` | instance URN |
| 错误日志 | ShowErrorLog | `rds:log:getErrorLogs` | instance URN |
| 实例诊断结果 | ShowDiagnosisResult | `rds:instance:getDiagnosisResult` | instance URN |
| 监控指标与命名空间维度 | ShowMetricData / BatchListMetricData | `ces:metricData:get` / `ces:namespacesDimensions:get` | `*`（不绑定资源） |

系统策略（如 `RDS ReadOnlyAccess`、`CES ReadOnlyAccess`）通常已覆盖上表内容；实际可用性与策略名以控制台《权限及授权项说明》为准。

## 4. 最小只读策略 JSON

身份策略版本按 IAM 5.0 规范填写 `5.0`（兼容传统 v3 模板时才使用 `1.1`，不使用未经核实的版本号）：

```json
{
  "Version": "5.0",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["rds:instance:listAll"],
      "Resource": ["*"]
    },
    {
      "Effect": "Allow",
      "Action": [
        "rds:instance:get",
        "rds:instance:getParameter",
        "rds:instance:getDiagnosisResult",
        "rds:log:getSlowLogs",
        "rds:log:getErrorLogs"
      ],
      "Resource": ["rds:<region>:<account-id>:instance:<instance-id>"]
    },
    {
      "Effect": "Allow",
      "Action": ["ces:metricData:get", "ces:namespacesDimensions:get"],
      "Resource": ["*"]
    }
  ]
}
```

生产环境应将 `Resource` 从 `"*"` 收敛为具体实例 URN 列表；仅在需要跨实例排障时保留 `listAll` 的 `"*"`。

## 5. 明确不授予的写类授权项

以下授权项均真实存在（同为授权项 schema 命中），但不属于本技能，不应加入策略：

| 授权项 | 归属 | 说明 |
|---|---|---|
| `rds:instance:create` / `rds:instance:update` / `rds:instance:deleteInstance` | 管理面运维 | 实例创建、变配、删除 |
| `rds:instance:restart` / `rds:instance:modifySpec` / `rds:instance:singleToHa` | 管理面运维 | 重启、规格与高可用变更 |
| `rds:instance:modifyPort` / `rds:instance:modifySecurityGroup` / `rds:instance:modifyPublicAccess` | 管理面运维 | 网络与访问控制 |
| `rds:backup:create` / `rds:backup:delete` / `rds:instance:modifyBackupPolicy` | 管理面运维 | 备份与备份策略 |
| `rds:param:apply` / `rds:param:save` / `rds:instance:updateParameter` | 管理面运维 | 参数模板与参数修改（本平台参数经 RDS 参数模板生效，见 SKILL.md 平台约束） |
| `rds:password:update` | 管理面运维 | 重置实例管理员密码 |
| `rds:database:createDatabase` / `rds:databaseUser:create` / `rds:databasePrivilege:grant` | 管理面 API | 对应数据面的 DDL/DCL；本技能一律通过 MCP `execute_sql` 执行 SQL，不使用管理面 API |

## 6. 权限失败处理流程（必须执行）

1. 管理面 403（`DBS.280015` / `access denied`）：对照第 3 节定位缺失的授权项，向用户展示所需授权项与第 4 节策略 JSON，指导在 IAM 控制台创建自定义策略或改用只读系统策略，授权完成后重试。不得改用 `rds:*` 通配符绕过，也不得改用写类授权项。
2. 数据面 `42501 permission denied`：判定为数据库层权限问题，按错误文本执行对应 `GRANT`，或先通过 `get_rls_status` / `list_rls_policies` 定位 RLS；不修改 IAM。
3. 管理面 `401 APIGW.0301`：IAM 账号级限流锁定，既非签名错误也非权限缺失。立即停止全部云调用（含只读），静默数分钟后执行一次只读探测；锁定期间任何重试都会延长锁定时间。
4. 两层只读拦截：`execute_sql` 的 `read_only` 白名单或 `HUAWEICLOUD_MCP_READ_ONLY` 拦截写语句属预期行为，为接入配置问题而非权限缺失；按需放开配置，不补充 IAM 授权。

## 7. 正误对比

- ✅ 仅授予第 3 节列出的只读授权项，`Resource` 收敛到实例 URN。
- ✅ `42501` 通过 GRANT / RLS 处置；`DBS.280015` 才通过 IAM 补充授权。
- ❌ `"Action": ["rds:*"]`、`"rds:*:*"` 或 `"Action": "rds"`：过宽通配，不满足最小权限要求。
- ❌ 按工具名或报错文案推测授权项（如 `rds:supabase:execute`）：本技能不存在此类授权项。
- ❌ 将 `service_role` 密钥当作 IAM 凭据，或通过管理面写 API 规避 RLS 报错。
- ❌ 为满足 `--cli-region` 类检查而为数据面命令编造 CLI 参数：本技能数据面仅有 MCP 通道，无 KooCLI 依赖。
