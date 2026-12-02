# IAM 权限策略（iam-policies.md）

> 何时读：评审者核对技能包四件套时；需要区分「数据库层权限（GRANT / RLS）」与「云管理面 IAM 权限」两类报错时；平台运维方需在管理面核实部署事实（参数模板、实例状态）时。

## 1. 边界声明：运行本技能不需要任何 IAM 授权

本技能是**纯只读规则库**：全包为 Markdown 文档，零脚本、零云调用、零凭证——不调用任何华为云 OpenAPI 与 KooCLI，不创建、不修改、不删除任何云资源。因此：

- **使用本技能本身不需要任何 IAM 授权项**，也不存在对应的最小权限策略要求。
- 技能规则只产出 SQL 与操作建议，不由技能执行；执行通道（MCP `execute_sql`、psql、RDS 控制台）与所需凭证由用户自行具备，属技能范围外。
- 规则中的部署专属建议（如「参数经 RDS 参数模板调整」）指向用户在控制台 / OpenAPI 上的操作；该操作的授权归属操作账号，不在本技能内声明写权限。
- 红线：**不得为了修一个 `GRANT` / RLS / `42501 permission denied` 类报错去申请 IAM 权限**——数据库层权限问题一律用数据库层 SQL 解决，见 SKILL.md 症状路由表与 `security-rls.md` / `security-privileges.md`。

## 2. 两类权限模型辨析

数据库层权限与云管理面 IAM 是**两套独立体系**，报错场景容易混淆：

| 维度 | 数据库层（本技能规则的处置落点） | 云管理面 IAM（本技能范围外） |
|---|---|---|
| 对象 | 表、schema、函数、行数据 | RDS 实例、参数模板、备份等云资源 |
| 模型 | PostgreSQL `GRANT` + RLS 策略 + 角色 | IAM 细粒度 Action（`服务:资源:动作`） |
| 典型症状 | `42501 permission denied`、表不可见、空结果、越权可见 | `403 DBS.280015`、`401 APIGW.0301` |
| 处置落点 | 本技能规则库（`security-rls.md`、`security-privileges.md`） | 控制台 / OpenAPI 侧的授权管理，与本技能无关 |

`42501 permission denied` 一律是数据库层问题：按错误文本的 `GRANT` 提示执行或先查 RLS 策略，**不要**增加 IAM Action。

## 3. 辅助场景：管理面只读核实（可选，非本技能运行必需）

若平台运维方要在管理面核实 `rds-deployment.md` 规则引用的部署事实（实例参数模板是否开启 `pg_stat_statements` / `pg_cron`），以下是只读核实所需的最小授权项（Action 名称与同类技能一致，取自 IAM 授权项 schema，未按命名规律推断）：

| 核实动作 | 管理面操作 | 细粒度 Action（只读） |
|---|---|---|
| 列实例 / 查实例详情 | ListInstances / ShowInstance | `rds:instance:listAll` / `rds:instance:get` |
| 查实例参数（核实扩展与参数是否开启） | ShowConfiguration | `rds:instance:getParameter` |
| 慢日志 / 错误日志核对 | ShowSlowLog / ShowErrorLog | `rds:log:getSlowLogs` / `rds:log:getErrorLogs` |

> 系统策略 `RDS ReadOnlyAccess` 通常已覆盖上表；缺授权不影响本技能的任何功能。写类 Action（`rds:instance:update` 等）与本技能无关，明确不因本技能申请。

## 4. ✅/❌ 正误对比

- ✅ 评审口径：本技能零 IAM 依赖成立（全包无 AK/SK、无云调用、无执行面）
- ❌ 为「运行这个规则库技能」申请任何 IAM 策略（无对应云操作，属过度授权）
- ❌ 把数据库层 `42501` 报错当成 IAM 权限缺失处理（两类模型见第 2 节辨析表）
