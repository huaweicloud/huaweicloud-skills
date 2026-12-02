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

Installation sources, in order of preference; if one is unavailable, fall back to the next:

| Preference | Source | Command |
|---|---|---|
| 1 (preferred) | Source, rds-supabase-fullstack repository | `uv --directory <rds-supabase-fullstack>/server/mcp_huaweicloud_rds_supabase run mcp-huaweicloud-rds-supabase` |
| 2 | Source, huaweicloud-mcp repository (once the server is available there) | `uv --directory <huaweicloud-mcp>/server/mcp_huaweicloud_rds_supabase run mcp-huaweicloud-rds-supabase` |
| 3 | Published package (once released) | `uvx mcp-huaweicloud-rds-supabase@latest` |

Published-package probe (optional): before choosing a source, check whether the package has been released:

```bash
# prints "published" once the package is on the registry, "not published" until then
curl -fsSI https://pypi.org/pypi/mcp-huaweicloud-rds-supabase/json >/dev/null \
  && echo published || echo not published
```

- Probe reports `published` → source 3 becomes the most convenient option (no local checkout); pin a concrete version in production
- Probe reports `not published` → install from source 1, or source 2 once the server is available there
- The probe only shows that the name exists on the registry — it does not prove the publisher. Treat source 3 as available only after this project's official release announcement: the server receives the service-role key, so never point it at an unverified package.

Deprecated package warning: PyPI hosts `mcp-server-huaweicloud-rds-supabase` (up to 0.4.5) — a deprecated historical generation published before the server was renamed. Do not install it for this skill: it is unmaintained, its entry point differs, and it reads `SUPABASE_URL` / `SUPABASE_ANON_KEY` / `SUPABASE_SERVICE_ROLE_KEY` instead of the `HUAWEICLOUD_MCP_*` variables used here.

Full commands (run from any directory; each `<repo>` is that repository's checkout root):

```bash
# Source 1 (preferred): rds-supabase-fullstack repository
git clone https://github.com/huaweicloud/rds-supabase-fullstack.git
uv --directory <rds-supabase-fullstack>/server/mcp_huaweicloud_rds_supabase run mcp-huaweicloud-rds-supabase

# Source 2: huaweicloud-mcp repository (once the server is available there)
git clone https://github.com/huaweicloud/huaweicloud-mcp.git
uv --directory <huaweicloud-mcp>/server/mcp_huaweicloud_rds_supabase run mcp-huaweicloud-rds-supabase

# Source 3: published package (once released) — no local checkout needed
uvx mcp-huaweicloud-rds-supabase@latest

# Streamable HTTP (with any source): listens on MCP_SERVER_HOST:MCP_SERVER_PORT (default 0.0.0.0:8000), endpoint /mcp
HUAWEICLOUD_MCP_RDS_SUPABASE_URL=http(s)://<rds_supabase_eip>:<rds_supabase_port> \
HUAWEICLOUD_MCP_RDS_SUPABASE_ANON_KEY=<anon-key> \
HUAWEICLOUD_MCP_RDS_SUPABASE_SERVICE_ROLE_KEY=<service-role-key> \
MCP_SERVER_HOST=0.0.0.0 MCP_SERVER_PORT=8000 \
uv --directory <repo>/server/mcp_huaweicloud_rds_supabase run mcp-huaweicloud-rds-supabase -t streamable-http
```

Optional persistent installation (installs the entry point as a plain command): `uv tool install <repo>/server/mcp_huaweicloud_rds_supabase` for local source, or `uv tool install mcp-huaweicloud-rds-supabase` once the package is published; re-run with `--reinstall` to update. It makes the entry point visible across projects; when strict project-level isolation is required, use the per-project `uv --directory` registration instead.

- ✅ Production: pin a concrete version — for the published package use `uvx mcp-huaweicloud-rds-supabase@<version>` instead of `@latest`; for source checkouts pin a commit (minimum validated upstream revision: `f93cde8d`, 35 tools — earlier revisions still probe `verify_jwt_secret` at startup)
- ❌ Relying on `@latest` or a moving branch in production (silent upgrades change tool behavior)

The HTTP mode has no built-in authentication. Restrict it to trusted networks and front it with a TLS-terminating gateway with client authentication before any remote exposure. For local use, stdio is the primary transport.

## 3. Client registration (stdio)

Default registration (source 1, rds-supabase-fullstack checkout) — generic format shared by mainstream clients (top-level `mcpServers`, string `command`, array `args`, object `env`):

```json
{
  "mcpServers": {
    "rds-supabase": {
      "type": "stdio",
      "command": "uv",
      "args": ["--directory", "<rds-supabase-fullstack>/server/mcp_huaweicloud_rds_supabase", "run", "mcp-huaweicloud-rds-supabase"],
      "env": {
        "HUAWEICLOUD_MCP_RDS_SUPABASE_URL": "http(s)://<rds_supabase_eip>:<rds_supabase_port>",
        "HUAWEICLOUD_MCP_RDS_SUPABASE_ANON_KEY": "<anon-key>",
        "HUAWEICLOUD_MCP_RDS_SUPABASE_SERVICE_ROLE_KEY": "<service-role-key>"
      }
    }
  }
}
```

`<rds-supabase-fullstack>` is the repository checkout root; for source 2 substitute the huaweicloud-mcp checkout root. Once the package is published (source 3), the registration simplifies to:

```json
"command": "uvx",
"args": ["mcp-huaweicloud-rds-supabase@latest"]
```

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

Client field names differ (for example opencode uses `mcp.servers` with an array `command` and an `environment` object); follow the client's own configuration format. After registration, restart the client and confirm the server is connected: `get_project_url` must return the configured gateway URL, then a single `list_tables` call confirms the REST channel and keys.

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
