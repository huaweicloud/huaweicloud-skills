# Credential and Key Management

> When to read: configuring credentials for the MCP server, deciding which key an operation needs, or handling a key-related error. This skill authenticates with Supabase platform keys; no Huawei Cloud IAM AK/SK is involved — the MCP server reaches the instance only through the Kong gateway.

## 1. Credential inventory

| Credential | Privilege | Required | Consumed by |
|---|---|---|---|
| anon key | Public REST access, constrained by RLS policies and grants | ✅ | Read paths reachable with the anon role |
| service-role key | Bypasses RLS; full data-plane access | For `execute_sql` and auth user tools | SQL execution, GoTrue admin API |

## 2. Least privilege

- ✅ Read-only deployment: set `HUAWEICLOUD_MCP_READ_ONLY=true` when the workload is inspection only — WRITE tools are blocked at the server level
- ✅ Scope the service-role key to the MCP server process only, via the `env` block of the client registration
- ✅ Use the anon key for any tool path that does not require the service role
- ❌ Committing keys to a repository, pasting them into chat, or reusing one instance's keys for another project

## 3. Key custody

- Configure keys out of band (environment variables in the client registration); never in conversation, issues, logs, or documents
- On rotation: update the `env` block and restart the client; tool calls fail authentication until then
- Output redaction is always on: secret-like values in tool output appear as `***` and cannot be bypassed
- Every tool call emits a JSONL audit event (stderr by default; persist it with `HUAWEICLOUD_MCP_AUDIT_FILE`)

## 4. Key-related failure modes

| Symptom | Cause and action |
|---|---|
| `MCP_CONFIG_ERROR` | service-role key not configured — SQL and auth channels are unavailable; add it to the registration `env` |
| Authentication failures on tool calls after a key change | rotated or invalid key — update the registration `env` and restart the client |
