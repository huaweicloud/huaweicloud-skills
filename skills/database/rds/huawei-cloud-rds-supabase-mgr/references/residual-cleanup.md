# 场景十一：资源清理与保留

> 何时读：路由表命中"下线清理、残留盘点或关联资源按类别清理"意图时读本手册。删除应用本体见[删除应用与彻底收尾](deletion.md)。

**触发**：用户不再需要 Supabase 完整能力（下线、彻底清理）；或应用删除后要走关联资源清理。`cleanup_supabase_residuals` 为 DANGEROUS 级、`show_supabase_residuals` 为 READ，风险以运行时声明为准（[工具全表](tool-catalog.md)）。

## 操作表

| 步骤 | 工具 | 关键参数 | 校验点 |
|---|---|---|---|
| 1. 删应用 | [删除应用与彻底收尾](deletion.md) | delete_managed_instance 必选 | 新建实例场景建议同步删实例（避免残留） |
| 2. 盘点残留 | `show_supabase_residuals` | application_id | 资源记录圈定+实时核对：EIP（自动创建建议删/复用用户决策）、桶（同）、应用数据目录（对象数+保留桶高危计费提醒）、安全组（应用组/数据库组；实例保留时数据库组不可删）；资源记录无记录如实拒绝 |
| 3a. 一键清理 | `cleanup_supabase_residuals` | 四个类别开关（必选布尔）、confirm、plan_id | 单确认单计划；逐项守卫复检；被拦项跳过并如实报告；资源记录回写；复核重跑步骤 2 |
| 3b. 分项清理 | 单项工具 | — | EIP/桶必须显式确认；保留桶必须提醒清理存储（高危持续计费）；自动创建安全组建议删 |
| 4. 复核 | `show_supabase_residuals` | application_id | 残留清单归零或如实说明被拦原因 |

## 盘点与清理纪律

- 四类清单（EIP/桶/应用数据目录/安全组）逐项带建议：自动创建的建议删除、复用的用户决策。
- **保留桶时高危提醒桶内数据持续计费、强烈建议清理应用目录**；**实例保留时数据库组不可删**。
- 一键清理：`cleanup_supabase_residuals` 四个类别开关必选布尔，单确认单计划、逐项守卫复检、被拦项跳过并说明、资源记录回写；用户拒绝则按类别逐项确认后使用单项工具（`delete_supabase_eip` / `delete_supabase_obs` / `clean_supabase_obs_ws` / `delete_supabase_security_group`）。
- 清理后重跑 `show_supabase_residuals`；被拦与失败项按 reason 处置。

## 全流程保护机制（资源记录）

创建/复用/绑定/修改每一步写入本地资源记录，清理精准圈定范围、绝不猜测；无资源记录（创建于机制启用前的资源）如实说明并转入人工核对。详细流程见服务端 README 场景八。

## 失败处置

清理类工具的 KooCLI 通道错误码（MCP_CLI_MISSING/MCP_CLI_TIMEOUT/MCP_CLI_BLOCKED/MCP_CLI_ERROR）与 MCP_PROJECT_NOT_FOUND 的处置见[删除应用与彻底收尾](deletion.md)。

## 验证方式

清理后重跑 `show_supabase_residuals`：残留清单归零，或被拦项与保留项均如实说明原因与费用后果。
