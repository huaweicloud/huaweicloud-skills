# Related APIs

Core Huawei Cloud CES / SMN / ECS APIs used by this skill, with the exact hcloud parameter names
(underscores, `--param=value`, always `--cli-region`).

> All timestamps passed to `ShowMetricData` / `ListAlarmHistories` are **epoch values**, and for
> `ShowMetricData` they are **milliseconds** (13 digits). ISO 8601 strings are rejected.

> **Placeholders**: `ecs-001` (an ECS instance ID) and `al0000000000000000000` (a 24-character alarm rule
> ID) are illustrative values. Replace them with real IDs before running any write command; list them with
> `./scripts/list_ecs.sh --format ids` and `./scripts/list_alarms.sh --format ids`.

## Core CES APIs

### CreateAlarm

**Function**: create a single alarm rule (v1 API; the scripts use the newer `CreateAlarmRules`)

**API**: `POST /v1.0/{project_id}/alarms`

**hcloud Command**:

```bash
hcloud CES CreateAlarm \
  --cli-region=cn-north-4 \
  --alarm_name=ecs-cpu-alarm \
  --alarm_enabled=true \
  --alarm_level=2 \
  --metric.namespace=SYS.ECS \
  --metric.metric_name=cpu_util \
  --metric.dimensions.0.name=instance_id \
  --metric.dimensions.0.value=ecs-001 \
  --condition.comparison_operator=">" \
  --condition.filter=average \
  --condition.period=300 \
  --condition.value=80 \
  --condition.count=3 \
  --condition.unit=%
```

**Key Parameters**:

- `alarm_name`: alarm rule name (unique per project)
- `metric.namespace` / `metric.metric_name`: metric coordinates (`SYS.ECS` + `cpu_util`, `AGT.ECS` + `mem_usedPercent`)
- `metric.dimensions.N.name` / `.value`: monitoring dimension (e.g. `instance_id`)
- `condition.*`: threshold expression (`comparison_operator`, `filter`, `period`, `value`, `count`, `unit`)
- Notification binding is not part of this call — use `UpdateAlarmNotifications` (below)

### CreateAlarmRules

**Function**: create alarm rules for one or more instances (v2 API, wrapped by `create_alert_rules.sh`)

**hcloud Command**:

```bash
hcloud CES CreateAlarmRules \
  --cli-region=cn-north-4 \
  --name=ECS-cpu-util-alarm \
  --namespace=SYS.ECS \
  --type=MULTI_INSTANCE \
  --enabled=true \
  --notification_enabled=false \
  --resources.1.1.name=instance_id \
  --resources.1.1.value=ecs-001 \
  --policies.1.metric_name=cpu_util \
  --policies.1.namespace=SYS.ECS \
  --policies.1.comparison_operator=">" \
  --policies.1.value=80 \
  --policies.1.period=300 \
  --policies.1.count=3 \
  --policies.1.unit=% \
  --policies.1.filter=average \
  --policies.1.level=2
```

**Key Parameters**: `name`, `namespace`, `type` (`MULTI_INSTANCE` for a specific resource list),
`resources.[N].[N].name/--policies.[N].*`, `notification_enabled`, `alarm_notifications.[N].*`,
`ok_notifications.[N].*`.

### ListAlarms

**Function**: query alarm rules (v1 API). **There is no `--offset` parameter**, and `--start` is a
paging cursor that must be an existing `alarm_id` (24 chars, `al` prefix) — not a numeric offset.

**API**: `GET /v1.0/{project_id}/alarms`

**hcloud Command**:

```bash
hcloud CES ListAlarms \
  --cli-region=cn-north-4 \
  --limit=100
```

**Key Parameters**:

- `limit`: page size (max 100)
- `start`: optional paging cursor — pass the last `alarm_id` of the previous page
- `order`: sort order (`asc` / `desc`)
- Response is keyed by `metric_alarms` (v1), not `alarms`

### ListAlarmRules

**Function**: query alarm rules (v2 API, used by `list_alarms.sh`). This one **does** support `--offset`
and filters such as `--name`, `--namespace`, `--alarm_id`.

```bash
hcloud CES ListAlarmRules \
  --cli-region=cn-north-4 \
  --limit=100 \
  --offset=0
```

### UpdateAlarm

> ⚠️ **Reference API only — this skill ships no script wrapper.** To change a threshold/metric, recreate
> the rule in the CES console; to change only notifications use `./scripts/update_alarm_notifications.sh`.

**Function**: update alarm rule configuration

**API**: `PUT /v1.0/{project_id}/alarms/{alarm_id}`

**hcloud Command**:

