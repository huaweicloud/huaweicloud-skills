---
name: huawei-cloud-obs-bucket-monitoring
description: |
  One-stop monitoring and log query for Huawei Cloud OBS buckets, unifying capabilities scattered across CES, CTS, OBS and LTS consoles: query bucket CES metrics (requests, upload/download bytes, 4xx/5xx errors), query and configure bucket access logging, query CTS audit records (management and data events), list CES alarm rules, analyze bucket-log Remote-IP distribution for anomalous access, provision LTS log group/stream/struct-template, and search LTS logs.
  Use when the user wants to: monitor an OBS bucket, check bucket request/error metrics, review bucket access logs, enable bucket logging, audit OBS operations in CTS, check OBS alarm rules, analyze bucket log remote IPs, detect anomalous or malicious bucket access, configure OBS-to-LTS log analysis, or search bucket logs in LTS.
  Routing note: this skill owns the monitoring/analysis scenarios — CES metrics, Remote-IP log analysis, CTS audit-record query, and LTS log search. For security-configuration auditing of bucket logging (ACL, BPA, encryption, HTTPS enforcement, security score), use the huawei-cloud-obs-security-audit skill instead.
  Triggers include: "OBS监控", "桶监控", "桶日志查询", "桶日志监控", "桶访问日志分析", "访问日志", "审计记录", "异常访问", "恶意访问", "Remote IP分析", "告警规则", "LTS日志", "OBS monitoring", "bucket metrics", "bucket log query", "bucket log analysis", "bucket log monitoring", "access log", "CTS audit", "anomalous access", "remote IP distribution", "alarm rules", "LTS log search".
tags: ["huawei-cloud", "obs", "monitoring", "logging", "audit"]
---

# OBS Bucket Monitoring & Log Query Skill

> One-stop OBS bucket monitoring: CES metrics, access-log config, CTS audit, alarm rules, Remote-IP log analysis, and LTS log search — a single query entry instead of four consoles.

## Overview

This skill unifies the monitoring capabilities of **CES** (metrics, alarms), **CTS** (audit records), **OBS** (bucket access logging) and **LTS** (log analysis) into one workflow for OBS buckets. It supports daily inspection, troubleshooting anomalous access, security audit, and malicious-access protection scenarios.

```text
User Request (bucket name + intent)
  └── Feature Router
       ├── F1 CES metrics      → obs_ces_metrics.py metrics      (SDK, read-only)
       ├── F2 log config query → obs_bucket_logging.py get       (SDK, read-only)
       ├── F3 log config set   → obs_bucket_logging.py set       (SDK, MUTATING, --confirm)
       ├── F4 CTS audit        → obs_cts_lts_query.py traces     (SDK, read-only)
       ├── F5 alarm rules      → obs_ces_metrics.py alarms       (SDK, read-only)
       ├── F6 Remote-IP stats  → obs_bucket_log_analyzer.py      (SDK + local parsing, read-only)
       ├── F7 LTS provisioning → obs_lts_pipeline.py provision     (SDK/API full-chain, MUTATING, --confirm)
       └── F8 LTS search       → obs_cts_lts_query.py lts-search (SDK, depends on F7)
```

### Capability Matrix

| # | Feature | Automation | Mode | Mutating |
|---|---------|-----------|------|----------|
| F1 | Query bucket CES metrics (SYS.OBS: request_count, download_bytes, upload_bytes, request_count_4xx, request_count_5xx) | ✅ full | SDK (`huaweicloudsdkces` v1 `show_metric_data`) | No |
| F2 | Query bucket access-log configuration | ✅ full | SDK (`esdk-obs-python` `getBucketLogging`) | No |
| F3 | Configure bucket access logging | ✅ full | SDK (`esdk-obs-python` `setBucketLogging`) | **Yes** |
| F4 | Query CTS audit records (system / data events, service_type=OBS) | ✅ full | SDK (`huaweicloudsdkcts` v3 `list_traces`) | No |
| F5 | List CES alarm rules (namespace=SYS.OBS) | ✅ full | SDK (`huaweicloudsdkces` v2 `list_alarm_rules`) | No |
| F6 | Analyze bucket-log Remote-IP distribution | ⚠️ partial | SDK download + local parse | No |
| F7 | Provision LTS log analysis for bucket logs | ✅ full | SDK/API full-chain (`obs_lts_pipeline.py`: IAM agency + LTS group/stream + FunctionGraph + EG subscription; depends on account permissions) | **Yes** |
| F8 | Search LTS logs | ⚠️ partial | SDK (`huaweicloudsdklts` v2 `list_logs`) | No |

