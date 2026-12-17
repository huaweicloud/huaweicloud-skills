# 场景一：从零创建（新建实例，推荐）

> 何时读：路由表命中"新建实例创建应用"意图时读本手册；执行复杂场景或排障时加载，不必全读。字段级秘密契约见 [本地请求与字段契约](local-requests.md)。

**触发**：用户要从零创建 RDS Supabase 应用，数据库也一起新建（manage_type=newly_instance，推荐路径）。完成标准不是"创建成功"，而是"用户能用浏览器打开、能用密钥连上"——创建、公网开通与接入信息交付缺一不可。创建工具 `create_supabase_with_new_instance` 为 DANGEROUS 级，风险以运行时声明为准（[工具全表](tool-catalog.md)）。

## 意图四问（进入配置前必须问完，不得默认、不得替用户决定）

| 问题 | 答案的后果 |
|---|---|
| 数据库来源？新建还是用已有 PG？ | 新建实例（newly_instance，本场景，推荐）/ 挂载已有实例（existed_instance，见场景二 creation-existing.md） |
| 要传文件吗？（图片、视频、附件都算） | 要 → **创建前**按场景五（obs-storage.md）定 OBS 方案（复用或新建也问用户）；桶名+AK/SK 进 `storage_component`——**强烈建议创建时当场启用**（事后可经场景五补开对接，但避免遗漏与流程拉长）。不要 → `storage_component` 写 `{"enabled":false}`（三字段全空），不能整个省略 |
| 公网访问怎么安排？（公网浏览器访问必须绑 EIP：购买可先于应用，绑定须应用就绪后） | 提前购 → 创建等待期内先购 EIP，应用就绪后立即绑定并同步 `api_external_url`（场景四，总时长最短）；创建后配 → 创建完成再按场景四（public-access.md）处理（EIP+安全组+`api_external_url` 同步）；仅内网 → 不购 EIP，明确告知用户公网浏览器无法访问 |
| 要 HTTPS 吗？ | 要 → 先定证书获取三路径：复用已有证书（`list_ssl_certificates` 盘点，`cert_id` 直接用于 `change_supabase_ssl`）/ 购买新证书（`purchase_supabase_ssl_cert` 两段式，推荐；免费档 DV_SSL_CERT_BASIC，付费档生成待支付订单）/ 导入自有 SCM 证书；纯 EIP 公网 IP 无域名时证书仅支持文件验证；SCM 为全局服务，证书盘点与购买区域固定 cn-north-4，`list_ssl_certificates` 的 limit 参数硬约束 10-50。创建后切 SSL；不要 → 走 http |

答全后喂给 `plan_supabase_creation_arrangement(manage_type, az_code, ...)`。部署模式是否支持 Ha 不猜：`list_supabase_flavors_with_azs(az_code, mode="Ha")` 成功 → Single/Ha 都可选；被拒 → 该环境仅 Single，如实告知。

**应用名先定**：`discover_supabase_create_basic_options` 返回的 `name.suggested` 只是建议名；用户确认或改名后，再以最终名调用 `discover_supabase_storage(app_name=最终名)`，并把最终名写入请求文件的 `name` 与 `storage_component.bucket_name`。编排基线中的 `name` 与桶名是建议值，以请求文件为准。

## 操作表