```bash
hcloud CES UpdateAlarm \
  --cli-region=cn-north-4 \
  --alarm_id=al0000000000000000000 \
  --alarm_name=updated-alarm-name \
  --condition.value=90
```

**Key Parameters**: `alarm_id` (path), `alarm_name`, `alarm_description`, `alarm_level`,
`alarm_action_enabled`, `condition.comparison_operator`, `condition.value`, `condition.filter`,
`condition.period`, `condition.count`, `condition.unit`.

### UpdateAlarmNotifications

**Function**: bind or unbind the SMN notification of an alarm rule (wrapped by
`update_alarm_notifications.sh`)

```bash
hcloud CES UpdateAlarmNotifications \
  --cli-region=cn-north-4 \
  --alarm_id=al0000000000000000000 \
  --notification_enabled=true \
  --notification_begin_time=00:00 \
  --notification_end_time=23:59 \
  --alarm_notifications.1.notification_list.1=urn:smn:cn-north-4:xxx:ECS_ALARM_NOTIFY \
  --alarm_notifications.1.type=notification \
  --ok_notifications.1.notification_list.1=urn:smn:cn-north-4:xxx:ECS_ALARM_NOTIFY \
  --ok_notifications.1.type=notification
```

### ShowMetricData

**Function**: query monitoring metric data

**API**: `POST /v1.0/{project_id}/metric-data`

**hcloud Command**:

```bash
hcloud CES ShowMetricData \
  --cli-region=cn-north-4 \
  --namespace=SYS.ECS \
  --metric_name=cpu_util \
  --dim.0=instance_id,ecs-001 \
  --from=1735689600000 \
  --to=1735693200000 \
  --period=300 \
  --filter=average
```

**Key Parameters**:

- `namespace`: `SYS.ECS` for host metrics, `AGT.ECS` for Agent-collected metrics (memory, disk usage)
- `metric_name`: metric to query
- `dim.N`: `key,value` dimension, e.g. `instance_id,<ecs-id>`
- `from` / `to`: **epoch milliseconds** (integer, 13 digits); set `from` at least one `period` earlier than `to`
- `period`: aggregation interval in seconds (`1|60|300|1200|3600|14400|86400`)
- `filter`: `average`, `max`, `min`, `sum`, `variance`

### ListMetrics

**Function**: query the available metrics of a namespace

**API**: `GET /v1.0/{project_id}/metrics`

```bash
hcloud CES ListMetrics \
  --cli-region=cn-north-4 \
  --namespace=SYS.ECS
```

## SMN APIs (Notifications)

### ListTopics

```bash
hcloud SMN ListTopics --cli-region=cn-north-4 --limit=100
```

### AddSubscription

**Function**: subscribe an endpoint to a topic

**API**: `POST /v2/{project_id}/notifications/topics/{topic_urn}/subscriptions`

```bash
hcloud SMN AddSubscription \
  --cli-region=cn-north-4 \
  --topic_urn=urn:smn:cn-north-4:xxx:ECS_ALARM_NOTIFY \
  --protocol=email \
  --endpoint=user@example.com \
  --remark="ECS CPU alarm notification"
```

### PublishMessage

**Function**: send a test message (the topic parameter is `--topic_urn`, with an underscore)

```bash
hcloud SMN PublishMessage \
  --cli-region=cn-north-4 \
  --topic_urn=urn:smn:cn-north-4:xxx:ECS_ALARM_NOTIFY \
  --message="Test notification"
```

### BatchDeleteSubscriptions

**Function**: unsubscribe endpoint(s) from a topic

**API**: `DELETE /v2/{project_id}/notifications/topics/{topic_urn}/subscriptions`

```bash
hcloud SMN BatchDeleteSubscriptions \
  --cli-region=cn-north-4 \
  --subscription_urns.1.subscription_urn=urn:smn:cn-north-4:xxx:ECS_ALARM_NOTIFY:subscription-001
```

## ECS APIs (Instance Query)

### ListServersDetails

**Function**: query ECS instance details

**API**: `GET /v1/{project_id}/cloudservers/details`

```bash
hcloud ECS ListServersDetails --cli-region=cn-north-4 --limit=100
```

## API Documentation References

- [CES API Reference](https://support.huaweicloud.com/api-ces/ces_03_0001.html)
- [SMN API Reference](https://support.huaweicloud.com/api-smn/smn-api-170301001.html)
- [ECS API Reference](https://support.huaweicloud.com/api-ecs/ecs_01_0100.html)

## Related Documents

- [Common Commands](common-commands.md)
- [Troubleshooting](troubleshooting.md)
- [IAM Policies](iam-policies.md)
- [Acceptance Criteria](acceptance-criteria.md)