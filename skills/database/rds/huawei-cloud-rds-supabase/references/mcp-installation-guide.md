# MCP Server Installation and Configuration

> When to read: registering the `rds-supabase` MCP server in a client (Claude Code, Cursor, or any stdio/HTTP MCP host) for the first time, or changing its runtime configuration. The skill operates the data plane of a fully-managed RDS Supabase instance through this server.

## 1. Prerequisites

| Item | Requirement |
|---|---|
| Python | 3.10+ |
| Package manager | `uv` / `uvx` on PATH |
| Instance | A running fully-managed RDS Supabase instance; the Kong gateway must be reachable |
| Keys | anon key (required); service-role key (required for SQL execution and auth user management) |
| Database access | None — the server never connects to the database directly; all SQL goes through the RPC channel on the gateway |

## 2. Run modes

The server is published on PyPI as `mcp-huaweicloud-rds-supabase`. Install and run the latest version with `uvx` — no local checkout, no version pinning:

```bash
# stdio (primary transport): fetches the latest published version and runs it
uvx mcp-huaweicloud-rds-supabase

# Streamable HTTP: listens on MCP_SERVER_HOST:MCP_SERVER_PORT (default 0.0.0.0:8000), endpoint /mcp
HUAWEICLOUD_MCP_RDS_SUPABASE_URL=http(s)://<rds_supabase_eip>:<rds_supabase_port> \
HUAWEICLOUD_MCP_RDS_SUPABASE_ANON_KEY=<anon-key> \
HUAWEICLOUD_MCP_RDS_SUPABASE_SERVICE_ROLE_KEY=<service-role-key> \
MCP_SERVER_HOST=0.0.0.0 MCP_SERVER_PORT=8000 \
uvx mcp-huaweicloud-rds-supabase -t streamable-http
```

Behind a corporate TLS-intercepting proxy, set `UV_SYSTEM_CERTS=1` so uv trusts the system certificate store.

Optional persistent installation (installs the entry point as a plain command): `uv tool install mcp-huaweicloud-rds-supabase`; re-run with `--reinstall` to update to the latest release. It makes the entry point visible across projects; when strict project-level isolation is required, use the per-project client registration (Section 3) instead.

Deprecated package warning: PyPI hosts `mcp-server-huaweicloud-rds-supabase` (up to 0.4.5) — a deprecated historical generation published before the server was renamed. Do not install it for this skill: it is unmaintained, its entry point differs, and it reads `SUPABASE_URL` / `SUPABASE_ANON_KEY` / `SUPABASE_SERVICE_ROLE_KEY` instead of the `HUAWEICLOUD_MCP_*` variables used here.

The HTTP mode has no built-in authentication. Restrict it to trusted networks and front it with a TLS-terminating gateway with client authentication before any remote exposure. For local use, stdio is the primary transport.

## 3. Client registration (stdio)

Generic format shared by mainstream clients (top-level `mcpServers`, string `command`, array `args`, object `env`):

```json
{
  "mcpServers": {
    "rds-supabase": {
      "type": "stdio",
      "command": "uvx",
      "args": ["mcp-huaweicloud-rds-supabase"],
      "env": {
        "HUAWEICLOUD_MCP_RDS_SUPABASE_URL": "http(s)://<rds_supabase_eip>:<rds_supabase_port>",
        "HUAWEICLOUD_MCP_RDS_SUPABASE_ANON_KEY": "<anon-key>",
        "HUAWEICLOUD_MCP_RDS_SUPABASE_SERVICE_ROLE_KEY": "<service-role-key>"
      }
    }
  }
}
```

The bare package name resolves to the latest published version on every start — nothing to pin, nothing to update manually.

Streamable HTTP registration (start the server first, per Section 2):

```json
{
  "mcpServers": {
    "rds-supabase": {
      "type": "http",
      "url": "http://127.0.0.1:8000/mcp"
    }
  }
}
```

Client field names differ (opencode, for example, keys each server directly under the top-level `mcp` object — its `command` is an array and its env object is named `environment`); follow the client's own configuration format. After registration, restart the client and confirm the server is connected: `get_project_url` must return the configured gateway URL, then a single `list_tables` call confirms the REST channel and keys.

## 4. Environment variables

| Variable | Required | Purpose |
|---|---|---|
| `HUAWEICLOUD_MCP_RDS_SUPABASE_URL` | ✅ | Kong gateway base URL, `http(s)://<rds_supabase_eip>:<rds_supabase_port>` |
| `HUAWEICLOUD_MCP_RDS_SUPABASE_ANON_KEY` | ✅ | anon key |
| `HUAWEICLOUD_MCP_RDS_SUPABASE_SERVICE_ROLE_KEY` | ✅ (required for SQL and user management) | Service-role key; enables the RPC SQL channel and the GoTrue admin API |
| `RDS_HUAWEICLOUD_MCP_RDS_SUPABASE_WORKSPACE_PATH` | optional | File output workspace root (default: cwd) |
| `RDS_HUAWEICLOUD_MCP_RDS_SUPABASE_TOOLS_CONFIG` | optional | `{"enabledTools": [...]}` tool whitelist |
| `HUAWEICLOUD_MCP_READ_ONLY` | optional | `true` blocks all WRITE tools |
| `HUAWEICLOUD_MCP_GUARDRAILS_CONFIG` | optional | YAML guardrail rules (block / confirm / warn) |
| `HUAWEICLOUD_MCP_PROTECTED_IDS` / `HUAWEICLOUD_MCP_PROTECTED_NAMES` / `HUAWEICLOUD_MCP_PROTECTED_TAGS` | optional | Protection lists (resource IDs / names / tags) |
| `HUAWEICLOUD_MCP_AUDIT_FILE` | optional | JSONL audit file (audit output always also goes to stderr) |
| `MCP_SERVER_HOST` / `MCP_SERVER_PORT` | optional | Streamable HTTP listen address (default `0.0.0.0:8000`, endpoint `/mcp`) |

Without `HUAWEICLOUD_MCP_RDS_SUPABASE_SERVICE_ROLE_KEY`, SQL-class tools return `MCP_CONFIG_ERROR`; see related-tools.md for the full channel matrix.

## 5. Confirm rule for execute_sql (optional guardrail)

```yaml
rules:
  - id: confirm-execute-sql
    action: confirm
    message: "Review the SQL statement before executing it."
    match:
      tools: ["execute_sql"]
```

Set this YAML as `HUAWEICLOUD_MCP_GUARDRAILS_CONFIG`; every `execute_sql` call then returns `confirmation_required` until explicitly confirmed. The tool signature is unchanged.

## 6. Credential safety

- ✅ Keys are passed only through environment variables in the client registration
- ❌ Pasting keys into chat, issues, logs, or documents
- The service-role key bypasses RLS: configure it only in trusted environments and never commit it to a repository
- Output redaction is always on and cannot be disabled: secret-like values in tool output appear as `***`