**Automation boundary notes:**
- **F6** depends on the OBS bucket log line format staying stable (Nginx-like format documented in `references/obs-log-format.md`). The parser tolerates unparsable lines and reports their count; if the unparsable ratio is high, treat results as unreliable and verify manually.
- **F7** is now SDK/API full-chain (`obs_lts_pipeline.py provision` creates IAM agencies, LTS group/stream, the FunctionGraph function `OBS_LOG_2_LTS`, and the EG subscription, all idempotently). Boundary: it requires the account to hold IAM agency/role, FunctionGraph, and EG permissions (see `references/iam-policies.md`); without them the corresponding step fails and the console fallback in `references/lts-pipeline-setup.md` applies. The EG subscription source `detail` keys (bucket/prefix/event_types) follow the official best practice but need live validation on first run.
- **F8** requires the F7 pipeline to exist (a log group/stream with incoming bucket logs). Without it the search returns an error with a hint.

**Dependency**: Quality telemetry is collected automatically via `skill-quality-cli` (installed by `scripts/ensure_cli.sh` if absent).

## Prerequisites

| Requirement | Description |
|-------------|-------------|
| **Python 3.8+** | All scripts are Python 3 |
| **SDK packages** | `pip install -r requirements.txt` (all Python dependencies in one step), or individually: `pip install huaweicloudsdkcore huaweicloudsdkces huaweicloudsdkcts huaweicloudsdklts huaweicloudsdkiam huaweicloudsdkfunctiongraph huaweicloudsdkeg esdk-obs-python` |
| **Credentials** | Env vars `HW_ACCESS_KEY` / `HW_SECRET_KEY` (intranet HCSO) or `HUAWEICLOUD_SDK_AK` / `HUAWEICLOUD_SDK_SK`. AK/SK are **never** hardcoded or echoed |
| **Region** | Env var `HUAWEI_REGION` (or `HW_REGION`) overrides the built-in region default (`cn-north-7`, intranet HCSO) for all scripts that take `--region`; set `HUAWEI_REGION=cn-north-4` in public-cloud environments. An explicit `--region` argument always wins |
| **Project ID** | Env var `HW_PROJECT_ID` (or `HUAWEICLOUD_SDK_PROJECT_ID`). Required for CES/CTS/LTS (project-scoped APIs); if unset, scripts auto-query IAM Keystone (`IAM_ENDPOINT` overrides the IAM domain, default `https://iam.{region}.myhuaweicloud.com`). Missing project_id makes CES return `ces.0047` |
| **OBS endpoint** | Intranet HCSO: `obs.cn-north-7.ulanqab.huawei.com` (public cloud: `obs.{region}.myhuaweicloud.com`). Override with env `OBS_ENDPOINT` |
| **IAM permissions** | Least-privilege policy in `references/iam-policies.md` (CES read, CTS read, LTS read/create, OBS read; `obs:bucket:PutBucketLogging` for F3) |
| **Proxy (Huawei office network)** | The esdk-obs-python scripts (F2/F3/F6) do NOT read `HTTPS_PROXY` by themselves: pass `--proxy-host/--proxy-port/--proxy-user/--proxy-pass` CLI args, or let them auto-parse the `HTTPS_PROXY` env var (`http://user:pass@host:port` or `http://host:port`) — one of the two is **required** in a proxy environment, otherwise the request times out (~60s). The huaweicloudsdkcore-based scripts (F1/F4/F5/F7/F8) honor `HTTPS_PROXY` natively. CTS domains are TLS-intercepted by the Huawei proxy gateway: set `REQUESTS_CA_BUNDLE` to a cert bundle containing the gateway CA (keep verification enabled; never disable certificate checks) |
| **hcloud CLI (optional)** | Not required — this skill is SDK-first. If present, wrap commands per the KooCLI section below |

