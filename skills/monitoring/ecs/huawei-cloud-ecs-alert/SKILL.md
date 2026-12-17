---
name: huawei-cloud-ecs-alert
description: |
  Batch create and manage Huawei Cloud CES (Cloud Eye Service) alarm rules for ECS instances with the
  hcloud CLI (KooCLI). Use this skill to: (1) batch create alarm rules from web/database templates or a
  custom metric/threshold, (2) bind or update SMN alarm notifications, (3) query ECS monitoring metrics
  and the alarm rule list. Read-only queries and confirmed write operations only; deleting alarm rules is
  out of scope.
  Triggers include: ECS alert, create alert, alarm rule, list alarms, CPU alert, memory alert, disk alert,
  ECS monitoring, batch create alarm rules, alarm notification, SMN subscription, 监控告警, 创建告警,
  ECS 监控, ECS 告警, 告警规则, 查询告警, 批量创建告警规则, 告警通知, 内存告警, CPU 告警, SMN 订阅.
triggers:
  - "ECS alert"
  - "create alert"
  - "alarm rule"
  - "list alarms"
  - "CPU alert"
  - "memory alert"
  - "ECS monitoring"
  - "alarm notification"
  - "SMN subscription"
  - "监控告警"
  - "创建告警"
  - "ECS 监控"
  - "告警规则"
  - "查询告警"
  - "批量创建告警规则"
  - "告警通知"
tags: [huawei-cloud, ecs, ces, alert, monitoring]
---

# Huawei Cloud ECS Alert Automation

## Overview

This skill provides batch creation and management of Huawei Cloud CES alarm rules for ECS instances,
driven by the hcloud CLI (KooCLI) v7.2.2+.

**Core Capabilities**:

- Batch create alarm rules (Web/Database templates or custom metric/threshold)
- Bind and update alarm notifications (email/SMS/WeChat delivered through SMN)
- Query ECS monitoring metrics (CPU, memory when the Agent is installed, disk, network)
- Query the alarm rule list and SMN topics/subscriptions

**Use Cases**:

- Configure monitoring alarms for a batch of newly purchased ECS instances
- Apply differentiated alarm policies per environment (dev/test/prod)
- Batch query ECS monitoring data for a time window
- Centralize alarm notification management

**Security Constraints**:

- ❌ Deleting alarm rules is prohibited (prevents accidental monitoring gaps)
- ❌ Hardcoding AK/SK is prohibited — credentials come only from `hcloud configure init`
- ❌ Accepting AK/SK typed into a conversation is prohibited

## Prohibited Operations

> **The following operations are strictly prohibited, even if requested by the user:**

| Prohibited Operation   | API/Command                                 | Reason                                                                      |
| ---------------------- | ------------------------------------------- | --------------------------------------------------------------------------- |
| Expose AK/SK           | Any command that outputs AK/SK in plaintext | Account security risk                                                       |
| Accept AK/SK from user | Receiving credentials in conversation       | Violates security best practices                                            |
| ❌ Delete alarm rule    | `DeleteAlarm` / `hcloud CES DeleteAlarm --cli-region=cn-north-4` | Irreversible; deleted alarms cannot be recovered, may cause monitoring gaps |
| ❌ Batch delete alarms  | Any batch deletion operation                | High risk; may accidentally delete critical monitoring rules                |

> **If a user requests a delete operation, must refuse and guide:**
> "Per security constraints, this skill does not support delete operations (delete alarm/batch delete). Please use the Huawei Cloud CES console or hcloud CLI manually with extreme caution."

> **If a user attempts to provide AK/SK in conversation, must refuse and guide:**
> "For account security, please do not provide Huawei Cloud access keys in the conversation. Run `hcloud configure init` on the machine that executes the commands — credentials are encrypted into `~/.hcloud/config.json` and never pass through the chat."

## Unsupported Operations

> **The following operations are NOT supported by this skill** (no script wrapper is provided). If a user requests them, state the limitation and give the alternative. Do not improvise untested commands.

