# 场景二：挂载已有 PG 实例创建应用

> 何时读：路由表命中"挂载已有实例创建应用"意图时读本手册；执行复杂场景或排障时加载，不必全读。字段级秘密契约见 [本地请求与字段契约](local-requests.md)。

**触发**：用户已有 PostgreSQL 实例，要将其纳入 Supabase 托管创建应用（manage_type=existed_instance）。创建工具 `create_supabase_link_exist_instance` 为 DANGEROUS 级，风险以运行时声明为准（[工具全表](tool-catalog.md)）。

## 操作表

| 步骤 | 工具 | 关键参数 | 校验点 |
|---|---|---|---|
| 1. 意图四问 | — | 同场景一（creation-new.md） | 托管来源取已有实例 |
| 2. 候选清单 | `discover_db_instance_for_create`（或 `list_supabase_manageable_instances`） | scenario=existed_instance | 全量候选（每页 20 条分页渲染仅出现在编排基线 `plan_supabase_creation_arrangement` 的候选展示；`discover_db_instance_for_create` / `list_supabase_manageable_instances` 返回全量列表）；`current_actions` 非空或状态非 ACTIVE 的实例必须排除；用户选定 instance_id |
| 3. 实例详情 | `discover_db_instance_for_create` | instance_id | 版本/部署类型/端口/可用区/网络信息回填编排 |
| 4. 写请求文件 | 本地操作 | manage_type=existed_instance、existing_instance{instance_id, database_name="root", database_pwd} | database_name 固定 root 不能改；root 密码只入文件（存量密码不受创建密码规则约束） |
| 5. 预览 | `create_supabase_link_exist_instance` | request_ref、public_access_cidr、confirm=false | 脱敏参数与应用组方案交用户核对 |
| 6. 确认提交 | 同上 | confirm=true + plan_id | 自动建应用组（8443 入方向三选一+5432 出方向指向实例子网 CIDR）；实例自身安全组不动 |
| 7. 跟踪 | `show_supabase_creation_progress` | application_id、application_job_id | 无实例任务；约 20-30 分钟；返回 `scenario` 固定为 `existed_instance`（与 manage_type 一致） |
| 8. 回查 | `show_supabase_application` | application_id | managed_instance 指向所选实例 |

## 补充契约

- `public_access_cidr` 三选一（`auto`/`open`/自定义有界 CIDR）与 open 的执行主体规则同场景一：传 `open` 时由 MCP 工具**内部**经其内嵌 KooCLI 通道创建全 0 入方向规则；**事后**对既有安全组单独放行 0.0.0.0/0 才由操作方在 MCP 之外经 KooCLI 原生命令执行（规则工具按设计拒收全 0 网段，入/出方向均拒）——Agent 侧直接使用 KooCLI 的唯一例外。
- 请求文件顶层与 `managed_instance` 均不得携带 `security_group_id`——应用组由创建工具在确认后自动创建并注入（携带即拒绝并提示删除）；自备安全组在创建完成后经 `change_supabase_security_group` 换绑（三目标中 `attachable_instance` 即为挂载场景的前置安全组准备）。
- 提交返回 202 + application_id + 应用工作流 ID（无实例任务）；等待节奏同场景一——提交后先查 1 次抓秒级失败，之后每次用户回来问再查 1 次。
- 意图四问其余三问（存储/公网/HTTPS）同场景一；存储启用、公网开通、登录配置与接入交付分别见场景五（obs-storage.md）、场景四（public-access.md）、场景六（auth-login.md）、场景七（access-info-keys.md）。

## 验证方式

- `show_supabase_application` 状态就绪且 `managed_instance` 指向所选实例；
- 其余同场景一（公网/登录/交付的收尾验证，见 creation-new.md）。
