# Huawei Cloud RDS Deployment Rules

Category prefix `rds-` · impact **CRITICAL** · 4 rules.

Load this file when a task or symptom matches any rule below (see the routing index in SKILL.md). Rules appear in priority order; each keeps its impact metadata, its Incorrect/Correct contrast, and its source citation.

## Use auth.uid() for RLS Identity on PostgREST Tables

> Impact: **CRITICAL** · Working tenant isolation with the platform helper set; the claims GUC remains the underlying mechanism · Tags: rls, auth, jwt, postgrest, identity, row-level-security

The deployment ships the Supabase auth helper set — `auth.uid()` and siblings — as stable wrappers over the `request.jwt.claims` GUC that PostgREST injects. Use `auth.uid()` as the identity predicate; SQL written for the standard Supabase stack (documentation, examples, existing policies) works unchanged.

**Incorrect (unwrapped predicate, evaluated per row):**

```sql
-- auth.uid() exists, but this form re-evaluates it for every row scanned
create policy orders_policy on orders
  for select
  to authenticated
  using (user_id = auth.uid());  -- parsed per row on large tables
```

**Correct (InitPlan wrapper, evaluated once per statement):**

```sql
create policy orders_policy on orders
  for select
  to authenticated
  using ((select auth.uid()) = user_id);
```

Fallback for legacy instances where the helper set is missing (verify with `select auth.uid();`): either bootstrap it once — see the identity-helper bootstrap rule later in this file — or read the claim directly, still wrapped:

```sql
create policy orders_policy on orders
  for select
  to authenticated
  using ((select current_setting('request.jwt.claims', true)::jsonb ->> 'sub') = user_id);
```

Debugging: `auth.uid()` returns NULL when called outside PostgREST (psql, MCP `execute_sql` direct sessions) because the claims GUC is only set by the PostgREST layer. Test identity predicates through the API channel, or simulate a caller in psql with `set request.jwt.claims = '{"sub":"<uuid>"}';` before checking policies.

Reference: [Row Security Policies](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)

## Change Server Parameters via the RDS Parameter Template, Not ALTER SYSTEM

> Impact: **HIGH** · Parameter changes that actually apply; avoids permission errors and silently lost settings · Tags: rds, parameters, alter-system, tuning, huawei-cloud

On Huawei Cloud RDS the application role is not a superuser: `ALTER SYSTEM` is denied, and SUSET parameters (such as `shared_preload_libraries`) cannot be set at session level either. Server parameters are managed through the console parameter template, then applied (with a restart where the parameter requires one).

**Incorrect (fails or silently does nothing):**

```sql
-- Permission denied on RDS: the role is not a superuser
alter system set max_connections = 200;

-- SUSET parameters also fail at session level
set log_lock_waits = on;
```

**Correct (console channel, then verify from SQL):**

```text
1. Console: RDS instance > Parameters > parameter template > edit parameter
2. Apply the template (restart the instance where required — e.g.
   max_connections, shared_preload_libraries)
```

```sql
-- Verify the effective value from SQL after the change
show max_connections;
select name, setting, pending_restart from pg_settings
where name in ('max_connections', 'shared_preload_libraries');
```

Reference: [Huawei Cloud RDS Documentation](https://support.huaweicloud.com/rds/index.html)

## Verify and Repair the Identity Helper Set

> Impact: **HIGH** · auth.uid()-style helpers make standard-stack SQL patterns work unchanged; one policy-reading pattern instead of many · Tags: rls, jwt, bootstrap, identity, helper

Current platform releases ship the identity helper set (`auth.uid()` and siblings), but legacy instances — created before the helper release, or restored from dumps that skipped the auth helper SQL — may lack it. Verify first, repair only when missing: `select auth.uid();` returning `ERROR: function auth.uid() does not exist` (instead of a value or NULL) means the set is absent. Deploying minimal, equivalent helpers once makes SQL written for the standard stack work unchanged, and keeps every policy reading identity the same way.

**Incorrect (every policy re-parses the claims inline):**

```sql
-- Verbose and inconsistent; each policy must remember the full expression
create policy orders_policy on orders
  for select
  to authenticated
  using (user_id = current_setting('request.jwt.claims', true)::jsonb ->> 'sub');

create policy invoices_policy on invoices
  for select
  to authenticated
  using (user_id = current_setting('request.jwt.claims', true)::jsonb ->> 'sub');
```

**Correct (one-time repair, then one call site per policy):**

```sql
-- One-time bootstrap: minimal helper, narrow grants
create or replace function auth.uid()
returns uuid
language sql
stable
as $$
  select nullif(current_setting('request.jwt.claims', true)::jsonb ->> 'sub', '')::uuid
$$;

revoke all on function auth.uid() from public;
grant execute on function auth.uid() to anon, authenticated, service_role;

-- Policies now read like the standard Supabase patterns
create policy orders_policy on orders
  for select
  to authenticated
  using ((select auth.uid()) = user_id);
```

If the current role cannot create functions in the `auth` schema, use a dedicated schema (for example `app`) and adjust call sites accordingly. Keep the `(select ...)` InitPlan wrapper in policies — see the Optimize RLS Policies rule in `security-rls.md`.

Reference: [Row Security Policies](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)

## Schedule Background Jobs with pg_cron

> Impact: **HIGH** · Database-native scheduled jobs; avoids the timezone trap and the missing-preload startup failure · Tags: pg-cron, scheduled-jobs, scheduling, rds

Scheduled maintenance (cleanup, rollups, refreshes) runs inside the database with pg_cron. If the extension is not yet active on the instance, an administrator must enable it through the RDS parameter template (`shared_preload_libraries` plus `cron.database_name`) and restart before the extension can be created.

**Incorrect (app-process timers, or ignoring that pg_cron runs in UTC):**

```sql
-- Scheduling from the application process: jobs die on every deploy,
-- no run history, silent misses
select cron.schedule('cleanup', '0 3 * * *', 'delete from sessions where expires_at < now()');
-- pg_cron evaluates schedules in UTC: '0 3 * * *' fires at 03:00 UTC, not local time
```

**Correct (database-native, UTC-aware, inspectable):**

```sql
-- Precondition (administrator, once): RDS console parameter template
--   shared_preload_libraries = 'pg_cron', cron.database_name = <this database>, restart

create extension if not exists pg_cron;

-- Express the schedule in UTC and comment the intended local time
select cron.schedule('cleanup-expired-sessions', '0 19 * * *',  -- 03:00 UTC+8
  'delete from public.sessions where expires_at < now()');

-- Inspect runs and manage jobs
select jobid, schedule, command from cron.job;
select * from cron.job_run_details order by start_time desc limit 10;
select cron.unschedule('cleanup-expired-sessions');
```

Reference: [pg_cron](https://github.com/citusdata/pg_cron)