| 步骤 | 工具 | 关键参数 | 校验点 |
|---|---|---|---|
| 1. 意图四问 | — | needs_storage/needs_public_access/needs_ssl 三态意图（公网时序三选一映射：提前购/创建后配 → needs_public_access=true，仅内网 → false） | 四问全有明确答复；存储答复必须在创建前拿到 |
| 2. 编排基线 | `plan_supabase_creation_arrangement` | manage_type=newly_instance、az_code、意图参数 | 三必选模块已固化（应用与实例规格分开单独询问；实例默认推荐与应用同规格，并按所选 AZ 与部署模式的可售性过滤——同规格不可售时回退为发现推荐或同组可售规格，并在 `flavor_match` 标注 `fallback_reason`）、creation_flow 步骤编号齐全、decision_points 清空或已答复 |
| 3. 应用要素发现 | `discover_supabase_create_basic_options` | az_code | version 取当前最高（x.y.z 应用版本）；Ha 实时探测结果如实采纳；应用规格按规格类型分组展示全部可售（可选或自定义，**推荐生产档**：通用型、内存 ≥8GB 的最小可售规格，如 2U8G）；**必须向用户告知：推荐为生产档，2U4G 级规格不推荐——仅测试验证场景可用、不能用于生产环境**；展示 `production` 块——具体规格码与 vCPU/内存、最低适配档性质（更大负载可在 groups 清单选更高档）、无生产档时 recommended 为 null 且如实告知（编排路径 `flavor_options.production` 与 discover 路径 `flavor_ref.production` 同构；旧版仅有 `production_hint` 裸码或仅有清单时，按内存 ≥8GB 判定并说明） |
| 4. 实例要素发现 | `discover_db_instance_for_create` | scenario=newly_instance、mode | 实例规格按 group_type 十大类分组展示全部可售规格，默认推荐与应用同规格；磁盘类型展示中文名与实时兼容规格类型；引擎版本、规格、磁盘类型均为实时推荐值 |
| 5. 网络选址 | `discover_network_for_create` | scenario=newly_instance | 选定 IP 充足的 VPC/子网（优先 2 个空闲 IP、备选 1 个）并给出双组安全组规格；区域无可用网络时返回默认推荐（VPC `default_vpc` 192.168.0.0/16 + 子网 `default_subnet` 192.168.0.0/24，建在实例所在可用区），按 `default_create` 建网后重跑一次发现取真实 ID；发现工具本身不创建资源 |
| 6. 写请求文件 | 本地操作 | 见"创建请求体" | 秘密全部入文件；预览前过"预览前逐项核对清单" |
| 7. 预览 | `create_supabase_with_new_instance` | request_ref、public_access_cidr、confirm=false | 脱敏参数、双组安全组方案、obs_plan 交用户核对；plan_id 记录在案 |
| 8. 确认提交 | `create_supabase_with_new_instance` | 同参数 confirm=true + plan_id | 10 分钟内、参数未变；提交时自动创建应用组 `supabase-app-sg` 与数据库组 `supabase-db-sg` 两个专用安全组（应用组 8443 入方向 + 5432 出方向指向子网 CIDR，数据库组 5432 入方向指向子网 CIDR）、启用存储时确保 OBS 桶存在（已有复用、缺失新建、全局重名自动追加短 uuid），全部回填注入后一次提交 |
| 9. 跟踪 | `show_supabase_creation_progress` | application_id、application_job_id、instance_id、instance_job_id | 实例先就绪、应用任务才开始；约 20-30 分钟；返回 `scenario` 固定为 `newly_instance`（与 manage_type 一致）；提前购 EIP 分支在本步等待期内执行场景四步骤 1（购买），应用就绪（步骤 10 确认）后立即绑定并同步 `api_external_url` |
| 10. 回查 | `show_supabase_application` | application_id | 状态 normal、无进行中操作、托管实例正常 |
| 11. 后续 | 场景四/五/六/七（public-access.md / obs-storage.md / auth-login.md / access-info-keys.md） | — | 公网、登录、交付按需执行 |

`public_access_cidr` 三选一：

- `auto`：探测当前设备出口 IP，失败提示改传自定义或 open；
- `open`：0.0.0.0/0——传 open 时由 MCP 工具**内部**经其内嵌 KooCLI 通道创建全 0 入方向规则，仍须两段式确认与用户明确同意；
- 自定义有界 CIDR：全 0 网段必须直接传 open，自定义必须严格有界。

**事后**对既有安全组单独放行 0.0.0.0/0 才需操作方在 MCP 之外经 KooCLI 原生命令执行（规则工具按设计拒收全 0 网段，入/出方向均拒）——这是 Agent 侧直接使用 KooCLI 的唯一例外。

## 创建请求体（写入本地请求文件的完整字段）

真实可用的创建请求示例（新建实例；选主备时把 mode/ha 换成对应值；charge_info 固定按需）：

