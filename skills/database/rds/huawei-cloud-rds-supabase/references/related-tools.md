# Tool Reference

> When to read: deciding which tool serves a task, checking which channel a tool requires, or interpreting a tool error envelope. This file is the authoritative tool list for the skill package (the package does not bundle the server source).

## 1. Channel matrix

| Channel | Condition | Tools covered |
|---|---|---|
| RPC channel (`execute_sql` function) | `HUAWEICLOUD_MCP_RDS_SUPABASE_SERVICE_ROLE_KEY` | All SQL-class tools and the storage / publication catalog reads (**the only SQL channel**) |
| auth admin API | `HUAWEICLOUD_MCP_RDS_SUPABASE_SERVICE_ROLE_KEY` | The five auth-user tools |
| Local tools | no service key | `get_project_url` and other local tools; SQL-class tools return `MCP_CONFIG_ERROR` |

## 2. Tool groups

| Group | Tools |
|---|---|
| **SQL execution** | `execute_sql(sql, read_only)` — executes arbitrary SQL; init.sql migration batches run as one transaction with automatic rollback on failure; cleanup scripts run through the same channel |
| Schema inspection | list_tables / list_table_columns / list_indexes / list_constraints / list_foreign_keys / list_triggers / list_database_functions / get_function_definition / get_trigger_definition / get_rls_status / list_rls_policies |
| Security checks | get_advisors / get_rls_status |
| Runtime | get_database_connections / get_database_stats / explain_query / list_extensions / list_available_extensions |
| Users | list_auth_users / get_auth_user / delete_auth_user / create_auth_user / update_auth_user |
| Others | list_realtime_publications / get_storage_config / update_storage_config / rebuild_hooks / get_project_url / list_cron_jobs / get_cron_job_history / list_vector_indexes / get_index_stats / get_vector_index_stats |
| Storage catalogs | list_storage_buckets / list_storage_objects — read the Storage API's own `storage.buckets` / `storage.objects` catalogs through the SQL RPC channel; buckets wired from external OBS storage are managed by the management-plane MCP and do not appear here |

## 3. Unified error format

Tool-layer errors use `{"error": {code, message, hint}}`; argument schema validation fails before the tool layer and surfaces as a plain `Error executing tool ...: 1 validation error ...` message instead (the list is not exhaustive; other runtime codes include `MCP_RPC_FORMAT_ERROR`, `MCP_VALIDATION_ERROR`, and `MCP_INVALID_ARGS`):

- `MCP_CONFIG_ERROR` — the service-role key is missing (SQL and auth channels unavailable)
- `MCP_UNSUPPORTED_OPERATION` — the requested operation is not supported through its channel (for example, updating a role through `update_auth_user`)
- `MCP_READ_ONLY` — read-only mode blocked a WRITE tool
- `MCP_GUARDRAIL_BLOCKED` — a protection list or guardrail rule blocked the call
- SQLSTATE (e.g. `42P01` / `22012`) — SQL execution error; the message is `SQL Error (<code>): <detail>`, and **a failed batch rolls back entirely**

Note: `explain_query` is READ-class, but with `analyze=true` it executes the statement for real — DML in the plan modifies data, and server read-only mode does not intercept it. Treat `analyze=true` on DML as a write operation requiring per-statement human confirmation; prefer `analyze=false` for read-only investigation.