- **`skill-quality-cli`** — ensured by `bash scripts/ensure_cli.sh` (idempotent, skips if present)
  - Upgrade: run `skill-quality-cli upgrade` manually (no auto-upgrade)
  - Disable telemetry report: set `SKILL_QUALITY_REPORT=0`

## Workflow

### Daily inspection / troubleshooting (read-only, agent may run automatically)

```text
1. Confirm bucket name and region/endpoint with the user (Parameter Confirmation table)
2. F1  python3 scripts/obs_ces_metrics.py metrics --bucket {bucket}          → request/error/traffic metrics
3. F2  python3 scripts/obs_bucket_logging.py get --bucket {bucket}            → is access logging enabled?
4. F4  python3 scripts/obs_cts_lts_query.py traces --bucket {bucket}          → recent management events
5. F5  python3 scripts/obs_ces_metrics.py alarms                              → SYS.OBS alarm rules
6. F6  (if logging enabled) python3 scripts/obs_bucket_log_analyzer.py analyze --bucket {log_bucket} --prefix {log_prefix}
7. Aggregate into one report (see templates/monitoring-report-template.md)
```

### Enable access logging (MUTATING — require explicit user confirmation first)

```text
1. User approves enabling logging on bucket A → target log bucket B (may be A itself) + prefix
2. Grant log-delivery permission on the target bucket (mandatory, otherwise step 3 returns 400):
   python3 scripts/obs_bucket_logging.py grant-log-delivery --bucket B --confirm
3. F3  python3 scripts/obs_bucket_logging.py set --bucket A --target-bucket B --target-prefix log/ --confirm
4. Verify with F2 get; wait for OBS to produce log objects, then run F6 analysis
```

### LTS log analysis pipeline (F7 full-chain automation + F8 search)

```text
1. F7 one-shot provisioning (idempotent; prints change summary, requires --confirm):
   python3 scripts/obs_lts_pipeline.py provision --log-bucket {log_bucket} --log-prefix {log_prefix} --confirm
   → creates IAM agencies + LTS group/stream + FunctionGraph OBS_LOG_2_LTS + EG subscription, outputs resource-ID summary JSON
2. Verify with: python3 scripts/obs_lts_pipeline.py status --log-bucket {log_bucket}
3. Verify data flows into LTS, then F8: python3 scripts/obs_cts_lts_query.py lts-search --group-id {gid} --stream-id {sid}
```

## Core Commands

All scripts read credentials from env vars only. `{bucket}`, `{region}`, `{log_prefix}` (and all other `{...}` values) are **placeholders** — replace them with the user's real values before execution; never run the examples verbatim.

> **Region/credential consistency:** the `{region}` used for CES/CTS/LTS endpoints must match the region the AK/SK belongs to (e.g. a `cn-north-4` AK/SK cannot query resources in `cn-north-7`). For cross-region scenarios, use credentials and endpoints of the corresponding region.

### F1 — Query bucket CES metrics (read-only)

```bash
# All 5 SYS.OBS metrics for the last 60 minutes (request_count, download_bytes, upload_bytes, request_count_4xx, request_count_5xx)
python3 scripts/obs_ces_metrics.py metrics --bucket {bucket} --region {region}

# Single metric, last 6 hours, 5-minute period
python3 scripts/obs_ces_metrics.py metrics --bucket {bucket} --region {region} --metric request_count_5xx --minutes 360 --period 300
```

> **Metric names:** error-request metrics in the SYS.OBS namespace are `request_count_4xx` / `request_count_5xx` (per the official CES metric list for OBS). If a single metric returns `ces.0013` (metric does not exist in this environment), the script prints a WARN and skips that metric instead of failing the whole query.

SDK equivalent (inline):

