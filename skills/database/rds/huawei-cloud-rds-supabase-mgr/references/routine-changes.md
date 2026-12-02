# 场景八：日常变更

> 何时读：路由表命中"对已有应用做单项变更"意图时读本手册。敏感字段契约见 [本地请求与字段契约](local-requests.md)。

**触发**：用户要求对已有应用做单项变更。

## 运维管理总览（统一纪律）

应用启停与重启、托管实例详情/启停/重启、安全组换绑、应用改密、Key 重置与 SSL 开关共用统一节奏——**先只读核对**目标状态与进行中动作（状态护栏不满足即被拦截并如实转述）→ **两段式**预览确认提交 → 受理返回 `job_id`/`workflowId` 后经 `show_operation_job_status` **跟踪至终态** → **回查**资源确认业务结果（应用创建除外，使用专用 `show_supabase_creation_progress`）。启停与重启建议低峰执行；停止应用不停托管实例；**先启实例再启应用**是正确顺序。

变更后统一节奏：任务至终态（`show_operation_job_status`）→ 回查资源 → 涉登录/存储的业务验证；所有返回 `job_id` 的操作类工具受理后必须跟踪至终态。Key 重置后新值是新记录，不用旧 key_id 取值，按[接入信息与密钥交付](access-info-keys.md)重新交付。工具风险分级以运行时声明为准，全表见[工具全表](tool-catalog.md)。

## 变更快查表

| 变更 | 工具 | 关键点 |
|---|---|---|
| 启动应用 | `start_supabase_application` | 状态护栏：仅停止态且无进行中操作可受理；启动应用不会自动启动托管实例，实例状态异常可能启动失败；异步返回 job_id，跟踪至终态后回查 |
| 停止应用 | `stop_supabase_application` | 状态护栏：仅运行态（normal）且无进行中操作可受理；不停托管实例、实例继续计费，停止期间应用功能不可用；建议低峰执行；异步 job 跟踪 |
| 重启应用 | `restart_supabase_application` | 状态护栏：仅运行态（normal）且无进行中操作可受理，已停止应用须先启动；重启内部组件、短暂服务中断并释放内存缓存；建议低峰执行；异步 job 跟踪 |
| 查托管实例 | `show_supabase_managed_instance` | 目标强制解析自应用 `managed_instance`（不接受裸 `instance_id`）；返回引擎/版本/instance_status（normal=正常、shutdown=已停止等）/规格/磁盘/可用区/进行中动作，附计费与十五天自动启动说明 |
| 停止托管实例 | `stop_supabase_managed_instance` | 状态护栏：仅 normal 且无进行中操作；仅超高IO/SSD云盘/极速型SSD 的按需实例可停（专属云不支持）；VM 停止计费、EIP/存储/备份继续计费；默认停止十五天，十五天内未开启将于可维护时段自动启动；已停止实例删除不进回收站；停止主实例同时停止只读实例；停止期间应用功能不可用；异步 job 跟踪 |
| 启动托管实例 | `start_supabase_managed_instance` | 状态护栏：仅已停止（shutdown）实例可开启；启动主实例同时启动只读实例；可能因资源不足开启失败；正确顺序先启实例再启应用；异步 job 跟踪 |
| 重启托管实例 | `restart_supabase_managed_instance` | 状态护栏：仅 normal、未冻结且无进行中操作；创建/扩容/变更规格/备份/恢复/修改端口期间不能重启；重启期间实例不可用、应用功能受影响；建议低峰执行；异步 job 跟踪 |
| 改应用密码 | `change_supabase_application_password` | 新密码写本地请求文件；仅修改应用登录密码（dashboard 用户 supabase），托管实例 root 登录密码不在本工具范围（实例密码经控制台实例管理修改）；修改后旧密码会话失效 |
| 重置 API Key | `reset_supabase_api_key` | 异步：旧 Key 逐渐失效、新 Key 是一条新记录；新值须按[接入信息与密钥交付](access-info-keys.md)重新交付；提前告知下游会断 |
| 开/关 SSL | `change_supabase_ssl` | 开需证书 ID——三路径获取：复用（`list_ssl_certificates`）/购买（`purchase_supabase_ssl_cert` 推荐，免费档 DV_SSL_CERT_BASIC；付费档生成待支付订单）/导入自有；纯 EIP 公网 IP 证书仅文件验证；关必须不带证书；切换会闪断，建议低峰执行，生效后提醒改回调地址协议 |
| 绑/解绑 EIP | `change_supabase_eip` | 绑定须 ID+IPv4 两样；解绑两样都不带；解绑不释放 EIP、不停计费；绑定后必须同步 `api_external_url`（场景四第 3 步），解绑后旧公网地址失效 |
| 注册/匿名开关 | `update_supabase_auth_flags` | 只改传入的开关 |
| 改 Auth 配置 | `update_supabase_auth_config` | 同场景六；字段省略=不变 |
| 存储变更/轮换 | `update_supabase_storage` | 同场景五第 4 步 |
| 安全组规则收窄 | `delete_supabase_security_group_rule` | 先核对该组未被其他资源共用 |
| 修改安全组绑定 | `change_supabase_security_group` | 三目标（`application` 应用自身 / `managed_instance` 强制解析自应用 `managed_instance`、不接受裸 `instance_id` / `attachable_instance` 仅限可挂载候选清单内实例）；多组全量替换——清单即最终清单，未列入的既有组被摘除，须保留的组一并列入，preview 明示替换语义与 8443/5432 失联风险；仅 normal 且无进行中操作可受理，创建、数据库升级、变更规格、创建/删除用户状态不能设置；替换期间连接可能短暂中断；两段式，返回 workflowId 经 `show_operation_job_status` 跟踪至终态 |