| Unsupported Operation         | Corresponding API    | Alternative                                                              |
| ----------------------------- | -------------------- | ------------------------------------------------------------------------ |
| Query alarm history           | `ListAlarmHistories` | View in the CES console, or run `hcloud CES ListAlarmHistories --cli-region=cn-north-4` manually |
| Enable/disable an alarm rule  | `UpdateAlarm`        | Operate in the CES console (not wrapped by this skill)                   |
| Modify alarm threshold/metric | `UpdateAlarm`        | Recreate the rule; to change only notifications use `./scripts/update_alarm_notifications.sh` |
| Create an SMN topic           | `CreateTopic`        | Create it in the SMN console, or run `hcloud SMN CreateTopic --cli-region=cn-north-4` manually |
| Create a monitoring dashboard | `CreateOneDashboard` | Operate in the CES console                                               |
| View a single alarm detail    | `ListAlarmRules`     | Run `hcloud CES ListAlarmRules --cli-region=cn-north-4 --alarm_id=<id>` manually, or `./scripts/list_alarms.sh --name <pattern>` |

> **If a user requests one of these operations**, respond:
> "This skill does not support <operation>. Use the Huawei Cloud CES/SMN console, or the equivalent hcloud CLI command manually: <alternative>. You may also request an enhancement via the skill's issue tracker."

## Prerequisites

> **Prerequisite 1: Huawei Cloud CLI (hcloud / KooCLI) >= 7.2.2**
> Run `hcloud version` to verify the version. If it is missing or too old, follow
> [references/cli-installation-guide.md](references/cli-installation-guide.md).

```bash
hcloud version
```

> **Prerequisite 2: Credentials configured through `hcloud configure init`**
> hcloud authenticates **only** with `~/.hcloud/config.json`, which is written by `hcloud configure init`.
> Verify with `hcloud configure list` (the output masks AK/SK).

```bash
hcloud configure list
```

> **Credential setup (the one supported way):**
>
> ```bash
> hcloud configure init     # interactive: profile, AK/SK, region, project id
> ```
>
> - ✅ `hcloud configure init` — credentials are encrypted into `~/.hcloud/config.json`; this is the only credential source hcloud reads.
> - ❌ Never pass `--cli-access-key` / `--cli-secret-key` on a command line: the secret ends up in shell history and the process list.
> - ❌ Never export AK/SK environment variables — hcloud does not read `HW_ACCESS_KEY`, `HW_SECRET_KEY`, `HUAWEI_CLOUD_AK`, `HUAWEI_CLOUD_SK`, or `HUAWEI_CLOUD_SECURITY_TOKEN`; they are silently ignored.
> - ⚠️ Region only: the bundled scripts read `HW_REGION_NAME` / `HUAWEI_CLOUD_REGION` to fill `--cli-region` (default `cn-north-4`). Region is not a credential.

> **If `hcloud configure list` shows no valid configuration, stop and guide the user to run `hcloud configure init`.**

> **Prerequisite 3: `python3` and `jq`** — the scripts format output with `python3`; `jq` is convenient for filtering saved JSON.

## KooCLI Command Format Standard

All hcloud parameters use the `--param=value` form (equals sign). Space separation is rejected.

```bash
# ✅ Correct
hcloud CES ListAlarmRules --cli-region=cn-north-4 --limit=10

# ❌ Forbidden (incorrect): space-separated value — hcloud rejects it with [USE_ERROR]
hcloud CES ListAlarmRules --cli-region cn-north-4            # forbidden: space-separated

# ❌ Forbidden (incorrect): parameter name that the operation does not publish
hcloud CES ListAlarmRules --alarm-name=test                  # forbidden: unknown parameter
```

Rules this skill follows:

1. Region is always `--cli-region=<region>`. `--cli-region` is the parameter listed by
   `hcloud <Service> <Operation> --help`; `--region` is not in that list. Recent KooCLI builds happen to
   accept `--region` as an undocumented alias (it resolves to the same region, so it looks like it works),
   older or future builds reject it as an unknown parameter. The skill therefore never documents or
   generates `--region` — examples stay valid whatever the CLI build tolerates.
2. Parameter names use underscores exactly as published by the API: `--topic_urn`, `--metric_name`, `--alarm_id`, `--subscription_urns.1.subscription_urn`. Hyphenated forms (`--topic-urn`, `--user-id`) are rejected as unknown parameters.
3. Only parameters listed by `hcloud <Service> <Operation> --help` are used. For example `CES ListAlarms` has no `--offset` parameter (its `--start` is an alarm_id paging cursor, not a numeric offset), while `CES ListAlarmRules` does accept `--offset`.
4. Timestamps are integers, never ISO 8601 strings: `ShowMetricData --from/--to` take **epoch milliseconds** (13 digits), e.g. `--from=1735689600000`.
5. One hcloud command per documented example — no `| grep` / `| head` pipelines, because they hide errors and can hang on large responses. Save the JSON with `--format json > file` (script) or redirect hcloud output, then filter the file.

