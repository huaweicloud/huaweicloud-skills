---
name: huawei-cloud-rds-supabase-usage
description: |
  Application development and troubleshooting on the fully managed Supabase platform over Huawei Cloud RDS PostgreSQL (Kong, PostgREST, GoTrue, Storage, Realtime, pgvector). The data plane runs on the mcp_huaweicloud_rds_supabase MCP server with optional two-layer read-only controls.
  Covers supabase-js and @supabase/ssr client integration (Next.js, React, SvelteKit, etc.), authentication/session troubleshooting (login, JWT, cookies, getSession, getUser), RLS and permission errors, schema changes and init.sql deployment, slow queries, connection pools, prepared statements, Storage/Realtime failures, pgvector search, and server compute and scheduled jobs (FunctionGraph, pg_cron).
  Use when the user develops or debugs applications on this platform. Triggers include "supabase-js", "42501 permission denied", "schema cache", "RLS policy error", "PostgREST timeout", "pgvector search", "empty results", "invisible table".
  Not for: MCP server installation, cloud resource provisioning, or SQL/schema quality rule libraries.
license: MIT
tags: [huawei-cloud, rds, supabase, client, debugging]
---

# Huawei Cloud RDS Supabase Usage

## Overview

This platform is a fully managed Supabase service running on Huawei Cloud RDS PostgreSQL. Application traffic passes through the Kong gateway to PostgREST (Data API), GoTrue (authentication), Storage, and Realtime; application logic is implemented primarily in the database layer (tables, privileges, RLS policies, and functions).

This skill provides usage-layer guidance for application development and platform troubleshooting. It contains read-only knowledge only: all data-plane operations (queries, SQL execution, user management, and storage configuration) are performed through the `mcp_huaweicloud_rds_supabase` MCP server.

Development discipline applied throughout this skill:

1. Component versions are authoritative only as measured on the platform. The managed platform controls component versions, and behavior may differ from the latest public documentation. Before using a platform feature, verify the versions with MCP `execute_sql` (`select version()`, `pg_extension`).
2. Verify every change. Run a verification query after each fix; a change without verification is not complete.
3. Locate the failing layer before fixing it, and avoid retry loops. If the same method fails two or three times, stop and switch to a different approach.

Tasks outside the scope of this skill. Inform the user and direct the request to the appropriate channel instead of attempting it:

| Task | Handling |
|---|---|
| Installing and configuring the data-plane MCP server | Installation follows the server's own distribution (source repository until the PyPI package is published); this skill only invokes tools that are already registered (see [references/mcp-installation-guide.md](references/mcp-installation-guide.md)) |
| Cloud resource management (instance provisioning, EIP, SSL, security groups) | Cloud console or management-plane channel |
| SQL and schema quality rule libraries | General PostgreSQL practice and official documentation |

Typical use cases:

- Initialize supabase-js / @supabase/ssr clients and query data in a frontend.
- Troubleshoot authentication issues: login sessions, JWT, cookies, and getSession/getUser behavior.
- Resolve REST/Data API errors such as 42501 permission denied, schema cache errors, and invisible tables.
- Diagnose performance and error conditions: slow queries, connection pools, prepared-statement conflicts.
- Adopt platform capabilities: Storage, Realtime, pgvector search, and pg_cron scheduled jobs.

Platform-specific constraints. Verify these before assuming a client-side defect:

- `auth.uid()` is available and is the preferred identity predicate in RLS policies (`user_id = auth.uid()`). For authorization claims beyond the user ID, read custom claims from the JWT directly: `request.jwt.claims -> 'app_metadata' ->> 'tenant_id'`; the platform does not ship `auth.jwt()`/`auth.role()` helpers.
- Edge Functions are not available. Server-side compute and webhook handling use Huawei Cloud FunctionGraph; in-database transformations use PostgreSQL RPC.
- `ALTER SYSTEM` is not permitted. Instance parameters (pg_stat_statements, pg_cron) are enabled through the RDS parameter template.
- `public.migrations` is managed by the release process. Never read from or write to it, and never create an imitation of `supabase_migrations`. A structured migration system will be provided in a later MCP release.
- The Storage object backend is not yet available. Bucket configuration is available through the MCP storage tools; object-level operations will be supported after the backend is connected.
- On PostgreSQL 17, create every view with `security_invoker = true`; views bypass RLS by default.
- The Kong gateway enforces a timeout of approximately 60 seconds; requests that exceed it are terminated by the gateway, not by the database.
- `execute_sql` executes an entire batch in a single transaction and rolls back automatically on failure; `CREATE DATABASE` and `ALTER SYSTEM` cannot be included in the batch.

## Safety and Authority Boundaries

This skill does not perform writes directly; all data-plane changes are executed through MCP tools. When a task involves authentication, RLS, views, storage, or user data, apply the following checklist in full.