```json
{"name":"rds-supabase-5a55","basic_config":{"region":"cn-east-3","vpc_id":"<VPC ID>","subnet_id":"<子网 ID>","time_zone":"UTC+08:00"},"storage_component":{"enabled":false},"version":"1.0.0","mode":"Single","flavor_ref":"rds.supabase.n1.large.4","availability_zone":"cn-east-3a","password":"<本地生成的密码>","manage_type":"newly_instance","managed_instance":{"datastore":{"type":"PostgreSQL","version":"17.11.260901"},"ha":{"mode":"Single","replication_mode":"async"},"charge_info":{"charge_mode":"postPaid"},"flavor_ref":"rds.pg.n1.large.4","volume":{"type":"ESSD","size":40},"availability_zone":"cn-east-3a","password":"<本地生成的密码>","port":5432}}
```

> **`security_group_id` 不得出现在请求文件**（顶层与 `managed_instance` 均同）：专用安全组由创建工具在确认后自动创建并注入（携带即拒绝，错误会提示删除字段；自备安全组请在创建完成后经 `change_supabase_security_group` 换绑）。历史版本曾要求手填，现已废止。

密码规则（应用密码与数据库密码同规则）：8-32 位，至少包含大写字母、小写字母、数字、特殊字符（`~!@#$%^*-_+=?,`）中的三种；本地生成时只从这些字符里取，生成后直接入文件。

