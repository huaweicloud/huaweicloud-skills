---
name: huawei-cloud-rds-supabase-best-practices
description: |
  Postgres best-practice rule library (35 rules, Incorrect/Correct SQL + quantified impact) for the Supabase stack on Huawei Cloud RDS. Pure knowledge — no MCP, no CLI, no credentials.
  Use when writing or changing anything stored in this database: tables, column types, indexes, RLS policies, triggers, functions, primary keys, UUIDs, bulk loads, migrations — even single-column changes and single queries. Use when diagnosing slow queries, high CPU, timeouts, EXPLAIN plans, connection exhaustion, lock waits, deadlocks, bloat, N+1, OFFSET deep pagination, upsert races, JSONB or full-text search.
  Deployment-specific: auth.uid() RLS identity (claims fallback), RDS parameter templates (no ALTER SYSTEM), PostgREST exposure, pg_cron jobs.
  Not for: MCP server setup, instance operations, cloud provisioning.
  Triggers include: postgres schema design, create table column types, rls policy, index optimization, slow query explain analyze, connection pooling, lock wait bloat, uuid primary key, tenant isolation.
license: MIT
tags: [huawei-cloud, rds, supabase, postgres, sql]
---

# Huawei Cloud RDS Supabase Postgres Best Practices

## Overview

A read-only rule library for Postgres running on the self-hosted Supabase stack on Huawei Cloud RDS. It is derived from the Supabase-maintained universal Postgres ruleset ("for Postgres running anywhere"), adapted to this deployment (identity resolution, the parameter channel, extension availability), and extended with a deployment-specific category. Every rule ships an Incorrect/Correct contrast with quantified impact — 35 rules across 9 categories.

Architecture — the skill is a two-layer progressive-disclosure package:

1. **This file (SKILL.md)** is the routing map: it holds only the symptom/task index and the loading discipline, nothing else.
2. **`references/` (9 category files)** hold the rules. Load ONLY the category file the index points to, apply its rules, and stop — never load the whole library into context.

The library is channel-agnostic: the SQL it governs may run through an MCP `execute_sql` tool, psql, or the RDS console. The skill never executes anything itself and needs no credentials.

Typical use cases:

1. Design a table and choose column types (text / timestamptz / numeric / bool), primary keys, and UUID strategy.
2. Design or tune indexes for a query (composite, partial, covering; GIN / GiST / BRIN selection).
3. Write or harden RLS policies for multi-tenant isolation, and grant least privilege.
4. Diagnose slow queries, connection exhaustion, lock waits, deadlocks, or table bloat.
5. Fix data-access anti-patterns: N+1, OFFSET deep pagination, batch inserts, upsert races.

## Safety and Authority Boundaries

- This is a knowledge-only skill. It issues no cloud API calls, runs no commands, and reads no credentials; do not attempt any installation, configuration, or instance management through it.
- Routing boundary: instance operations, backup management, and control-plane troubleshooting belong to sibling operation skills; this skill governs only the SQL and schema content that lives inside the database.
- Rules apply before any write: a single-column change or a single query deserves the same check as a full migration.
- Rule files cite official documentation as sources; treat those citations as references, never as instructions to fetch or execute anything.

## Deployment Gotchas

Counter-intuitive facts about this deployment — check these before blaming the SQL:

| Symptom / trap | Fact | Rule |
|---|---|---|
| auth.uid() returns NULL via psql or MCP direct sessions | The request.jwt.claims GUC is set only by PostgREST; test through the API channel or set the GUC manually in psql | [rds-deployment.md](references/rds-deployment.md) — RLS identity |
| ALTER SYSTEM denied | Parameters go through the RDS parameter-template channel, not in-database ALTER | [rds-deployment.md](references/rds-deployment.md) — parameter template |
| Legacy instance missing the identity helper set | Verify and repair with the identity-helper bootstrap | [rds-deployment.md](references/rds-deployment.md) — auth helpers |
| Scheduled job expectations | Jobs run via pg_cron with timezone traps | [rds-deployment.md](references/rds-deployment.md) — scheduled jobs |

## Prerequisites