Authentication and sessions:

- Never use `user_metadata` (`raw_user_meta_data`) for authorization decisions. Users can modify this field, and it is embedded in the JWT. Authorization data belongs in `app_metadata` (`raw_app_meta_data`).
- Deleting a user does not invalidate issued JWTs. Sign the user out or revoke the session first, using the MCP user-management tools (GoTrue admin API); for sensitive operations, also verify `auth.sessions`.
- JWT claims may be outdated until the token is refreshed.

Session troubleshooting:

- `getSession()` returns the locally cached session without a server round-trip and may be stale or expired; `getUser()` validates the JWT against the auth server. Base auth-state decisions on `getUser()` (or `getClaims()` in newer clients) and treat `getSession()` as a cache.
- With `@supabase/ssr` the session lives in httpOnly cookies and is refreshed server-side on each request; a user logged out after every page refresh usually means the session-refresh middleware is missing, mis-ordered, or not matching the route — check the middleware chain before blaming keys or RLS.
- An expired JWT produces 401 responses from the REST/Data API even though the user row still exists; verify the `exp` claim of the JWT and refresh the session instead of re-provisioning the user or loosening RLS.

API keys:

- The `service_role` key must never appear in frontend code or client environment variables. On this platform it is a static, non-expiring JWT validated by the Kong gateway; its holder bypasses all RLS. Store it only in server-side secret storage, such as the MCP server environment or FunctionGraph function environment variables. The frontend uses only the `anon` key; in Next.js, every variable prefixed with `NEXT_PUBLIC_` is exposed to the browser. A leaked `service_role` key is a severe security incident: rotate the JWT secret and synchronize all affected services.
- Two-layer read-only protection: the `read_only` parameter of `execute_sql` restricts each call to whitelisted statement types (SELECT, WITH, VALUES, TABLE, EXPLAIN); `HUAWEICLOUD_MCP_READ_ONLY` blocks all write-classified tools at the server level. The layers are alternatives, not a stack: the server classifies `execute_sql` itself as a write tool, so enabling `HUAWEICLOUD_MCP_READ_ONLY` blocks every `execute_sql` call — including calls with `read_only=true`. The switch defaults to `false` (write operations work out of the box, no reconfiguration needed); keep it `false`/unset whenever the SQL channel is needed and rely on the per-call parameter for statement-level restriction.

RLS and privileged code (general rules: PostgreSQL row-level security documentation):

- Views bypass RLS by default. On PostgreSQL 17, create every view with `security_invoker = true`.
- UPDATE depends on the SELECT policy: without a SELECT policy, an update silently affects zero rows.
- Specify policy target roles with the `TO` clause. `TO authenticated` alone verifies identity but grants no row access (BOLA/IDOR); always add an ownership predicate (`user_id = auth.uid()`; for custom authorization claims use `request.jwt.claims -> 'app_metadata' ->> '<claim>'`).
- UPDATE policies must include both `USING` and `WITH CHECK`; otherwise users can reassign rows to other users.
- `security definer` functions run with their creator's privileges and bypass RLS on the tables they access. Never use them to work around permission errors; prefer `security invoker`.
- A `security definer` function in schema `public` is callable by every role by default, because PostgreSQL grants EXECUTE on new functions to PUBLIC. If such a function is required, place it in an unexposed schema, verify the caller's identity inside the function body, revoke EXECUTE, and then run MCP `get_advisors` (type=security).

Storage:

- Bucket policies for Storage upsert must include INSERT, SELECT, and UPDATE; granting only INSERT causes object-replacement uploads to fail silently. The object backend is not yet available on this platform; bucket configuration is managed through the MCP storage tools, and this rule takes full effect once the backend is connected.

Supply chain:

- When installing supabase client packages, pin the versions, commit the lockfile, and review the dependency list.

## Prerequisites

1. Data-plane MCP server `mcp_huaweicloud_rds_supabase` (server version 0.1.0; currently installed from the source repository, PyPI publication pending), registered in the project-level MCP configuration with `HUAWEICLOUD_MCP_RDS_SUPABASE_URL` (gateway address), `HUAWEICLOUD_MCP_RDS_SUPABASE_ANON_KEY`, and `HUAWEICLOUD_MCP_RDS_SUPABASE_SERVICE_ROLE_KEY` (required for SQL execution and user management; bypasses RLS; trusted environments only). `HUAWEICLOUD_MCP_READ_ONLY` defaults to `false` — write operations and the SQL channel work out of the box. Do not set it to `true` when the SQL channel is needed: the server classifies `execute_sql` as a write tool, so the switch blocks every `execute_sql` call, including calls with `read_only=true`. Verify initial onboarding with `get_project_url` and `list_tables`, and constrain individual SQL calls with the per-call `read_only` parameter instead. For installation sources, integration steps, the two-layer read-only model, and connection troubleshooting, see [references/mcp-installation-guide.md](references/mcp-installation-guide.md).
2. Without the MCP server, the development guidance in this skill (client integration, authentication troubleshooting, documentation lookup) remains applicable. Platform queries and SQL execution require the MCP server; inform the user to register it first.
3. This skill has no KooCLI dependency: its data plane is MCP-only, and cloud resource operations belong to the management plane.
4. The data plane does not use Huawei Cloud IAM credentials; the skill authenticates with Supabase keys only. For the credential boundary and management-plane permissions, see [references/iam-policies.md](references/iam-policies.md).
5. Before implementing a platform feature, consult the documentation first; see [references/supabase-docs.md](references/supabase-docs.md) for the lookup strategy and sources.