## 应用启停与重启

| 操作 | 工具 | 校验点 |
|---|---|---|
| 启动应用 | `start_supabase_application` | 操作前 `show_supabase_application` 核对状态与 `current_actions`（状态护栏：start 仅停止态且无进行中操作）；启动应用不会自动启动托管实例，实例状态异常可能启动失败；异步返回 job_id，跟踪至终态后回查应用状态 |
| 停止应用 | `stop_supabase_application` | 操作前同上核对（状态护栏：stop 仅运行态 normal 且无进行中操作）；不停托管实例、实例继续计费，停止期间应用功能不可用；建议低峰执行；异步 job 跟踪至终态 |
| 重启应用 | `restart_supabase_application` | 操作前同上核对（状态护栏：restart 仅运行态 normal 且无进行中操作，已停止应用须先启动）；重启内部组件、短暂服务中断并释放内存缓存；建议低峰执行；异步 job 跟踪至终态 |

## 托管实例详情与启停重启

四个工具均以 `application_id` 入参，目标实例强制解析自该应用的 `managed_instance` 字段——**不接受裸 `instance_id`，杜绝误操作独立数据库实例**；无 `managed_instance` 的应用直接被拦截。异步任务用 `show_operation_job_status` 跟踪至终态，回查工具为 `show_supabase_managed_instance`。

| 操作 | 工具 | 校验点 |
|---|---|---|
| 查托管实例 | `show_supabase_managed_instance` | application_id；返回引擎/版本/instance_status（normal=正常、shutdown=已停止等）/规格/磁盘/可用区/进行中动作，附关键计费与十五天自动启动说明 |
| 停止托管实例 | `stop_supabase_managed_instance` | 操作前 `show_supabase_managed_instance` 核对 instance_status 与进行中动作（状态护栏：stop 仅 normal 且无进行中操作）；仅超高IO/SSD云盘/极速型SSD 的按需实例可停（专属云不支持）；VM 停止计费、EIP/存储/备份继续计费；默认停止十五天，十五天内未开启将于可维护时段自动启动；已停止实例删除不进回收站；停止主实例同时停止只读实例；停止期间应用功能不可用；异步 job 跟踪 |
| 启动托管实例 | `start_supabase_managed_instance` | 操作前核对 instance_status（状态护栏：start 仅 shutdown 可开启）；启动主实例同时启动只读实例；可能因资源不足开启失败；**顺序建议：先启实例再启应用**（启动应用不会自动启动实例）；异步 job 跟踪 |
| 重启托管实例 | `restart_supabase_managed_instance` | 操作前核对 instance_status、冻结状态与进行中动作（状态护栏：restart 仅 normal、未冻结且无进行中操作；创建/扩容/变更规格/备份/恢复/修改端口期间不能重启）；重启期间实例不可用、应用功能受影响；建议低峰执行；异步 job 跟踪 |

## 安全组绑定修改

`change_supabase_security_group`（DANGEROUS，两段式）经 RDS SetSecurityGroup 修改目标绑定的安全组，三目标模式互斥使用：

| 目标 | 入参 | 语义与校验 |
|---|---|---|
| `application` | `application_id` | 应用自身的安全组；仅运行态（normal）且无进行中操作可受理 |
| `managed_instance` | `application_id` | 应用托管实例——目标强制解析自该应用的 `managed_instance` 字段，不接受裸 `instance_id`；无托管实例直接拦截 |
| `attachable_instance` | `instance_id` | 挂载已有实例创建场景的前置安全组准备——实例必须在本环境可挂载候选清单内（`list_supabase_manageable_instances`），清单外直接拒绝 |

执行纪律：

- **多组全量替换**：`security_group_ids` 为非空安全组 UUID 清单，所给清单即最终清单——须保留的既有组必须一并列入，未列入的既有组被摘除；预览回读当前安全组并在 impact 明示替换语义与 8443/5432 失联风险（摘掉承载 8443 入方向或 5432 出方向的组，应用即不可访问）。
- **官方状态约束**：实例在创建、数据库升级、变更规格、创建用户、删除用户状态下不能设置；替换期间连接可能短暂中断。被拒如实转述，待任务终态后重新预览。
- **跟踪**：受理返回 workflowId，经 `show_operation_job_status` 查询至终态后回查目标绑定的安全组。
- **分工边界**：本工具换"绑哪些组"；组内规则的增删仍使用 `add_supabase_security_group_rule` / `delete_supabase_security_group_rule`。
- **通道口径**：换绑经 RDS SetSecurityGroup 接口，无 KooCLI 依赖；安全组六个工具（查列表/查详情、建组、增删规则、删组）均经本机 KooCLI 通道执行。
- **全 0 网段拒收**：规则工具按设计拒收 0.0.0.0/0 全 0 网段（入/出方向均拒）；既有组确需单独放行 /0 时，由操作方在 MCP 之外经 KooCLI 原生命令执行（须用户明确确认）——Agent 侧唯一例外（KooCLI 安装与隐私协议处置见[CLI 安装指南](cli-installation-guide.md)）。

## 应用密码修改

`change_supabase_application_password`（DANGEROUS，两段式）仅修改应用登录密码，新密码只经本地请求文件别名引用：

| 操作 | 工具 | 校验点 |
|---|---|---|
| 改应用密码 | `change_supabase_application_password` | 仅修改应用登录密码（dashboard 用户 supabase）；托管实例 root 登录密码不在本工具范围，实例密码经控制台实例管理修改；修改后旧密码会话失效；新密码明文不进对话 |

## 验证方式

变更任务到终态后回查对应资源字段已生效。
