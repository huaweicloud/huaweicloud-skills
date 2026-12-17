# Troubleshooting

Solutions for the issues encountered when using the CES alarm automation skill.

## Installation Issues

### Issue 1: hcloud Command Not Found

**Symptom**: `hcloud version` returns "command not found"

**Solution**:

```bash
# Install KooCLI with the official script (recommended)
curl -o hcloud_install.sh https://cn-north-4-hdn-koocli.obs.cn-north-4.myhuaweicloud.com/cli/latest/hcloud_install.sh
bash hcloud_install.sh

# Note: KooCLI (hcloud) has no official pip package. The third-party `hcloud`
# package on PyPI is a different, unrelated library and will NOT install the CLI.
```

### Issue 2: KooCLI Version Too Low

**Symptom**: `hcloud version` returns a version below 7.2.2

**Solution**:

```bash
# Upgrade in place by re-running the install script
curl -o hcloud_install.sh https://cn-north-4-hdn-koocli.obs.cn-north-4.myhuaweicloud.com/cli/latest/hcloud_install.sh
bash hcloud_install.sh

# Verify the version
hcloud version
```

## Configuration Issues

### Issue 3: AK/SK Not Configured

**Symptom**: commands fail with "AK/SK not configured" or "no credentials"

**Solution**: credentials are configured only through the interactive `hcloud configure init` (written to
`~/.hcloud/config.json`). Do not pass AK/SK on a command line and do not export AK/SK environment
variables — hcloud ignores them.

```bash
# Configure the profile interactively (AK/SK, region, project id)
hcloud configure init

# Verify the configuration (AK/SK are masked)
hcloud configure list
```

### Issue 4: 403 Forbidden

**Symptom**: API calls return 403 Forbidden

**Solution**:

1. Check IAM permissions — `CES FullAccess`, `ECS ReadOnlyAccess`, `SMN FullAccess` must be granted.
2. Confirm the configured AK/SK belong to that user (`hcloud configure list`).
3. Confirm the region matches the resource location.

```bash
# Check the resource region
hcloud ECS ListServersDetails --cli-region=cn-north-4 --limit=1

# Verify CES / SMN access
hcloud CES ListAlarmRules --cli-region=cn-north-4 --limit=1
hcloud SMN ListTopics --cli-region=cn-north-4 --limit=1
```

## Alarm Creation Issues

### Issue 5: Alarm Creation Fails

**Symptom**: `CreateAlarmRules` returns an error

**Possible Causes**:

1. Invalid metric name for the namespace
2. Threshold out of range (0-100 for percentage metrics)
3. Missing required parameters
4. Insufficient permissions

**Solution**:

```bash
# Verify the metric belongs to the namespace
hcloud CES ListMetrics --cli-region=cn-north-4 --namespace=SYS.ECS

# Validate the arguments without creating anything
./scripts/create_alert_rules.sh --template web --ecs-ids ecs-001 --dry-run
```

### Issue 6: Duplicate Alarm Name

**Symptom**: "Alarm with this name already exists"

**Solution**: alarm names must be unique per project — use a suffix or a timestamp, and check the
existing rules first with `./scripts/list_alarms.sh`.

## Monitoring Data Issues

### Issue 7: No Monitoring Data Returned

**Symptom**: `ShowMetricData` returns an empty `datapoints` list

**Possible Causes**:

1. `--from` / `--to` are not epoch **milliseconds** (13 digits), or the window is shorter than one `--period`
2. ECS instance stopped
3. Data collection delay (about 5 minutes)
4. Wrong instance ID, or the metric is not collected for that instance

**Solution**:

```bash
# Check the instance state
hcloud ECS ListServersDetails --cli-region=cn-north-4 --limit=100

# Verify the instance ID used by the script
./scripts/list_ecs.sh --format ids

# Retry after 5-10 minutes
./scripts/batch_query_metrics.sh --ecs-ids ecs-001 --metric cpu_util --period 1h
```