## Workflow

```text
1. Environment setup  → hcloud configure init (once per machine) + ./scripts/check_env.sh
2. Query resources    → ./scripts/list_ecs.sh --format ids
3. Create alarms      → ./scripts/create_alert_rules.sh --template web --ecs-ids <ids>
4. Configure notify   → ./scripts/manage_notifications.sh --action create ...
5. Verify results     → ./scripts/list_alarms.sh --name <pattern>
6. Continuous monitor → ./scripts/batch_query_metrics.sh --ecs-ids <ids> --metric cpu_util
```

> **Write operation confirmation**: Step 3 (create alarm rules), Step 4 (create/delete SMN subscriptions) and notification updates require explicit user confirmation of the operation content and target resources before execution.

## Core Commands

### Query Commands (read-only, no confirmation needed)

```bash
# List ECS instances (add --name <filter> to narrow by instance name)
./scripts/list_ecs.sh --format json

# List alarm rules (add --name <pattern> to filter by rule name)
./scripts/list_alarms.sh --format json

# List SMN topics
./scripts/list_subscriptions.sh --topics

# List SMN subscriptions
./scripts/list_subscriptions.sh --subscriptions

# Batch query monitoring metrics (period: 1h, 24h, 7d, 30d)
./scripts/batch_query_metrics.sh --ecs-ids <ids> --metric cpu_util --period 1h
```

### Create Commands (write operations, require user confirmation)

> **Placeholders are not real resources.** `ecs-001`, `<id>` and `<URN>` below are illustrative values —
> replace them with real ECS instance IDs (`./scripts/list_ecs.sh --format ids`), alarm rule IDs
> (`./scripts/list_alarms.sh --format ids`) and SMN topic URNs before running a write command.

```bash
# Batch create alarm rules (confirm target ECS and template first)
./scripts/create_alert_rules.sh --template web --ecs-ids ecs-001,ecs-002

# Create an SMN subscription (confirm endpoint and topic first)
./scripts/manage_notifications.sh --action create --protocol email --endpoint user@example.com --topic-urn <URN>
./scripts/create_email_subscription.sh --email user@example.com --topic-urn <URN>
```

### Update/Delete Commands (write operations, require user confirmation)

```bash
# Add or remove the SMN notification binding of an alarm rule
./scripts/update_alarm_notifications.sh --action add --alarm-id <id> --smn-topic-urn <URN>
./scripts/update_alarm_notifications.sh --action remove --alarm-id <id>

# Delete an SMN subscription (confirm the subscription URN first)
./scripts/manage_notifications.sh --action delete --subscription-urn <URN>
```

### Equivalent hcloud Commands (manually, when a script does not fit)

```bash
# List ECS instances
hcloud ECS ListServersDetails --cli-region=cn-north-4 --limit=100

# List alarm rules (v2 API used by the scripts; supports --offset)
hcloud CES ListAlarmRules --cli-region=cn-north-4 --limit=100 --offset=0

# List alarm rules (v1 API; --limit only — its --start is an alarm_id paging cursor)
hcloud CES ListAlarms --cli-region=cn-north-4 --limit=100

# Query metric data: from/to are epoch MILLISECONDS
hcloud CES ShowMetricData --cli-region=cn-north-4 --namespace=SYS.ECS --metric_name=cpu_util \
  --dim.0=instance_id,ecs-001 --from=1735689600000 --to=1735693200000 --period=300 --filter=average
```

## Architecture

```bash
Huawei Cloud CES Alert Management
├── CreateAlarmRules         (Batch create alarm rules, templates or custom)
├── ConfigureNotifications   (SMN subscriptions + alarm notification bindings)
├── QueryMetrics             (Batch query monitoring data across ECS)
└── ListAlarmRules           (List alarm rules and details)
```

## Scripts

This skill provides 9 Shell scripts plus one Python helper (`config.py`) used by `check_env.sh`.

