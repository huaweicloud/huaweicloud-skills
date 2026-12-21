# Verification Method

Per-feature verification steps. All read-only checks can be run automatically;
mutating checks (F3) require explicit user confirmation first.

## F1 — CES metrics

```bash
python3 scripts/obs_ces_metrics.py metrics --bucket {bucket} --region {region}
```

- **PASS**: JSON output with `datapoints` for the 5 SYS.OBS metrics.
- **Error `ces.0047` (URI incorrect, HTTP 400)**: the request lacks a project_id
  (CES APIs are project-scoped). Fix by setting env `HW_PROJECT_ID` — the script
  also auto-queries IAM Keystone when it is unset. This is a code/config issue,
  not an environment limitation.
- **Environment limitation**: error 404 `APIGW.0101` — intranet HCSO CES does
  not expose the standard v1 metric-data API via the APIGW. Record as limitation;
  verify metrics via CES console instead. Do not guess alternative endpoints.

## F2 — Bucket logging config query

```bash
python3 scripts/obs_bucket_logging.py get --bucket {bucket}
```

- **PASS**: JSON with `logging_enabled` true/false and target bucket/prefix.
- A bucket with logging disabled returns `logging_enabled: false` — that is a
  valid PASS (the query succeeded), not an error.

## F3 — Configure bucket logging (MUTATING)

```bash
# 1. without --confirm the script MUST refuse (exit 3) — verify this guard first
python3 scripts/obs_bucket_logging.py set --bucket {bucket} --target-bucket {log_bucket} --target-prefix log/
# expect: [DENIED] ... MUTATING operation

# 2. with user approval:
python3 scripts/obs_bucket_logging.py set --bucket {bucket} --target-bucket {log_bucket} --target-prefix log/ --confirm
# 3. verify with F2 get: logging_enabled must now be true
```

## F4 — CTS traces

```bash
python3 scripts/obs_cts_lts_query.py traces --bucket {bucket} --trace-type system --minutes 1440
python3 scripts/obs_cts_lts_query.py traces --bucket {bucket} --trace-type data --minutes 1440
```

- **PASS**: JSON `traces` array (may be empty if no recent operations — still a PASS).
- Data events require CTS data-event tracking enabled for the bucket; an empty
  result with `trace_type=data` usually means tracking is off (record, don't fail).

## F5 — Alarm rules

```bash
python3 scripts/obs_ces_metrics.py alarms --region {region}
```

- **PASS**: JSON `sys_obs_alarm_rules` array (empty array = no SYS.OBS alarms configured).

## F6 — Remote-IP analysis

```bash
python3 scripts/obs_bucket_log_analyzer.py analyze --bucket {log_bucket} --prefix {log_prefix} --top 20
```

- **PASS**: report with `records > 0` and `top_remote_ips`.
- No log objects yet → report notes "no log objects found" (valid when logging
  was just enabled; logs arrive with minutes-level latency).
- High `unparsable_lines` ratio (>20% of records) → format drift; verify
  manually against a raw log object.

## F7 — LTS provisioning

- SDK part: create group/stream/template via the snippets in
  `lts-pipeline-setup.md`; PASS = API returns IDs without error.
- Manual part: user confirms EG subscription + FunctionGraph + agencies exist.

## F8 — LTS search

```bash
python3 scripts/obs_cts_lts_query.py lts-search --group-id {gid} --stream-id {sid} --minutes 60
```

- **PASS**: JSON `logs` array.
- Error mentioning missing group/stream → F7 pipeline not ready; report the
  dependency, do not retry blindly.

## Script smoke tests (no cloud access needed)

```bash
python3 scripts/obs_ces_metrics.py --help
python3 scripts/obs_bucket_logging.py --help
python3 scripts/obs_cts_lts_query.py --help
python3 scripts/obs_bucket_log_analyzer.py --help
bash -n scripts/ensure_cli.sh
```
