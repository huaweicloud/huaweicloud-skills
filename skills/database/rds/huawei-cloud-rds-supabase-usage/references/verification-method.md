# 验证方法（verification-method.md）

> 何时读：任何修复或变更之后的验证环节；确认"改后必验证"的执行方式，以及提交前的最终确认。

## 验证通道

| 通道 | 用途 |
|---|---|
| MCP `execute_sql`（只读查询） | 查询实际状态：数据行、`pg_default_acl`、`select version()`、`pg_extension` |
| 结构查询工具 | `list_tables`、`list_table_columns`、`list_indexes`、`list_constraints`、`get_function_definition` |
| RLS 检查 | `get_rls_status`、`list_rls_policies` |
| 顾问检查 | `get_advisors`（type=security 与 type=performance） |
| 连通性 | 网关探测，见 [mcp-installation-guide.md](mcp-installation-guide.md) 连接排查一节 |

## 确认规则

1. 以查询到的实际状态为准，不依赖执行记录。执行成功不代表最终状态符合预期，必须再次查询确认。
2. 未经验证的修复视为未完成：修复后必须查询确认，方可报告完成。
3. 执行 GRANT 或暴露变更后，执行 `notify pgrst, 'reload schema'`，再查询确认 PostgREST 已感知变更（表可见、行集正确）。
4. 提交前最终确认：`get_advisors`（security 与 performance）问题清零；如存在未清零项，逐条说明原因。

## 典型验证语句

```sql
-- 版本实测
select version();

-- 默认权限检查（确认新表是否自动暴露）
select * from pg_default_acl;

-- 变更后通过 MCP 结构查询工具核对表结构与策略的实际生效状态
```