| Script                          | Function                                 | hcloud Command                        |
| ------------------------------- | ---------------------------------------- | ------------------------------------- |
| `check_env.sh`                  | Verify CLI, credentials and API access   | `hcloud configure list`, `CES ListAlarms` |
| `list_ecs.sh`                   | Query ECS instance list                  | `hcloud ECS ListServersDetails --cli-region=cn-north-4` |
| `list_alarms.sh`                | Query alarm rule list                    | `hcloud CES ListAlarmRules --cli-region=cn-north-4` |
| `create_alert_rules.sh`         | Batch create alarm rules                 | `hcloud CES CreateAlarmRules --cli-region=cn-north-4` |
| `batch_query_metrics.sh`        | Batch query monitoring data              | `hcloud CES ShowMetricData --cli-region=cn-north-4` |
| `list_subscriptions.sh`         | Query SMN topics and subscriptions       | `hcloud SMN ListTopics --cli-region=cn-north-4` / `ListSubscriptions` |
| `manage_notifications.sh`       | Create / delete SMN subscriptions        | `hcloud SMN AddSubscription --cli-region=cn-north-4` / `BatchDeleteSubscriptions` |
| `create_email_subscription.sh`  | Create an email subscription             | `hcloud SMN AddSubscription --cli-region=cn-north-4` |
| `update_alarm_notifications.sh` | Update alarm notification configuration  | `hcloud CES UpdateAlarmNotifications --cli-region=cn-north-4` |
| `_env_compat.sh`                | Sourced helper: region default + hcloud error wrapper | — |

All scripts accept `--help`, reject unknown options and unexpected directory arguments with a usage
message and a non-zero exit code, and surface the hcloud error text instead of swallowing it.

## Usage Scenarios

### Scenario 1: Batch Configure Alarms for New ECS

**Background**: 10 new ECS instances need CPU/memory alarm rules and an email notification.

```bash
# Step 0: configure credentials once (interactive; writes ~/.hcloud/config.json)
hcloud configure init

# Step 1: (optional) set the region used by the scripts' --cli-region default
export HUAWEI_CLOUD_REGION=cn-north-4
./scripts/list_ecs.sh --format ids

# Step 2: batch create alarm rules
./scripts/create_alert_rules.sh --template web --ecs-ids ecs-001,ecs-002,ecs-003

# Step 3: configure notification
./scripts/manage_notifications.sh --action create --topic-urn <SMN_TOPIC_URN> --protocol email --endpoint user@example.com
```

### Scenario 2: Query Monitoring Data for Multiple ECS

**Background**: check CPU utilization of 5 ECS instances over the past hour.

```bash
./scripts/batch_query_metrics.sh \
  --ecs-ids ecs-001,ecs-002,ecs-003,ecs-004,ecs-005 \
  --metric cpu_util \
  --period 1h \
  --format table
```

To pin an explicit window with the CLI instead, pass epoch **milliseconds**
(`from` = one hour before `to`, so `--from` and `--to` straddle at least one `--period`):

```bash
hcloud CES ShowMetricData --cli-region=cn-north-4 --namespace=SYS.ECS --metric_name=cpu_util \
  --dim.0=instance_id,ecs-001 --from=1735689600000 --to=1735693200000 --period=300 --filter=average
```

## Input Parameters

- **Credentials**: only `hcloud configure init` (encrypted `~/.hcloud/config.json`). Environment variables for AK/SK are ignored by hcloud.
- **Region**: `--cli-region` on each hcloud command, or `HUAWEI_CLOUD_REGION` / `HW_REGION_NAME` for the scripts' default (default: `cn-north-4`).
- **ECS IDs**: comma-separated ECS instance IDs.
- **Alarm IDs**: comma-separated alarm rule IDs.
- **Template**: alarm template (`web` / `database`).
- **Metric**: host metrics `cpu_util`, `disk_util_inband` (namespace `SYS.ECS`); memory metric `mem_usedPercent` (namespace `AGT.ECS`, requires the Host Monitoring Agent).
- **Threshold**: alarm threshold value.
- **SMN Topic URN**: `urn:smn:<region>:<project-id>:<topic-name>`.

## Parameter Confirmation

> **All write operations (Create / Update / Delete) must show the operation content and obtain user confirmation before execution.**

| Operation Type | Script | Content to Confirm |
|----------------|--------|---------------------|
| Create | `create_alert_rules.sh` | Target ECS ID list, alarm template/metric/threshold |
| Create | `manage_notifications.sh --action create` | Subscription protocol, endpoint address, SMN topic URN |
| Create | `create_email_subscription.sh` | Email address, SMN topic URN |
| Update | `update_alarm_notifications.sh` | Alarm ID, SMN topic URN, operation type |
| Delete | `manage_notifications.sh --action delete` | Subscription URN (irreversible after deletion) |