- **公共必填**：name（4-64 字符，中文按 3 字节计，字母或中文开头）、basic_config{region, vpc_id, subnet_id, 可选 time_zone}、version（应用版本，取当前最高）、mode（Single/Ha，与用户确认）、flavor_ref（应用规格，形如 `rds.supabase.n1.large.4`，推荐生产档）、availability_zone（Single 一个 AZ；Ha 两个不同 AZ，此处为主 AZ）、password（默认用户 supabase 的密码，兼 Dashboard 管理员登录密码）、storage_component、manage_type。
- **managed_instance 追加**：datastore{type=PostgreSQL, version=引擎版本}、ha{mode 与顶层一致，replication_mode: async/sync}、charge_info（**固定按需** `{"charge_mode":"postPaid"}`——托管实例仅支持按需计费，不支持包周期；计费规则：计费项=实例规格+存储空间（必选）+备份空间超出免费额度（存储容量 100%）部分，公网带宽/跨区域备份可选，按秒计费整点小时结算、自实例创建成功时间点起计费至删除（[计费规则](https://support.huaweicloud.com/price-rds-pg/rds_00_0005.html)））、flavor_ref（数据库规格，形如 `rds.pg.n1.large.4`，与应用规格是两回事）、volume{type: 按 `list_db_instance_storage_types` 实时结果选择, size: 40-40000 GB}、availability_zone（与顶层主 AZ 一致）、password（规则同上，可与应用密码同值）、port（默认 5432，可省略；服务端接受 2100-9500 自定义端口，本技能默认 5432 或省略，除非用户显式要求其他端口）、可选 enterprise_project_id（**仅企业项目账号需要**：取值来自 `discover_db_instance_for_create` 实时返回的企业项目列表，默认选中 default 项目；个人账号省略不填，省略时归属由服务端决定）、可选 configuration_id（参数模板 ID，取值来源 ListConfigurations，默认不传）。**security_group_id 不得携带**（数据库组由创建工具自动创建注入）。
- 不支持 tags 与未知字段——如实告知，不静默丢弃用户要求。主备是否可用以所选环境实际为准：后端拒绝时报错附 error_code/error_msg，如实转述。

## 预览前逐项核对清单

预览前把请求体逐项过一遍（秘密字段只核"已配置"，不回显值），有出入先改再预览；结论给用户看一眼。最常见的错误：version 填成 PG 版本、漏 ha、密码不合规、period_type 传数字。

| # | 字段 | 规则 | 参考值 |
|---|---|---|---|
| 1 | name | 4-64 字符，中文 3 字节，字母/中文开头 | rds-supabase-5a55 |
| 2 | basic_config | region/vpc_id/subnet_id 与环境一致；time_zone 整段 UTC-12:00~UTC+12:00，推荐 UTC+08:00 | cn-east-3 / … / UTC+08:00 |
| 3 | version | 应用版本，取当前最高 | "1.0.0"（不是 17.11.x） |
| 4 | mode | Single 或 Ha（与用户确认） | Single |
| 5 | flavor_ref | 应用规格 | rds.supabase.n1.large.4 |
| 6 | availability_zone | Single 一个 AZ；Ha 两个不同 AZ（此处主 AZ） | cn-east-3a |
| 7 | password | 8-32 位三类字符，本地生成 | （已配置） |
| 8 | storage_component | 不用存储 | {"enabled":false} |
| 9 | manage_type | 新建实例 | newly_instance |
| 10 | datastore | PostgreSQL + 引擎版本 | 17.11.260901 |
| 11 | ha | mode 与顶层 mode 一致 | {"mode":"Single","replication_mode":"async"} |
| 12 | charge_info | 固定按需：仅 `{"charge_mode":"postPaid"}`（不支持包周期） | postPaid |
| 13 | managed flavor_ref | 数据库规格（不等于应用规格）；按 group_type 十大类分组选择，默认推荐与应用同规格 | rds.pg.n1.large.4 |
| 14 | volume | 环境支持的盘型（核对中文名与实时兼容规格类型） + 容量 | ESSD / 40 |
| 15 | managed availability_zone | 与顶层主 AZ 一致 | cn-east-3a |
| 16 | managed password | 规则同应用密码，可同值 | （已配置） |
| 17 | port | 默认 5432（服务端接受 2100-9500，本技能默认 5432 或省略） | 5432 |
| 18 | enterprise_project_id | 可选——仅企业项目账号填写；个人账号省略 | （企业项目账号：列表实时选择，默认 default 项目；个人账号：留空） |

## 提交与等待

提交返回 202 + job_id + application_id + instance_id + instance_job_id（应用在实例创建成功后才触发创建，实例就绪前查不到应用任务；**两个任务分别确认**）。等待节奏：`show_supabase_creation_progress` 综合编排查询顺序 → 提交后先查 1 次抓秒级失败 → 告知用户"预计 20-30 分钟"→ 每次用户回来问再查 1 次；单任务细节才用 `show_operation_job_status`。观察预算用完不等于云任务失败。

**Dashboard 登录**：账号固定 `supabase`；密码即本地请求文件 `create.password` 原文（创建路径不生成、不改动密码——受理响应的 `dashboard_credential` 同此说明）；引导用户打开该文件核对取用，登录失败先核对文件原文（大小写与易混字符），需要更换时使用 `change_supabase_application_password`（旧密码立即失效）。

## 失败处置（创建）

| 失败 | 工具行为 | 处置 |
|---|---|---|
| 请求文件不安全/别名缺失 | MCP_INVALID_ARGS（区分"别名不存在"与"注册表不可用"） | 补别名或修权限（0600）/路径；禁止用 Shell 代填秘密 |
| 结构校验不过 | MCP_INVALID_ARGS（指明具体字段） | 按指明字段修正；不删用户要求后静默重试 |
| 预览超 10 分钟/参数变 | MCP_GUARDRAIL_BLOCKED | 重新预览确认 |
| 同一意图有未完成执行 | MCP_GUARDRAIL_BLOCKED（错误信息给出既有记录、状态、job 与时间） | 用 `show_operation_job_status` 查询该 job 至终态后自动解除；无 job 或无法查询时 24 小时后自动解除；不重复提交，不删除本地执行记录，不改参数绕过 |
| 响应含 order_id（防御性：固定按需后正常不出现；如出现按订单流程处理） | status=order_created，计划记 accepted | 按场景九（orders.md）订单流程处理：核对→授权→支付→按正常节奏查任务；放弃则取消 |
| 提交中断 | submission_unknown + plan_id | `show_operation_job_status` 查任务、回查资源；禁止重放 |
| 后端明确拒绝（4xx） | MCP_INVALID_ARGS 等，报错附后端 error_code/error_msg；计划标 failed | 如实转述；修正参数后重新预览再提交（failed 不阻塞重试，与结果不明不同） |
| 写开关未开/只读拦截 | MCP_READ_ONLY | 操作员同时核对两个变量并重启 |
| 任务 failed/状态识别不了 | next_action 指向人工 | 停止当前链路，交操作方 |
| 应用完成但数据库失败 | 两个任务独立返回 | 分别核对；部分成功不自动删资源 |

## 验证方式

- `show_supabase_application` 状态 normal、无进行中操作、托管实例正常（操作表第 10 步）；
- 开通公网后访问地址探活可达、`api_external_url` 已同步（场景四）；
- 接入信息卡交付完整（场景七）。
