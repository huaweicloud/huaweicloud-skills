# 场景十：删除应用与彻底收尾

> 何时读：路由表命中"删除应用、下线应用或清理测试资源"意图时读本手册。删除后的残留盘点与一键清理见[资源清理与保留](residual-cleanup.md)。

**触发**：用户要删除应用（下线、测试资源清理）。删除类工具（`delete_supabase_application`、`delete_supabase_managed_instance`、`delete_supabase_eip`、`clean_supabase_obs_ws`、`delete_supabase_obs`）均为 DANGEROUS 级，风险以运行时声明为准（[工具全表](tool-catalog.md)）。

## 操作表

| 步骤 | 工具 | 关键参数 | 校验点 |
|---|---|---|---|
| 1. 预检 | `show_supabase_application` | application_id | 无进行中操作（**状态不限**：正常/已停止/已移除均可删除）；记录 public_ip/安全组 ID/托管实例 ID/桶名 |
| 2. 问实例去留 | — | delete_managed_instance 必选 | 不能默认：false 留实例留费；true 双删不可逆（**仅按需可级联**——包周期实例含挂载场景接入的，`true` 整体拒绝、改 false 删应用后控制台退订实例：费用中心→退订管理；计费模式无法核验同样失败关闭） |
| 3. 预览 | `delete_supabase_application` | application_id、delete_managed_instance、confirm=false | 不可逆影响与费用后果展示给用户 |
| 4. 提交跟踪 | `delete_supabase_application` → `show_operation_job_status` | confirm=true + plan_id | true 时返回 job_id + instance_job_id 双任务，分别跟踪至终态 |
| 5. 确认消失 | `list_supabase_applications` | application_id 精确查 | 应用不在列表；级联时实例确认消失（可回 `list_supabase_manageable_instances` 交叉复核） |
| 6. 残留处置 | 见下 | — | 输出残留清单与处置建议 |

预检同时问用户数据要不要导出（要则先导出再删）。

## 实例去留口径

`delete_managed_instance` 必选、不能默认：

- `false` 仅删应用——托管实例保留并**继续计费**（停止托管实例只省 VM 费用：EIP/存储/备份照常计费，且已停止实例删除后不进回收站）；
- `true` 应用与实例两笔删除同时提交（返回 `job_id` + `instance_job_id` 双任务编号，分别跟踪至终态）——实例删除不可逆，**仅按需计费可级联**。

## 四层校验（服务端自动执行，均在提交前触发、应用保持可读）

1. 实例归属；
2. 云端 `managed_instance` 现状复核；
3. 实例未被其他应用挂载；
4. **计费模式门禁**——包年/包月实例不支持 API 直删，级联与单独拆除均拦截（含挂载已有实例场景接入的包周期 PG：`true` 整体拒绝、应用未删除，改 `false` 删应用后经控制台退订实例——费用中心→退订管理）；`charge_info` 缺失、计费模式无法核验同样失败关闭。

## 残留处置通道（这些不会随应用消失）

- **EIP 释放 `delete_supabase_eip`（KooCLI EIP DeletePublicip）**——提交前实读 EIP 校验身份（可带地址交叉核对）、全量扫描应用清单拦截仍被存活应用公网地址引用者、绑定中由后端拒绝（先 `change_supabase_eip` 置 is_bind=false 解绑）、删除即停 IP 保有费。
- **应用数据目录清理 `clean_supabase_obs_ws`（KooCLI obsutil）**——删除对象是桶根目录下名称等于应用 ID 的子文件夹（`obs://<bucket>/<application_id>/`）：清空内容并删除文件夹本身，桶与其他任何目录不受影响（应用 ID 强制 in32 规范格式——in32：RDS Supabase 应用 ID 的固定结尾形态；删除前缀仅由校验后的桶名与应用 ID 构造），仍存活应用 ID 拦截（先删应用再清目录），目录不存在或为空幂等返回 already_clean。
- **OBS 桶删除 `delete_supabase_obs`（KooCLI obsutil rm）**——仍被存活应用 storage_component 引用拦截、非空拦截（先用 `clean_supabase_obs_ws` 清各应用目录，其余对象人工核对）、桶不存在幂等返回 already_absent。
- 以上三个清理工具均供业务方按需显式使用或随删除流程联动触发。
- **托管实例单独拆除 `delete_supabase_managed_instance`**（应用 ID + `managed_instance.id` 双标识，**仅按需实例可直删、包周期须控制台退订**，同样四层校验含计费模式门禁；数据不可恢复，先确认导出）。
- **安全组规则清理 `delete_supabase_security_group_rule`**（先核对组未被共用）；**整组下线 `delete_supabase_security_group`**（标签门：仅 AUTO_CREATE=true/USE_FOR=Supabase 双标签且无引用；后端拒绝在用组）——安全组工具均经本机 KooCLI 通道执行。
- **本地 Key 文件与请求文件、项目 MCP 配置**按需清理（操作方自理）。

## 失败处置（清理通道错误码）

清理类工具经 KooCLI 通道执行（EIP 释放、OBS 目录与桶删除、安全组工具），失败按错误码处置：

| 错误码 | 含义 | 处置 |
|---|---|---|
| MCP_CLI_MISSING | KooCLI 二进制缺失 | 安装 hcloud 后重试——下载、校验与安装见[CLI 安装指南](cli-installation-guide.md) |
| MCP_CLI_TIMEOUT | KooCLI 调用超时 | 核对网络与代理；写操作结果不明先回查资源状态，不盲目重复提交 |
| MCP_CLI_BLOCKED | 首次运行隐私协议未接受 | 由操作方接受隐私协议后重试（在自有终端运行 `hcloud version`，按提示输入 y 接受；见 [CLI 安装指南](cli-installation-guide.md)） |
| MCP_CLI_ERROR | 其他 KooCLI 通道错误 | 按 hint 核对 hcloud 安装与配置 |
| MCP_PROJECT_NOT_FOUND | 项目 ID 无法解析 | 子项目账号显式配置 `HUAWEICLOUD_PROJECT_ID` |

## 验证方式

- `list_supabase_applications` 无该应用；级联删除时托管实例亦消失；
- 残留清单如实交付，处置建议逐项给出（详见[资源清理与保留](residual-cleanup.md)）。
