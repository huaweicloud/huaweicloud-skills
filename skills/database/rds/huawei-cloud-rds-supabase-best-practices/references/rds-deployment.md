# Huawei Cloud RDS Deployment Rules

Category prefix `rds-` · impact **CRITICAL** · 4 rules.

Load this file when a task or symptom matches any rule below (see the routing index in SKILL.md). Rules appear in priority order; each keeps its impact metadata, its Incorrect/Correct contrast, and its source citation.

## Use request.jwt.claims for RLS Identity on PostgREST Tables

> Impact: **CRITICAL** · Working tenant isolation; the standard auth.uid() helper does not exist on this deployment · Tags: rls, jwt, postgrest, identity, row-level-security

The auth schema on this deployment contains the GoTrue tables but no helper functions — `auth.uid()` does not exist. PostgREST injects the verified JWT payload as the `request.jwt.claims` setting; the `sub` claim holds the calling user's UUID.

**Incorrect (helper that does not exist here):**

```sql
-- Standard-stack pattern; fails on this deployment
create policy orders_policy on orders
  for select
  to authenticated
  using (user_id = auth.uid());  -- ERROR: function auth.uid() does not exist
```

**Correct (read identity from the JWT claims PostgREST injects):**

```sql
create policy orders_policy on orders
  for select
  to authenticated
  using (user_id = current_setting('request.jwt.claims', true)::jsonb ->> 'sub');

-- Wrap in (select ...) so the claim is parsed once per statement, not per row
create policy orders_policy on orders
  for select
  to authenticated
  using ((select current_setting('request.jwt.claims', true)::jsonb ->> 'sub') = user_id);
```

Alternatively, deploy `auth.uid()`-equivalent helper functions once as a platform bootstrap, after which standard-stack SQL patterns work unchanged — see the auth-helpers bootstrap rule later in this file.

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

## Deploy Identity Helper Functions as a Platform Bootstrap

> Impact: **HIGH** · auth.uid()-style helpers make standard-stack SQL patterns work unchanged; one policy-parsing pattern instead of many · Tags: rls, jwt, bootstrap, identity, helper

The standard Supabase initialization SQL (helper functions such as `auth.uid()`) was not applied on this deployment. Deploying minimal, equivalent helpers once makes SQL written for the standard stack — documentation, examples, existing policies — work unchanged, and keeps every policy reading identity the same way.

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

**Correct (one-time bootstrap, then one call site per policy):**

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

If the current role cannot create functions in the `auth` schema, use a dedicated schema (for example `app`) and adjust call sites accordingly. Keep the `(select ...)` InitPlan wrapper in policies — see `security-rls-performance`.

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
