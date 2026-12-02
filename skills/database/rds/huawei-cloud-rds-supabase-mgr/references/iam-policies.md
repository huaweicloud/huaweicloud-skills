# IAM 权限策略（iam-policies.md）

> 何时读：MCP 服务器返回 403 / MCP_PERMISSION_DENIED 权限错误时；或为运行本技能的 IAM 用户规划最小授权时。另见文末「401 与 403 辨析」。

## 1. 概述

本技能的全部 58 工具经 `mcp-huaweicloud-rds-supabase-mgr` MCP 服务器调用华为云 OpenAPI，涉及服务面：

- **RDS**（Supabase 应用子资源）：应用、规格、可托管实例、创建、启停、安全组换绑、Key、Auth
- **VPC**：安全组六工具 + 网络发现（经 KooCLI）
- **EIP**：SDK + KooCLI 双通道
- **OBS**：KooCLI obsutil
- **SCM**：SSL 证书（经 KooCLI）
- **BSS**：包周期订单
- **IAM**：项目 ID 自动发现

> **纪律**：RDS Supabase 为新服务，细粒度 Action 名以控制台「权限及授权项说明」与 API Explorer 最终核对为准，本文件不虚构 Action 名；KooCLI 通道工具的权限随 hcloud profile 凭证。

## 2. 权限建议（源自服务端 README「权限建议」）

1. **只读发现**：RDS 应用/规格/可托管实例查询 + IAM 项目查询；创建选型所需的 VPC/子网/可用区/EIP 查询经 KooCLI，权限随 profile。
2. **写操作**：只增加实际启用工具对应的 RDS 应用创建/变更权限与 VPC 安全组写权限。
3. **危险操作**（删除类、改密、Key 重置）：用单独身份或临时授权，配合 `HUAWEICLOUD_MCP_PROTECTED_*` 保护名单。
4. **凭证纪律**：不把长期管理员凭证配到 MCP 客户端；生产用临时安全凭证。

## 3. 按工具分组的权限需求

| 工具分组 | 工具（示例） | 涉及服务 | 权限要点 |
|---|---|---|---|
| 编排与发现（READ） | `plan_supabase_creation_arrangement` / `discover_supabase_create_basic_options` / `discover_db_instance_for_create` / `discover_network_for_create` / `discover_supabase_storage` / `list_supabase_flavors_with_azs` / `list_ssl_certificates` | RDS、VPC/EIP/SCM（经 KooCLI）、IAM | 只读起步：RDS 应用/规格/可托管实例查询 + IAM 项目查询；VPC/子网/可用区/EIP 查询经 KooCLI，权限随 hcloud profile |
| 创建（DANGEROUS） | `create_supabase_with_new_instance` / `create_supabase_link_exist_instance` / `create_supabase_eip` / `create_supabase_new_obs` | RDS、VPC、EIP、OBS | RDS 应用创建 + VPC 安全组写（自动建组）+ EIP 购买 + OBS 桶创建，均两段式 |
| 应用与实例生命周期 | `start/stop/restart_supabase_application` / `start/stop/restart_supabase_managed_instance` | RDS | 应用与托管实例启停/重启；状态护栏校验后受理 |
| 安全组 | `list/show/create_supabase_security_group` / `add/delete_supabase_security_group_rule` / `delete_supabase_security_group` / `change_supabase_security_group` | VPC（经 KooCLI）、RDS（换绑） | 组与规则的增删查经 KooCLI，权限随 profile；换绑 `change_supabase_security_group` 经 RDS 接口 |
| EIP | `create/bind/change/delete_supabase_eip` | EIP（SDK + KooCLI） | EIP 购买、绑定/解绑、释放；计费方式与带宽大小 user-only |
| OBS 对接与清理 | `update_supabase_storage` / `create_supabase_new_obs` / `clean_supabase_obs_ws` / `delete_supabase_obs` | OBS（KooCLI obsutil） | 桶创建、凭据对接与轮换、应用数据目录清理、桶删除 |
| SSL 证书 | `list_ssl_certificates` / `purchase_supabase_ssl_cert` / `change_supabase_ssl` | SCM（经 KooCLI）、RDS | 证书查询与购买（SCM 为账号级全局资源）；SSL 开关经 RDS |
| Auth 与 Key | `show/update_supabase_auth_config` / `update_supabase_auth_flags` / `list/reset_supabase_api_key` / `deliver_supabase_api_key` | RDS | Auth 配置变更与 Key 管理；`deliver` 只写本地受保护文件，无云写调用 |
| 订单 | `get/pay/cancel_supabase_order` | BSS | 订单查询、支付、取消；支付须用户对订单号/金额/币种的明确授权 |
| 删除与清理（DANGEROUS） | `delete_supabase_application` / `delete_supabase_managed_instance` / `show/cleanup_supabase_residuals` | RDS、VPC、EIP、OBS | 删除类与残留清理；建议单独身份或临时授权 + `HUAWEICLOUD_MCP_PROTECTED_*` 保护名单 |

## 4. 权限失败处理流程（MUST）

1. 工具返回 403 / `MCP_PERMISSION_DENIED`（权限不足）信封
2. 读取本文件，定位该工具所属分组与涉及服务
3. 向用户展示所需权限范围——Action 名以控制台「权限及授权项说明」与 API Explorer 核对为准，不虚构
4. 指导用户在 IAM 控制台创建自定义策略并授权；KooCLI 通道工具核对 hcloud profile 凭证权限（KooCLI 安装与配置见 [CLI 安装指南](cli-installation-guide.md)）
5. **暂停执行，等待用户确认权限已授予后**再重试原操作

## 5. ✅/❌ 正误对比

- ✅ 按实际启用的工具组增量授权——只读起步，写操作按需增加
- ❌ 授予 `Administrator` 或全服务通配权限——不满足最小权限要求
- ❌ 凭工具名猜 Action（如按工具名拼 `rds:supabase:create`）——必须以控制台「权限及授权项说明」与 API Explorer 为准

---

## 401 与 403 辨析（关键排障知识）

| 现象 | 403 DBS.280015 | 401 APIGW.0301 |
|---|---|---|
| 含义 | AK/SK 缺某项写权限 | **IAM 账号级限流锁定**（调用过频/失败重试触发） |
| 凭证本身 | 有效 | 有效（报错文案 "signature failed" 有误导性——不是密码错） |
| 影响范围 | 仅该 API 被拒 | **该 AK 的所有云调用全部 401**（跨进程跨工具） |
| 处置 | 走本文权限流程（补策略） | **立即停止一切云调用**（含只读——每次调用都在续锁）；静默 5 分钟后单次只读探测；仍 401 再等 5 分钟 |
| 恢复 | 用户授权后即恢复 | 静默期后自动恢复；**持续重试会一直续锁**（真实事故：一个未退出的轮询进程整夜续锁） |
| 预防 | 最小权限规划 | 轮询间隔 ≥15s；写操作串行；绝不无人值守循环重试 |

**Agent 行为红线**：收到 401 APIGW.0301 后，最危险的动作是「再试一次看看」——那正是续锁动作。正确动作是停下来报告用户：「IAM 账号级锁定，需静默数分钟恢复，期间不应有任何调用（包括我）」。