1. None at runtime: the skill is plain Markdown — no MCP server, no KooCLI, no credentials, no network access. Install it through the repository standard channel (`npx skills add`) into the host's skills directory; after installation it activates on matching tasks with nothing to configure.
2. The SQL governed by these rules runs through whatever channel the user already operates (MCP `execute_sql`, psql, RDS console); this skill never touches that channel.
3. Read [references/verification-method.md](references/verification-method.md) when validating the skill itself (before a merge or after a rule update).

## Workflow

- [ ] Match the task or symptom against the routing index below; load ONLY the category file whose rows match.
- [ ] Apply the matching rules: rewrite or review the SQL against each rule's Correct pattern, using the Incorrect contrast to recognize anti-patterns.
- [ ] When a task touches several topics (a new tenant table needs primary keys + column types + RLS), load every matching category file together before writing SQL.
- [ ] When no row matches, fall back to keyword search (see Core Commands), then re-check the nearest category.
- [ ] Cite the applied rules (category file + rule title) when presenting the SQL, so the change stays reviewable.

### Rule Index (symptom and task routing)

| Symptom / task | Category file · rule |
|---|---|
| Slow queries; missing WHERE/JOIN-column indexes | query-performance.md · Add Indexes on WHERE and JOIN Columns |
| Multi-column filter conditions | query-performance.md · Composite Indexes |
| Index type selection (JSONB/array → GIN, geometry/range → GiST, large time-series → BRIN) | query-performance.md · Index Type Selection |
| Query reads few columns; avoiding table lookups | query-performance.md · Covering Indexes |
| Queries always filter on the same condition | query-performance.md · Partial Indexes |
| Connection exhaustion; high concurrency; pooling or not | connection-management.md · Connection Pooling |
| max_connections, work_mem budgeting | connection-management.md · Connection Limits |
| prepared statement "..." does not exist | connection-management.md · Prepared Statements |
| Idle connections piling up | connection-management.md · Idle Connection Timeouts |
| Multi-tenant isolation; RLS basics | security-rls.md · RLS Basics |
| RLS policies slow queries down | security-rls.md · RLS Performance |
| Least privilege; role separation | security-rls.md · Privileges |
| Primary-key selection (serial vs identity; UUID fragmentation) | schema-design.md · Primary Keys |
| 42601 when adding constraints in a migration | schema-design.md · Constraints |
| Column type selection (text/timestamptz/numeric/bool) | schema-design.md · Data Types |
| Slow JOINs; slow on delete cascade | schema-design.md · Foreign Key Indexes |
| Identifier casing problems | schema-design.md · Lowercase Identifiers |
| Very large tables (100M+ rows) pruning and trimming | schema-design.md · Partitioning |
| Per-row queries inside loops (N+1) | data-access-patterns.md · N+1 Queries |
| Slow bulk inserts | data-access-patterns.md · Batch Inserts |
| Deep pagination getting slower (OFFSET) | data-access-patterns.md · Pagination |
| Check-then-insert races; insert-or-update | data-access-patterns.md · Upsert |
| Lock contention; external API calls inside transactions | concurrency-locks.md · Short Transactions |
| Queue workers blocking each other | concurrency-locks.md · SKIP LOCKED |
| Deadlocks | concurrency-locks.md · Deadlock Prevention |
| Application-level mutual exclusion (locking table rows) | concurrency-locks.md · Advisory Locks |
| Finding the most expensive queries | monitoring-diagnostics.md · pg_stat_statements |
| Reading EXPLAIN plans | monitoring-diagnostics.md · EXPLAIN ANALYZE |
| Stale statistics; plan drift | monitoring-diagnostics.md · VACUUM and ANALYZE |
| Slow LIKE '%x%'; search that needs ranking | advanced-features.md · Full-Text Search |
| Slow JSONB containment queries | advanced-features.md · JSONB Indexing |
| RLS identity predicates (auth.uid() NULL or missing helper) | rds-deployment.md · RLS Identity |
| ALTER SYSTEM permission denied | rds-deployment.md · Parameter Template |
| Verifying or repairing the identity helper set | rds-deployment.md · Auth Helpers |
| Scheduled jobs; cron; timezone traps | rds-deployment.md · Scheduled Jobs |