### Issue 8: Metric Data Delay

**Symptom**: monitoring data lags real time by 5-10 minutes

**Solution**: expected behavior — CES aggregates raw data into the start of each aggregation period.

## Notification Issues

### Issue 9: SMN Subscription Fails

**Symptom**: `AddSubscription` returns an error

**Possible Causes**:

1. Invalid topic URN — the format is `urn:smn:<region>:<project-id>:<topic-name>`
2. Topic does not exist in that region
3. Insufficient SMN permissions

**Solution**:

```bash
# List the available topics (copy the exact topic_urn)
hcloud SMN ListTopics --cli-region=cn-north-4

# Verify the SMN and CES permissions
hcloud SMN ListTopics --cli-region=cn-north-4 --limit=1
hcloud CES ListAlarmRules --cli-region=cn-north-4 --limit=1
```

### Issue 10: Notifications Not Received

**Symptom**: the alarm fires but no notification arrives

**Solution**:

1. Verify the subscription status is `Confirmed` (`./scripts/list_subscriptions.sh --subscriptions`).
2. Check the spam folder / SMS gateway.
3. Send a test message (the parameter is `--topic_urn`, with an underscore):

```bash
hcloud SMN PublishMessage --cli-region=cn-north-4 --topic_urn=<topic_urn> --message="Test notification"
```

## Script Execution Issues

### Issue 11: Script Permission Denied

**Symptom**: running a script returns "Permission denied"

**Solution**:

```bash
# Add the execute bit
chmod +x scripts/*.sh

# Or invoke bash explicitly
bash scripts/list_ecs.sh --help
```

### Issue 12: Unexpected Argument / Usage Error

**Symptom**: the script prints `Usage: ...` or `Error: unexpected argument` and exits non-zero.

**Cause**: the scripts accept options only (`--name`, `--format`, `--region`, …). A directory path, a
stray value or a misspelled option is rejected on purpose — silent acceptance would run the wrong query.

**Solution**: run the script from the skill root with the documented options, or ask for the usage block:

```bash
cd <skill-dir>
bash scripts/list_ecs.sh --help
```

### Issue 13: hcloud Failure Was Silent (Fixed)

**Symptom**: a script used to print an empty table and exit 0 when hcloud failed.

**Behavior now**: the scripts capture hcloud stderr, print it as `[ERROR] hcloud <operation> failed (exit
<code>)` together with the original error text, and exit non-zero. Re-run the underlying command to see
the full message:

```bash
hcloud ECS ListServersDetails --cli-region=cn-north-4 --limit=100
```

## Parameter Format Issues

### Issue 14: hcloud Parameter Format Error

**Symptom**: commands fail with parameter parsing errors such as "Unknown parameter"

**Solution**: hcloud requires `--param=value` (equals sign), parameter names use underscores exactly as
published (`--topic_urn`, `--metric_name`, `--alarm_id`), and the region parameter is `--cli-region` — the
only region parameter the CLI publishes in `--help`. `--region` is not published: some KooCLI builds accept
it as an undocumented alias, others reject it, so this skill only ever emits `--cli-region`.

```bash
# ✅ Correct
hcloud CES ListAlarmRules --cli-region=cn-north-4 --limit=10

# ❌ Forbidden (incorrect) — space-separated value
hcloud CES ListAlarmRules --cli-region cn-north-4          # forbidden: space-separated

# ❌ Forbidden (incorrect) — hyphenated parameter name; hcloud uses --topic_urn
hcloud SMN PublishMessage --topic-urn=<urn> --message="test"   # forbidden: wrong parameter name
```

## Related Documents

- [Common Commands](common-commands.md)
- [CLI Installation Guide](cli-installation-guide.md)
- [IAM Policies](iam-policies.md)
- [SMN Subscription Guide](smn-subscription-guide.md)
- [Memory Monitoring Guide](memory-monitoring-guide.md)
- [Official CES Documentation](https://support.huaweicloud.com/ces/index.html)
