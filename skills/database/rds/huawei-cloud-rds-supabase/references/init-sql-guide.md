# init.sql Authoring Guide (Backend Definition Migration Script)

> When to read: writing or reviewing an init.sql migration (tables, grants, RLS policies, functions, triggers) before deploying it with `execute_sql`; also when producing the companion cleanup script.

init.sql is the backend-definition migration script (tables, grants, row-level security, functions, and other schema objects), deployed through the MCP `execute_sql` tool. The whole batch runs in a single transaction: when any statement fails, the entire batch rolls back automatically.

## 1. Idempotency (the same script runs repeatedly without errors)

| Case | Pattern |
|---|---|
| Create table | `CREATE TABLE IF NOT EXISTS public.t (...)` |
| Function / view | `CREATE OR REPLACE FUNCTION` / `CREATE OR REPLACE VIEW` |
| RLS policy | `DROP POLICY IF EXISTS <name> ON public.t;` then `CREATE POLICY <name> ...` (PostgreSQL has no `CREATE OR REPLACE POLICY`) |
| Add column | `ALTER TABLE t ADD COLUMN IF NOT EXISTS c text` |
| Index | `CREATE INDEX IF NOT EXISTS i ON t (c)` |
| Seed data | `INSERT ... ON CONFLICT (pk) DO NOTHING` |
| Grants | `GRANT` (naturally repeatable) |

## 2. One transaction per batch, automatic rollback on failure

- The whole script executes as one batch: `execute_sql("stmt1; stmt2; ...")` — if any statement fails, the entire batch rolls back automatically (verified: a batch of `CREATE; INSERT; SELECT 1/0` rolls back completely, leaving no partially applied state).
- Batching rule (very long scripts only): order batches by dependency — tables first, then indexes/constraints, then functions/triggers, then RLS policies, finally GRANT + NOTIFY; **each batch commits independently**.
- Statements that cannot run inside a transaction (including them in a batch always fails): `CREATE DATABASE`, `ALTER SYSTEM`, and other statements that operate on the database itself rather than its contents.

## 3. RLS checklist (mandatory for every externally exposed table)

```sql
ALTER TABLE public.t ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.t FORCE ROW LEVEL SECURITY;          -- recommended: the owner is also subject to policies
CREATE POLICY t_select ON public.t
    FOR SELECT TO authenticated USING (user_id = auth.uid());
```

- Identity predicates — two forms chosen by instance generation, not interchangeable styles:
    - `auth.uid()` (preferred, current-generation instances): the platform maintains this helper and keeps it tracking how JWT claims are exposed; it returns `NULL`, not an error, when no JWT is present.
    - `(select current_setting('request.jwt.claims', true)::jsonb ->> 'sub')::uuid` (fallback): core PostgreSQL, zero schema dependency — for instances without the helper (older generations, restored dumps, unverified provenance). The `true` (missing_ok) argument is mandatory.
    - Why the fallback is not deletable: helper existence is a platform-schema property, not a PostgreSQL guarantee — 2026-11-generation instances shipped without it, current generations ship with it (probed live 2026-12). PostgreSQL resolves function references when `CREATE POLICY` is validated, so on an instance without the helper the entire init.sql batch fails at DDL time and rolls back — a hard deploy failure, not a degraded predicate. Scripts that must deploy on every instance generation keep the `current_setting` form.
    - Never reference `request.jwt.claims` bare — PostgreSQL parses it as a table reference and the batch fails with SQLSTATE 42P01.
- A table with RLS enabled but no policy returns no rows (a safe default); a table without RLS enabled is visible to every role with privileges on it (advisor 0013 reports it)
- Write policies need both `USING` (visibility) and `WITH CHECK` (writability)
- Internal tables (service_role only) need not be exposed to anon/authenticated

## 4. GRANT checklist (least privilege and API exposure)

```sql
GRANT USAGE ON SCHEMA public TO anon;                  -- usually already present
GRANT SELECT ON public.t TO anon;                      -- read-only exposure
GRANT SELECT, INSERT, UPDATE ON public.t TO authenticated;
NOTIFY pgrst, 'reload schema';                         -- hot reload; the table becomes an endpoint immediately
```

- PostgREST exposes only tables with grants: `GRANT SELECT` puts `GET /rest/v1/t` online
- Revoking exposure: `REVOKE ... FROM anon; NOTIFY pgrst, 'reload schema';`

## 5. Post-deployment verification (query results are the source of truth)

```sql
-- Read back through MCP catalog tools:
--   list_tables / list_table_columns / list_constraints  → structure is in place
--   get_rls_status / list_rls_policies                  → policies are effective
--   get_advisors(type=security)                         → no new issues
-- HTTP: GET /rest/v1/t (anon key) → 200
```

Full verification steps: see verification-method.md.

## 6. Naming and organization

- Exposed tables live in `public`; internal tables live in a separate schema (e.g. `app_internal`) and receive no GRANT
- Policy naming: `<table>_<action>[_<role>]` (e.g. `posts_select_authenticated`)
- Object order inside the script: tables → constraints/indexes → functions → triggers → RLS → GRANT → NOTIFY

## 7. Cleanup script (strongly recommended to produce together with init.sql)

Whenever init.sql is finalized, **produce the companion cleanup script in the same pass** (e.g. `cleanup.sql`, stored next to init.sql as a pair) — it serves later teardown scenarios (application decommissioning, environment recycling, on-demand cleanup) and runs only when the user requests it, never automatically with a deployment.

- **Content**: tear down in reverse order of init.sql — revoke grants and remove RLS policies first, then triggers and functions, and finally the tables; use `IF EXISTS` throughout so the script itself is repeatable (Section 1 rules apply)
- **Coverage**: tables, sequences, functions, triggers, policies, and project-created roles/permissions are all cleaned up; the `public` schema platform built-ins and system schemas (such as auth and storage) are never cleanup targets — do not touch them
- **Execution**: same channel as init.sql — `execute_sql`, one batch, one transaction, automatic rollback on failure; before execution, check which target objects still exist (`list_tables`, `get_rls_status`)
- **Archive immediately**: store the script even when it will not run at deployment time, so a later teardown requires no new authoring
