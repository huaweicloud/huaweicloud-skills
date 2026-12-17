# 验证方法（verification-method.md）

> 何时读：技能/MCP 服务器安装后首次验证；任何写操作完成后的复核；技能发版前的验收。

## 1. 概述

本技能是 **MCP 型技能**（工具经 MCP 协议调用，不走 `hcloud` 命令行），验证体系为三级：**连接验证 → 功能验证 → 验收五连验**。安装与注册细节见 [MCP 服务器安装指南](mcp-installation-guide.md)。

## 2. 第一级：连接验证

| # | 检查 | 命令/操作 | 成功标准 |
|---|---|---|---|
| V1.1 | uv 安装成功 | `uv tool install mcp-huaweicloud-rds-supabase-mgr` | PyPI 解析安装成功，`uv tool list` 含该工具 |
| V1.2 | MCP 服务器可启动 | `mcp-huaweicloud-rds-supabase-mgr --help`；或 `uvx --from mcp-huaweicloud-rds-supabase-mgr python -m mcp_huaweicloud_rds_supabase_mgr.diagnostics offline` | 帮助信息正常输出 / 不触网自检通过 |
| V1.3 | 宿主注册生效 | 宿主内 `tools/list` | 返回 58 工具（数量以运行时返回为准） |
| V1.4 | 能力与区域正确 | 宿主内调 `get_supabase_capabilities` | 返回能力边界；`active_region` 与预期局点一致 |
| V1.5 | 云端连通 | 宿主内调 `list_supabase_applications`（limit=1） | 返回真实数据——凭据、端点与项目全通 |

## 3. 第二级：功能验证（只读核对 → 两段式写通路）

只读核对：`list_supabase_applications` 返回应用列表且与控制台数量/状态一致；`show_supabase_application` 关键字段（状态/托管实例/网络/存储组件）与控制台一致。

两段式写通路（任选一个低风险写操作走全链）：

| # | 检查 | 成功标准 |
|---|---|---|
| V2.1 | `confirm=false` 预览 | `confirmation_required` + 脱敏参数 + `plan_id` + `expires_at`；云端资源无变化 |
| V2.2 | 同参 `confirm=true` + plan_id 提交 | 受理成功，返回 job_id / 工作流标识 |
| V2.3 | 任务跟踪至终态 | `show_operation_job_status` 轮询至终态；或 `wait_operation_job_complete` 有界等待——单次等待预算须小于宿主工具调用超时（例如 interval 5s、attempts 6，约 30s），超时后再查；创建类任务用 `show_supabase_creation_progress` 轮询至终态（预计 20-30 分钟）；单次硬界限：interval 1-30s / attempts 1-30 / attempts × interval ≤ 30s（超出由工具本地拒绝，分多次调用即可） |
| V2.4 | 复核资源 | 只读工具回查目标，变更已生效 |
| V2.5 | 重放已消费 plan_id | `MCP_GUARDRAIL_BLOCKED (already used)` —— 防重放生效 |
| V2.6 | 同一意图未完结重复提交 | `MCP_GUARDRAIL_BLOCKED (Equivalent intent has an unresolved execution)` —— 错误信息给出既有记录、状态、job 与时间：用 `show_operation_job_status` 查询该 job 至终态后自动解除；无 job 或无法查询时 24 小时后自动解除；已受理（accepted）记录不再长期拦截；不重复提交，不删除本地执行记录，不改参数绕过 |

## 4. 第三级：验收五连验（发版/合入前）

| 规范五连验 | 本技能落地 |
|---|---|
| 命令格式验证 | 58 工具 `动词_对象` 命名、逐一带 `@guard(risk=...)` 声明（对 MCP 型技能替代 hcloud 命令格式检查） |
| 参数格式验证 | 写工具统一 `confirm: bool` + `plan_id` 契约；秘密一律 `request_ref` / `delivery_ref` 别名，明文不入参 |
| 输出格式验证 | 统一 JSON 信封（confirmation_required / submitted / 错误信封含 hint + request_id） |
| 错误处理验证 | `MCP_PERMISSION_DENIED` / `MCP_NOT_FOUND` / `MCP_READ_ONLY` / `MCP_CLI_MISSING` / `TIMEOUT` / `BLOCKED` / `ERROR` 均有明确信封与 hint |
| 安全验证 | grep 无 AK/SK 硬编码；审计 JSONL 中 params 字段脱敏；plan_id 单次消费（重放/嫁接/过期均 blocked） |

## 5. 测试矩阵引用

完整用例（单轮 K01-K38 + 多轮 E01-E16）见 [验收用例](acceptance-cases.md)。

## 6. ✅/❌ 正误对比

- ✅ 写操作验证走「预览 → 确认 → 提交 → 轮询 → 复核」全链，任何一环失败即记录
- ❌ 只调一次 `confirm=true` 就认为通过（跳过预览与复核，无法发现防重放/状态机缺陷）
- ❌ 在对话/报告中回显密码或 AK/SK 做「验证」（安全验证的要点恰恰是证明它们**不出现**）