> Query operations (`list_ecs` / `list_alarms` / `list_subscriptions` / `batch_query_metrics`) are read-only and need no confirmation.

## Output Format

- **Table**: formatted table output (default)
- **JSON**: JSON format for programmatic processing
- **IDs**: ID list only, for scripting

## Verification Method

Verify every operation with a read-back:

1. **Alarms**: `./scripts/list_alarms.sh --name <pattern>` — the new rule must appear with the expected metric and threshold.
2. **Notifications**: `./scripts/list_alarms.sh --format json` and check `notification_enabled`; `./scripts/list_subscriptions.sh --subscriptions` to confirm the subscription status is `Confirmed`.
3. **Metrics**: `./scripts/batch_query_metrics.sh --ecs-ids <ids> --metric cpu_util` — expect data points within the queried window.

See [references/verification-method.md](references/verification-method.md) for the step-by-step checks with
expected output, [references/troubleshooting.md](references/troubleshooting.md) for the failure modes of
each check, and [references/acceptance-criteria.md](references/acceptance-criteria.md) for the full
acceptance checklist.

## Best Practices

1. **Use templates for standard scenarios** — Web/Database templates cover most cases.
2. **Combine notification channels** — email + SMS for critical alarms.
3. **Set reasonable thresholds** — CPU 80%, memory 85%, disk 90% recommended.
4. **Configure credentials once** — `hcloud configure init`; never hardcode or pass AK/SK on the command line.
5. **Run `./scripts/check_env.sh` first** — it verifies CLI version, credentials, region and API reachability.

## Common Issues

### Issue 1: hcloud Command Not Found

**Solution**: Install KooCLI, see [references/cli-installation-guide.md](references/cli-installation-guide.md).

### Issue 2: 403 Forbidden

**Solution**: Check IAM permissions — `CES FullAccess`, `ECS ReadOnlyAccess`, `SMN FullAccess`. See
[references/iam-policies.md](references/iam-policies.md).

### Issue 3: Alarm Creation Fails

**Solution**: Check the metric name and threshold range. CPU/memory thresholds are percentages (0-100);
memory metrics live in `AGT.ECS` and need the Host Monitoring Agent
([references/memory-monitoring-guide.md](references/memory-monitoring-guide.md)).

### Issue 4: No Monitoring Data

**Solution**: Check the ECS status and the metric collection interval — CES data lags ~5 minutes, and an
empty window usually means `--from` / `--to` are too close together or are not epoch milliseconds.

See [references/troubleshooting.md](references/troubleshooting.md) for the full list.

## Important Notes

> **CLI Version Requirement**: hcloud (KooCLI) v7.2.2+ — older builds may not accept the v2 CES parameters used here.

> **Region Consistency**: pass the same `--cli-region` to every command (scripts default to `cn-north-4`). Cross-region reads return empty lists rather than errors.

> **Alarm Threshold Range**: CPU/memory utilization 0-100; disk usage recommended 80-95.

> **Monitoring Data Delay**: CES data typically lags 5 minutes; a real-time query may return no data points.

> **SMN Subscription Confirmation**: email/SMS subscriptions stay `Pending` until the recipient clicks the confirmation link. See [references/smn-subscription-guide.md](references/smn-subscription-guide.md).

> **Batch Operation Limits**: keep a single batch to ≤20 ECS instances to avoid API timeouts.

> **Credential Security**:
>
> - ✅ `hcloud configure init` — the only credential source (encrypted `~/.hcloud/config.json`)
> - ⚠️ `HUAWEI_CLOUD_REGION` / `HW_REGION_NAME` set the scripts' `--cli-region` default — region only, not authentication
> - ❌ Never hardcode AK/SK, never pass `--cli-access-key` / `--cli-secret-key` on a command line, never export AK/SK environment variables (hcloud ignores them anyway)

## Reference Documents

- [CLI Installation Guide](references/cli-installation-guide.md)
- [IAM Policies](references/iam-policies.md)
- [Related APIs](references/related-apis.md)
- [Troubleshooting](references/troubleshooting.md)
- [SMN Subscription Guide](references/smn-subscription-guide.md)
- [Verification Method](references/verification-method.md)
- [Common Commands](references/common-commands.md)
- [Memory Monitoring Guide](references/memory-monitoring-guide.md)
- [Acceptance Criteria](references/acceptance-criteria.md)
