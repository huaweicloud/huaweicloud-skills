# Verification Method — Huawei Cloud ECS Alert

How to prove the skill works, step by step. Every check states the command and the result to expect.

## Table of Contents

- [1. Environment](#1-environment)
- [2. Read-Only Queries](#2-read-only-queries)
- [3. Write Operations](#3-write-operations)
- [4. Failure Handling](#4-failure-handling)
- [5. End-to-End Run](#5-end-to-end-run)

---

## 1. Environment

### Step 1: hcloud is installed and recent

```bash
hcloud version
```

**Expected**: `Current KooCLI version: 7.2.2` or newer.

### Step 2: credentials are configured

```bash
hcloud configure list
```

**Expected**: a profile whose `accessKeyId` is masked (`HPU****CD2`). Keys are encrypted into
`~/.hcloud/config.json`; nothing is passed on the command line.

### Step 3: the bundled environment check passes

```bash
./scripts/check_env.sh
```

**Expected**: exit code `0`, four steps reported (`hcloud`, credentials, region, CES/SMN reachability),
and a `Next steps:` block at the end.

### Step 4: region resolution

```bash
HUAWEI_CLOUD_REGION=cn-north-4 ./scripts/list_alarms.sh --format json >/dev/null; echo "exit=$?"
```

**Expected**: `exit=0`. The scripts read `HW_REGION_NAME` / `HUAWEI_CLOUD_REGION` to fill `--cli-region`
(default `cn-north-4`). Pointing them at a region that does not exist must fail loudly (see §4).

---

## 2. Read-Only Queries

### Step 1: ECS instances

```bash
./scripts/list_ecs.sh --format ids
```

**Expected**: one instance ID per line, exit code `0`. An empty list is a valid answer (no ECS in the
region) — it is not an error.

### Step 2: alarm rules

```bash
./scripts/list_alarms.sh --format json > /tmp/alarms.json; echo "exit=$?"
```

**Expected**: `exit=0` and a JSON document with an `alarms` array. Each element carries `alarm_id`,
`name`, `namespace`, `policies[*].metric_name` and `notification_enabled`.

### Step 3: SMN topics and subscriptions

```bash
./scripts/list_subscriptions.sh --topics
./scripts/list_subscriptions.sh --subscriptions
```

**Expected**: `Found N topic(s)` with `Topic Name` / `Topic URN` columns, then either a subscription table
or `No SMN subscriptions found`. Both exit `0`.

### Step 4: the equivalent CLI calls

```bash
hcloud ECS ListServersDetails --cli-region=cn-north-4 --limit=1
hcloud CES ListAlarmRules --cli-region=cn-north-4 --limit=1
hcloud SMN ListTopics --cli-region=cn-north-4 --limit=1
```

**Expected**: JSON for each call. If any of them prints `[USE_ERROR]` instead of JSON, the parameter or
region is wrong — fix it before continuing (the scripts already treat that text as a failure).

### Step 5: metric data

```bash
./scripts/batch_query_metrics.sh --ecs-ids <ecs-id> --metric cpu_util --period 1h --format table
```

**Expected**: a block per instance with `Data points`, `Average`, `Maximum`, `Minimum`. CES lags about
5 minutes, so a brand-new instance may legitimately report `0` data points.

---

## 3. Write Operations

> Every write needs explicit user confirmation of the target resources first. Do not verify writes against
> production instances without permission.

### Step 1: create alarm rules

```bash
./scripts/create_alert_rules.sh --template web --ecs-ids <ecs-id-1>,<ecs-id-2>
```

**Expected**: one `Creating alarm rules...` block per metric and no `[ERROR]` line. The command exits `0`
only when every rule was accepted by the API.

### Step 2: read back the rules

```bash
./scripts/list_alarms.sh --name <instance-name>
```

**Expected**: the new rules appear with the metric (`cpu_util`), threshold (`value: 70`) and level from the
template. A rule that is missing from this list was not created — re-run Step 1 and read the error text.

### Step 3: bind a notification

```bash
./scripts/update_alarm_notifications.sh --action add --alarm-id <alarm-id> --smn-topic-urn <topic-urn>
```

**Expected**: `notification_enabled: true` when the same alarm is read back through
`./scripts/list_alarms.sh --format json`.

### Step 4: SMN subscription state

```bash
./scripts/list_subscriptions.sh --subscriptions
```

**Expected**: the new subscription is listed. Email/SMS subscriptions stay `Pending` until the recipient
confirms the link — `Pending` is the correct state right after creation, not a failure.

---

## 4. Failure Handling

### Step 1: an unsupported region must fail, not silently return empty

```bash
./scripts/list_alarms.sh --region=nope-1; echo "exit=$?"
```

**Expected**: exit code `1` and a line `[ERROR] hcloud CES ListAlarmRules failed`, followed by the
`[USE_ERROR]The value of cli-region is not supported` text. An empty table with exit `0` would mean the
hcloud error was swallowed — that is a defect.

### Step 2: missing required arguments are rejected

```bash
./scripts/batch_query_metrics.sh; echo "exit=$?"
./scripts/create_alert_rules.sh; echo "exit=$?"
```

**Expected**: exit code `2` with `Error: --ecs-ids is required (comma-separated instance IDs)` and a
pointer to `--help`.

### Step 3: unknown options are rejected

```bash
./scripts/list_ecs.sh --bogus-flag; echo "exit=$?"
```

**Expected**: exit code `2` with `Error: unknown option or argument '--bogus-flag'`.

### Step 4: a directory argument is rejected

```bash
./scripts/list_ecs.sh /tmp; echo "exit=$?"
```

**Expected**: exit code `2` with `Error: unexpected directory argument '/tmp'`.

### Step 5: space-separated hcloud parameters are rejected

```bash
hcloud CES ListAlarmRules --cli-region cn-north-4
```

**Expected**: `[USE_ERROR]The cn-north-4 parameter format must be '--param=value'.`

---

## 5. End-to-End Run

```bash
# 1) environment
./scripts/check_env.sh

# 2) inventory
./scripts/list_ecs.sh --format ids > /tmp/ecs-ids.txt

# 3) create rules for the first two instances (confirmed with the user first)
IDS=$(head -2 /tmp/ecs-ids.txt | paste -sd, -)
./scripts/create_alert_rules.sh --template web --ecs-ids "$IDS"

# 4) verify rules and metric flow
./scripts/list_alarms.sh --format json > /tmp/alarms.json
./scripts/batch_query_metrics.sh --ecs-ids "$IDS" --metric cpu_util --period 1h --format table

# 5) notification wiring
./scripts/list_subscriptions.sh --topics
```

**Expected**: every command exits `0`, step 3 produces one rule per metric per instance, step 4 shows the
rules plus data points (or a clear "no data yet" result), and step 5 lists the topic used for notifications.

A skill run is only verified when the read-back in step 4 shows the resources that step 3 created — the
create output alone is not evidence.

## Related Documents

- [Acceptance Criteria](acceptance-criteria.md)
- [Troubleshooting](troubleshooting.md)
- [Common Commands](common-commands.md)
- [CLI Installation Guide](cli-installation-guide.md)