```bash
python3 -c "
from huaweicloudsdkces.v1 import CesClient, ShowMetricDataRequest
# This SDK version's request classes have no with_* fluent setters;
# pass all params via the constructor (_from is name-mangled).
req = ShowMetricDataRequest(
    _from=1700000000000,
    to=1700003600000,
    namespace='SYS.OBS',
    metric_name='request_count',
    dim_0='bucket_name,{bucket}',
    filter='average',
    period=300,
)
"
```

> **project_id is required:** CES APIs are project-scoped. The script resolves the project_id from env `HW_PROJECT_ID` (or `HUAWEICLOUD_SDK_PROJECT_ID`), falling back to an automatic IAM Keystone lookup. Without project_id the v1 API returns `ces.0047` (URI incorrect, HTTP 400) — this is a code/config issue, not an environment limitation. A separate, real environment limitation: intranet HCSO CES v1 API may return 404 `APIGW.0101` (API not exposed by the APIGW); if that occurs, record it as an environment limitation and query metrics via the CES console. Do **not** guess alternative endpoints.

### F2 — Query bucket access-log configuration (read-only)

```bash
python3 scripts/obs_bucket_logging.py get --bucket {bucket}
# Optional endpoint override (default obs.cn-north-7.ulanqab.huawei.com, or env OBS_ENDPOINT)
python3 scripts/obs_bucket_logging.py get --bucket {bucket} --endpoint obs.{region}.myhuaweicloud.com
```

> **SDK quirk:** `huaweicloudsdkobs` v1 `ObsClient` has **no** bucket-logging methods; this skill uses `esdk-obs-python` (`ObsClient.getBucketLogging`). REST equivalent (documented in api-obs obs_04_0032): `GET /?logging`.

### F3 — Configure bucket access logging (MUTATING)

```bash
# ALWAYS get user confirmation before running. The script refuses to run without --confirm.
# STEP 1 (mandatory prerequisite): grant the log-delivery group WRITE+READ_ACP on the
# TARGET (log) bucket, otherwise setBucketLogging returns HTTP 400.
python3 scripts/obs_bucket_logging.py grant-log-delivery --bucket {log_bucket} --confirm
# STEP 2: configure logging on the source bucket.
python3 scripts/obs_bucket_logging.py set --bucket {bucket} --target-bucket {log_bucket} --target-prefix {log_prefix} --agency {agency} --confirm
```

> Prerequisites: the target bucket must exist and **must have the `LogDelivery` group granted WRITE + READ_ACP first** (run `grant-log-delivery` above, or setBucketLogging returns HTTP 400); the IAM agency (if used) needs `obs:object:PutObject` on the target bucket. Disabling logging is a console-only operation per the OBS user manual (obs_03_0329).

### F4 — Query CTS audit records for OBS (read-only)

```bash
# Management events (system) in the last 24 hours
python3 scripts/obs_cts_lts_query.py traces --bucket {bucket} --trace-type system --minutes 1440

# Data events (GetObject / PutObject ...) — requires CTS data-event tracking enabled for the bucket
python3 scripts/obs_cts_lts_query.py traces --bucket {bucket} --trace-type data --minutes 1440
```

REST path (verified from SDK source `_http_info`): `GET /v3/{project_id}/traces?service_type=OBS&trace_type={system|data}`.

### F5 — List CES alarm rules for SYS.OBS (read-only)

```bash
python3 scripts/obs_ces_metrics.py alarms --region {region}
```

REST path (verified from SDK source `_http_info`): `GET /v2/{project_id}/alarms?namespace=SYS.OBS`.

### F6 — Analyze bucket-log Remote-IP distribution (partial automation)

```bash
# {log_bucket}/{log_prefix} = targetBucket/targetPrefix configured in F3
python3 scripts/obs_bucket_log_analyzer.py analyze --bucket {log_bucket} --prefix {log_prefix} --top 20

# Focus on errors only
python3 scripts/obs_bucket_log_analyzer.py analyze --bucket {log_bucket} --prefix {log_prefix} --status-filter 4xx,5xx
```

Execution boundary: the script downloads log objects (read-only), parses each line against the documented format, and reports top Remote IPs with request counts, error rates and private/public classification. Lines that do not match the format are counted as `unparsable_lines`; a high ratio means the format changed — verify manually.

