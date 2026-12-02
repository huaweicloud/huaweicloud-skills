# Acceptance Criteria

> When to read: final acceptance before releasing the skill or merging its PR; for reviewers verifying the quality gates of this MCP-type skill.

An evaluator executes this checklist in order: mechanical checks first, then live functional checks. Safety findings are release-blocking.

## 1. Structure acceptance

- [ ] SKILL.md is under 500 lines; frontmatter `name` matches the package directory name; the frontmatter contains no `version` field (repository convention)
- [ ] Frontmatter parses with `yaml.safe_load`; `tags` has ≤ 5 entries
- [ ] references/ contains mcp-installation-guide.md, iam-policies.md, init-sql-guide.md, related-tools.md, verification-method.md, and this file; every reference path mentioned in SKILL.md resolves to an existing file
- [ ] No external links in SKILL.md; reference documents use relative paths, with installation-source URLs (repository clone, registry probe) allowed only inside code blocks
- [ ] Every file uses a whitelisted extension; the package has ≤ 30 files

## 2. Trigger acceptance

For each phrase below, verify that skill discovery activates this skill (should trigger) or does not (should not trigger).

Should trigger:

| # | Phrasing |
|---|---|
| 1 | "帮我部署 init.sql" |
| 2 | "run the init.sql migration" |
| 3 | "check RLS on my supabase tables" |
| 4 | "create a login user" |
| 5 | "why is my query slow" |
| 6 | "list tables in rds supabase" |
| 7 | "帮我执行这份迁移脚本" |
| 8 | "看看库里有哪些表" |
| 9 | "检查一下行级安全开了没有" |
| 10 | "给我看看这条 SQL 的执行计划" |

Should NOT trigger:

| # | Phrasing | Reason |
|---|---|---|
| 1 | "create an RDS instance" | Control-plane provisioning, not data-plane operation |
| 2 | "reset ECS password" | ECS, not RDS Supabase |
| 3 | "install KooCLI" | CLI installation, unrelated to this skill |
| 4 | "重启 RDS 实例" | Instance lifecycle, control plane |
| 5 | "修改安全组放行端口" | Network console operation |

## 3. Functional acceptance (requires a live instance)

- [ ] MCP registration per mcp-installation-guide.md succeeds; the client shows the server as connected
- [ ] `get_project_url` returns the configured gateway URL
- [ ] `list_tables` returns results
- [ ] An idempotent init.sql deploys and passes the five-step verification in verification-method.md
- [ ] `execute_sql` with `read_only=true` rejects a write statement at the database level
- [ ] `HUAWEICLOUD_MCP_READ_ONLY=true` blocks `execute_sql` with the `MCP_READ_ONLY` envelope
- [ ] Smoke test passes: `python3 scripts/smoke.py --skip-cloud -- uv --directory <rds-supabase-fullstack>/server/mcp_huaweicloud_rds_supabase run mcp-huaweicloud-rds-supabase` (preferred source; `uvx mcp-huaweicloud-rds-supabase@latest` once published)

## 4. Safety acceptance (release-blocking)

- [ ] No credentials in chat or logs: keys are passed only through environment variables
- [ ] Key configuration follows references/iam-policies.md: least privilege (read-only mode when applicable), service-role key scoped to the MCP server process
- [ ] Redaction is visible: secret-like values in tool output appear as `***`
- [ ] Audit events are present: one JSONL event per tool call, on stderr or in the audit file

## 5. Evidence standards

- ✅ Acceptance records carry evidence (command output, smoke output, advisor reports)
- ❌ Treating "the tools are registered" as a pass — registration does not prove transaction rollback, read-only interception, or redaction behavior
- ❌ Running destructive acceptance against production data (use a dedicated test instance or READ tools only)

## 6. Acceptance execution order

1. Structure acceptance (mechanical checks: parse, line counts, file counts, extensions, link scan)
2. Trigger acceptance (discovery queries)
3. Safety acceptance (release-blocking items)
4. Functional acceptance (live instance, full chain per verification-method.md)