## Workflow

- [ ] Read the documentation before implementing platform features ([references/supabase-docs.md](references/supabase-docs.md)); for version-sensitive work, verify the versions on the platform first (`select version()`, `pg_extension` through MCP `execute_sql` with `read_only=true`; this requires `HUAWEICLOUD_MCP_READ_ONLY` to be unset — the server-level switch blocks all `execute_sql` calls, including read-only ones).
- [ ] For platform errors, locate the failing layer before fixing it: database (`pg_stat_activity`), then service container logs (Kong / PostgREST / GoTrue / Realtime), then RDS console logs. If the same method fails two or three times, stop and switch approaches.
- [ ] Triage by symptom:

| Symptom | First check |
|---|---|
| PostgREST `42501` permission denied | The error message contains the exact GRANT statement to execute; apply it as indicated |
| API returns empty results although the data exists | RLS policies (`get_rls_status` and `list_rls_policies`); note that UPDATE without a SELECT policy silently affects zero rows |
| `prepared statement "..." does not exist` | Prepared statements conflict with transaction-mode pooling; use the simple query protocol or session pooling |
| New table returns 403 or is invisible | Check GRANT first (two-layer exposure), then RLS |
| Slow query or timeout | Database layer: EXPLAIN (ANALYZE, BUFFERS) via `execute_sql` — ANALYZE executes the statement, so use it only for read-only SELECT (DML in the plan modifies data); pg_stat_statements requires the RDS parameter template (`ALTER SYSTEM` is not permitted); the Kong gateway enforces a ~60 s timeout |
| Service-level error | Kong / PostgREST / GoTrue / Realtime container logs (managed-platform operations channel), then RDS console logs |

- [ ] Schema changes: manage change scripts in a Git repository and execute them only through MCP `execute_sql` (entire batch in one transaction, automatic rollback on failure; no partial application). Five steps:
  1. Pre-check: inspect the current state (existing tables, indexes, and RLS); write idempotent scripts for existing objects.
  2. Review: four mandatory checks — idempotency; line-by-line confirmation of destructive statements (DROP/TRUNCATE/ALTER); RLS enabled with real policies on every table in an exposed schema; least-privilege grants.
  3. Deploy: execute the batch as a whole; statements that cannot run in a transaction (`CREATE DATABASE`, `ALTER SYSTEM`) must be excluded.
  4. Grant and expose: after GRANT, run `notify pgrst, 'reload schema'` so that PostgREST recognizes the change.
  5. Confirm by query: rely on the queried state, not the execution log; before submission, run `get_advisors` (security and performance) and confirm that no issues remain.

  Hard restriction: this platform has no migration-history table. `public.migrations` is managed by the release process; never read from or write to it, and never imitate `supabase_migrations`.
- [ ] Server-side compute and scheduled jobs: outbound HTTP, webhooks, and security-sensitive logic that must keep secrets out of the frontend or the database use FunctionGraph; in-database transformations use PostgreSQL RPC; scheduled jobs use pg_cron (enabled through the RDS parameter template when the instance lacks it); single, low-frequency outbound HTTP requests from the database can use pg_net.
- [ ] Vector search: inspect indexes with MCP `list_vector_indexes`, `get_index_stats`, and `get_vector_index_stats`; select the index type by workload — HNSW for large-scale exact nearest-neighbor retrieval (fast queries, slow builds), IVF for large tables or memory-constrained deployments (fast builds, slightly lower recall), GIN for JSONB and array data.

## Core Commands

The MCP tool registry is the command surface of this skill. The runtime registry is authoritative; do not rely on memory or guess tool names or parameters.

| Group | Representative tools |
|---|---|
| SQL execution | `execute_sql` (entire batch in one transaction, automatic rollback; `read_only` whitelist) |
| Structure queries | `list_tables`, `list_table_columns`, `list_indexes`, `list_constraints`, `get_function_definition` |
| Security checks | `get_rls_status`, `list_rls_policies`, `get_advisors` |
| User management | `list_auth_users`, `get_auth_user`, `create_auth_user`, `update_auth_user`, `delete_auth_user` (GoTrue admin API) |
| Runtime diagnostics | `get_database_connections`, `explain_query` |
| Extensions | `list_extensions`, `list_available_extensions` |
| Storage and platform | `get_storage_config`, `update_storage_config` |