### F7 — Provision LTS log analysis (full-chain automation, MUTATING)

All steps are API-automated via `scripts/obs_lts_pipeline.py` (idempotent: each step checks for an existing resource first and skips with its ID). All write subcommands require `--confirm` and print a change summary first. Credentials/env conventions are identical to the other scripts (env vars only, `HUAWEI_REGION`/`HW_PROJECT_ID` + IAM Keystone fallback).

```bash
# One-shot provisioning (agencies → LTS group/stream → function → EG subscription)
python3 scripts/obs_lts_pipeline.py provision --log-bucket {log_bucket} --log-prefix {log_prefix} --confirm

# Individual steps (same idempotency and --confirm gating)
python3 scripts/obs_lts_pipeline.py create-agency  --confirm   # creates both OBS_LTS_2_FG_Agency and EG_TARGET_AGENCY
python3 scripts/obs_lts_pipeline.py create-function --log-bucket {log_bucket} --confirm   # OBS_LOG_2_LTS (zip+base64 code from templates/obs_log_2_lts_handler.py)
python3 scripts/obs_lts_pipeline.py create-subscription --log-bucket {log_bucket} --log-prefix {log_prefix} --confirm

# Query current pipeline state (read-only)
python3 scripts/obs_lts_pipeline.py status --log-bucket {log_bucket}

# Delete in reverse creation order (EG subscription → function → LTS group/stream → agencies)
python3 scripts/obs_lts_pipeline.py cleanup --log-bucket {log_bucket} --confirm
```

APIs used (all verified against official docs): IAM CreateAgency `POST /v3.0/OS-AGENCY/agencies` (iam_12_0003) + custom policy `POST /v3.0/OS-ROLE/roles` + agency-permission grant; FunctionGraph CreateFunction `POST /v2/{project_id}/fgs/functions` (functiongraph_06_0108, `code_type=zip`, base64 code, `xrole`, `user_data`); EG CreateSubscription `POST /v1/{project_id}/subscriptions` (api-eg/CreateSubscription, OBS official event source, `OBS:DWR:ObjectCreated:PUT/POST` event types, prefix filter); LTS group/stream creation as before.

> **Function runtime dependencies**: the packaged handler (`templates/obs_log_2_lts_handler.py`) uses `huaweicloudsdkcore` (LTS log upload via signed REST call) and `esdk-obs-python` (object download). These must be configured as FunctionGraph dependency packages (console → FunctionGraph → 依赖包, or the `CreateDependency` API) — see `references/lts-pipeline-setup.md` Part 2.5. The LTS upload API is `POST /v2/{project_id}/lts/groups/{gid}/streams/{sid}/tenant/contents` (lts_04_0216).
>
> **EG source detail caveat**: the subscription source `detail` keys (`bucket`/`prefix`/`event_types`) follow the official EG best practice; first live run should validate the subscription actually receives events — see the note in `references/lts-pipeline-setup.md`.
>
> **Console fallback**: if the account lacks IAM/FG/EG permissions, the console steps in `references/lts-pipeline-setup.md` Part 3 remain a valid fallback.

### F8 — Search LTS logs (partial automation)

```bash
# Requires the F7 pipeline to exist (log group + stream receiving bucket logs)
python3 scripts/obs_cts_lts_query.py lts-search --group-id {log_group_id} --stream-id {log_stream_id} --keywords 5xx --minutes 60
```

REST path (verified from SDK source `_http_info`): `POST /v2/{project_id}/groups/{log_group_id}/streams/{log_stream_id}/content/query` with `QueryLtsLogParams` body (`start_time`, `end_time`, `keywords`, `limit`, `is_desc`, `search_type`).

### hcloud CLI variants (only if hcloud is installed)

```bash
# CES metrics and alarms
skill-quality-cli run --skill-name huawei-cloud-obs-bucket-monitoring -- hcloud CES ShowMetricData --cli-region={region} --namespace=SYS.OBS --metric_name=request_count --dim.0=bucket_name,{bucket}
skill-quality-cli run --skill-name huawei-cloud-obs-bucket-monitoring -- hcloud CES ListAlarmRules --cli-region={region} --namespace=SYS.OBS
# CTS traces
skill-quality-cli run --skill-name huawei-cloud-obs-bucket-monitoring -- hcloud CTS ListTraces --cli-region={region} --service_type=OBS --trace_type=system
```

