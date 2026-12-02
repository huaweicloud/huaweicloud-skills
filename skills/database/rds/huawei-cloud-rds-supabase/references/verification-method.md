# Verification Method

> When to read: first verification after the MCP server is registered; re-checking after any write operation; acceptance before a skill release.

## 1. init.sql deployment verification (five steps)

1. **Precheck**: before deploying, record the current state with `list_tables` / `list_indexes` / `get_rls_status` and identify pre-existing objects
2. **Transaction rollback**: include a deliberately failing statement in a test `execute_sql` batch → after the error, verify with catalog queries that none of the batch's objects remain; a successful batch returns its result rows for row-returning statements, or a `{success, rows_affected}` envelope for DDL and non-RETURNING DML
3. **API exposure**: after `GRANT` + `NOTIFY pgrst, 'reload schema'`, `GET /rest/v1/<table>` (anon key) must return 200; ungranted tables must not appear
4. **Query confirmation**: `list_table_columns` / `list_constraints` / `list_rls_policies` match the script definition item by item; `get_rls_status` confirms RLS is enabled (add FORCE where needed)
5. **Security check**: `get_advisors(type=security)` reports no new issues (focus: 0013 RLS not enabled / 0007 policies exist but RLS not enabled / 0008 RLS enabled without policies)

## 2. Cleanup script verification (cleanup.sql, on demand)

- **Produced-alongside check**: when init.sql is finalized, cleanup.sql is produced with it (init-sql-guide.md Section 7); verify two points — its object list maps 1:1 to init.sql (nothing missing, nothing out of scope), and it tears down in reverse order with `IF EXISTS` everywhere (repeatable)
- **Execution check (teardown scenario, user-specified timing)**: before execution, verify current state with `list_tables` / `get_rls_status` → run the whole batch via `execute_sql` (one transaction, automatic rollback on failure) → `list_tables` confirms the objects are gone, `get_advisors` reports no new issues
- **Hard constraint**: clean up only project-created objects; never touch the `public` schema platform built-ins or system schemas such as auth/storage

## 3. Read-only mode verification

With `HUAWEICLOUD_MCP_READ_ONLY=true`, calling any WRITE tool returns an `MCP_READ_ONLY` error (unified error format, see related-tools.md); READ tools are unaffected.

## 4. Security policy verification

- Audit: a JSONL event for every tool call appears on stderr or in the audit file
- Confirm rules: with a confirm rule configured for `execute_sql`, the first call without confirmation returns `confirmation_required`
- Protection lists: operations on protected objects are rejected with `MCP_GUARDRAIL_BLOCKED`

## 5. Smoke test

```bash
# Preferred source (per mcp-installation-guide.md source 1); keep the command on one line so naive executors do not truncate it:
python3 scripts/smoke.py --skip-cloud -- uv --directory <rds-supabase-fullstack>/server/mcp_huaweicloud_rds_supabase run mcp-huaweicloud-rds-supabase

# Once the package is published, the shorter form works:
# python3 scripts/smoke.py --skip-cloud -- uvx mcp-huaweicloud-rds-supabase@latest
```

Covers the MCP handshake, the registered tools in the expected order, and read-only interception (execute_sql blocked with `MCP_READ_ONLY`) — no live instance needed.