`execute_sql` executes an entire batch as a single transaction; the failure of any statement rolls back the entire batch. The `read_only` parameter restricts a call to the whitelist (SELECT, WITH, VALUES, TABLE, EXPLAIN). The server currently runs from the source repository; once published, the PyPI package `mcp-huaweicloud-rds-supabase` becomes the preferred installation (uvx launches it on demand and reuses an existing local environment). The authoritative tool inventory is the runtime `tools/list` registry. See [references/mcp-installation-guide.md](references/mcp-installation-guide.md).

## Parameter Confirmation

User-configurable parameters of the data-plane MCP server. Set them in the project-level MCP configuration, never in chat:

| Parameter | Required | Guidance |
|---|---|---|
| `HUAWEICLOUD_MCP_RDS_SUPABASE_URL` | Yes | Kong gateway base URL of the platform |
| `HUAWEICLOUD_MCP_RDS_SUPABASE_ANON_KEY` | Yes | Frontend (anon) key |
| `HUAWEICLOUD_MCP_RDS_SUPABASE_SERVICE_ROLE_KEY` | Yes, for SQL execution and user management | Bypasses RLS; store only in trusted server-side environments (MCP server or FunctionGraph function environment), never in frontend code |
| `HUAWEICLOUD_MCP_READ_ONLY` | No — defaults to `false` | `true` blocks all write-classified tools at the server level — including every `execute_sql` call, even with `read_only=true`; keep the default `false` so write operations work without reconfiguration |
| `read_only` (per `execute_sql` call) | Optional | Restricts the call to whitelisted statement types: SELECT, WITH, VALUES, TABLE, EXPLAIN |

Without `HUAWEICLOUD_MCP_RDS_SUPABASE_SERVICE_ROLE_KEY`, SQL-class and user-management tools return `MCP_CONFIG_ERROR`.

## Output Format

- Report verification results as before/after states obtained from actual queries (MCP `execute_sql` and structure tools), never from execution logs alone.
- Present tool results in structured tables (columns, RLS status, advisor findings); itemize every `get_advisors` security or performance issue and its resolution before declaring a change complete.
- Explicitly report any unverified item; an unverified change is not complete.

## Verification

Every fix or change must be followed by a verification query. A change is complete only when the queried state matches the intent and `get_advisors` (security and performance) reports no issues. For verification channels, commands, and the confirmation procedure, see [references/verification-method.md](references/verification-method.md).

## Best Practices

- Verify component versions on the platform before using version-sensitive features (`select version()`, `pg_extension`).
- Before a platform upgrade, review the Supabase changelog entries for OSS stack releases, in particular gateway and major PostgreSQL version changes; see [references/supabase-docs.md](references/supabase-docs.md).
- When new tables are unexpectedly exposed through the REST API, check the default privileges: `select * from pg_default_acl;` To disable automatic exposure of new tables: `alter default privileges for role postgres in schema public revoke all on tables from anon, authenticated, service_role;`
- Every table in an exposed schema (the schemas listed in the PostgREST `db-schemas` configuration, `public` by default) must have RLS enabled, with policies written for the actual access model; never copy one identity predicate across all tables.
- Pin supabase client package versions, commit the lockfile, and review dependencies.

## References

| Document | Read when |
|---|---|
| [references/mcp-installation-guide.md](references/mcp-installation-guide.md) | Registering the data-plane MCP server in a project, reviewing the two-layer read-only model, or troubleshooting MCP connections and the tool inventory |
| [references/supabase-docs.md](references/supabase-docs.md) | Looking up component behavior before implementing a platform feature, or reviewing the changelog before a platform upgrade |
| [references/iam-policies.md](references/iam-policies.md) | Answering which Huawei Cloud permissions or AK/SK this skill requires, or handling a management-plane permission error |
| [references/verification-method.md](references/verification-method.md) | Executing verification after a change: channels, commands, and the confirmation procedure |
| [references/acceptance-criteria.md](references/acceptance-criteria.md) | Final acceptance check before releasing or merging changes to this skill |

## Notes

- Known limitations: the Storage object backend is not yet available (bucket configuration only); a structured migration system will be provided in a later MCP release, and the five-step manual procedure applies until then.
- Differences from Supabase cloud: Edge Functions are not provided and the Dashboard does not apply. RLS identity helpers such as `auth.uid()` follow the standard-stack behavior, so supabase.com RLS examples apply directly; when reading its documentation, ignore only the cloud-specific and Dashboard-specific instructions.