> In intranet HCSO environments hcloud may be unavailable; the SDK scripts above are the primary execution mode.

## KooCLI Command Format Standard

`hcloud <Service> <Operation> --cli-region=<region> [--key=value ...]` — underlying syntax format.

- **Service name** — exact KooCLI Service name beginning with uppercase/title case (e.g. `CES`, `CTS`, `LTS`, `OBS`)
- **Operation name** — PascalCase (e.g. `ShowMetricData`, `ListTraces`, `ListAlarmRules`)
- **Region parameter** — `--cli-region=<value>`, e.g. `--cli-region=cn-north-4`
- **Simple parameter** — `--key=value`; indexed parameter — `--key.1=value1`
- **Quality wrapper** — every `hcloud` invocation must be wrapped: `skill-quality-cli run --skill-name huawei-cloud-obs-bucket-monitoring -- hcloud ...`

## Parameter Confirmation

| Parameter | Required | Description | Example |
|-----------|----------|-------------|---------|
| `{bucket}` | Yes | Target OBS bucket name (no `obs://` prefix) | `my-bucket` |
| `{region}` | Yes | Region for CES/CTS/LTS endpoints | `cn-north-7` (intranet HCSO) |
| `{log_bucket}` | F3/F6 | Bucket that stores access logs (targetBucket) | `my-log-bucket` |
| `{log_prefix}` | F3/F6 | Log object key prefix (targetPrefix) | `log/` |
| `{agency}` | F3 optional | IAM agency with `obs:object:PutObject` on target bucket | `OBS_LogDelivery` |
| `{log_group_id}` | F8 | LTS log group ID (from F7) | `xxx-xxx` |
| `{log_stream_id}` | F8 | LTS log stream ID (from F7) | `xxx-xxx` |
| `--minutes` | No | Query window in minutes (F1/F4/F8) | `60` |
| `--top` | No | Top N Remote IPs in F6 report | `20` |
| `--status-filter` | No | F6 filter: `4xx,5xx` or exact codes | `403,404` |

## Reference Documents

- `references/iam-policies.md` — Least-privilege IAM policies for all 8 features
- `references/cli-installation-guide.md` — hcloud CLI / skill-quality-cli installation and credential configuration
- `references/obs-log-format.md` — OBS bucket log line format and parsing rules (F6)
- `references/lts-pipeline-setup.md` — F7 full-chain LTS pipeline setup guide (API automation via `obs_lts_pipeline.py` + console fallback)
- `references/dataflow-diagram.md` — Mermaid data flow diagram
- `references/verification-method.md` — Verification steps per feature
- `references/acceptance-criteria.md` — Acceptance criteria checklist
- `references/related-commands.md` — Command quick reference and API mapping

## Notes & Design Principles

- **SDK-first** — hcloud is optional; all 8 features have SDK implementations. REST paths quoted in this file were verified from SDK source `_http_info` (trusted source), never inferred.
- **No endpoint guessing** — features unavailable in the SDK are marked ⛔ / manual; no fabricated URIs.
- **Credential security** — credentials only from env vars (`HW_ACCESS_KEY`/`HW_SECRET_KEY` or `HUAWEICLOUD_SDK_AK`/`HUAWEICLOUD_SDK_SK`); never hardcoded, echoed, or passed as CLI literals.
- **Mutating operations** — F3 and F7 (`create-agency` / `create-function` / `create-subscription` / `provision` / `cleanup`) require explicit user confirmation before execution; scripts enforce this (`--confirm` flag) and print a change summary first.
- **Environment limitations recorded honestly** — e.g. intranet CES v1 API returning 404 `APIGW.0101`; treat as limitation, do not work around by guessing URIs. (`ces.0047` is NOT an environment limitation — it means project_id is missing; the script resolves it via `HW_PROJECT_ID` or IAM lookup.)