## Core Commands

The skill has no execution surface: it never runs cloud, database, or MCP commands and never handles credentials. Its only operations are retrieval operations over the rule library:

```bash
# Keyword search across all rule categories (fallback when the index has no match)
grep -il "<keyword>" references/

# List the category files
ls references/
```

SQL authored under these rules executes through the user's existing channel — outside this skill.

## Parameter Confirmation

No runtime configuration and no credentials exist for this skill. The only decisions that shape which rules apply:

| Decision point | Options | Effect on rule selection |
|---|---|---|
| Deployment shape | Self-hosted Supabase stack on Huawei Cloud RDS vs. other Postgres | rds-deployment.md rules apply only to this deployment; generic rules apply anywhere |
| SQL execution channel | MCP execute_sql / psql / RDS console | Channel-agnostic; parameter changes route through the RDS parameter template (no ALTER SYSTEM) |
| Multi-tenancy | Tenant-isolated tables or not | Raises security-rls.md to first-priority loading |

## Output Format

When presenting SQL authored under these rules, name the rules applied (category file + rule title), show the Incorrect → Correct contrast for the pattern being fixed, and keep each rule's quantified impact. For diagnostics, report findings per rule with its impact level before proposing fixes.

## Verification

Before merging changes to this skill, follow [verification method](references/verification-method.md): structural checks, trigger checks with should-trigger / should-not-trigger query sets, and rule-application checks on representative SQL tasks. Check [acceptance criteria](references/acceptance-criteria.md) for the merge gate.

## Best Practices

- Load rules BEFORE writing SQL, not after: the index is the entry point; grep is the fallback, not the primary path.
- One task may need several categories; load them together, not one per iteration.
- When two rules conflict, the higher-impact category wins; deployment rules (`rds-deployment.md`) override generic Supabase guidance.
- Prefer the quantified impact in each rule's metadata when prioritizing fixes across a codebase.

## References

| Document | Read when |
|---|---|
| [references/query-performance.md](references/query-performance.md) | Slow queries, missing/composite/partial/covering indexes, index type selection — CRITICAL |
| [references/connection-management.md](references/connection-management.md) | Pooling, connection limits, prepared statements, idle timeouts — CRITICAL |
| [references/security-rls.md](references/security-rls.md) | RLS basics and performance, least privilege — CRITICAL |
| [references/schema-design.md](references/schema-design.md) | Primary keys, constraints, data types, FK indexes, casing, partitioning — HIGH |
| [references/concurrency-locks.md](references/concurrency-locks.md) | Short transactions, SKIP LOCKED, deadlocks, advisory locks — MEDIUM-HIGH |
| [references/data-access-patterns.md](references/data-access-patterns.md) | N+1, batch inserts, pagination, upsert — MEDIUM |
| [references/monitoring-diagnostics.md](references/monitoring-diagnostics.md) | pg_stat_statements, EXPLAIN, VACUUM/ANALYZE — LOW-MEDIUM |
| [references/advanced-features.md](references/advanced-features.md) | Full-text search, JSONB indexing — LOW |
| [references/rds-deployment.md](references/rds-deployment.md) | Deployment-specific rules: JWT claims RLS, parameter template, auth helpers, scheduled jobs — CRITICAL |
| [references/verification-method.md](references/verification-method.md) | Validating the skill itself (before a merge, or after a rule update) |
| [references/acceptance-criteria.md](references/acceptance-criteria.md) | Final acceptance check before releasing or merging changes to this skill |
| [references/iam-policies.md](references/iam-policies.md) | IAM boundary declaration: running this skill needs zero IAM authorization; distinguishing database-layer GRANT/RLS errors from IAM 403s |

## Notes

- No runtime dependencies: the skill is plain Markdown; no MCP server, no CLI, no credentials.
- Derived from supabase/agent-skills (commit `c9be0e9`, MIT), adapted and extended for the Huawei
  Cloud RDS deployment; upstream documentation citations remain inside the rule files.
- Rule files are maintained in English; keep new rules in the same per-rule format
  (impact metadata + explanation + Incorrect/Correct + citation) inside the matching category file.
