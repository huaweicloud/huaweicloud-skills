# Acceptance Criteria

## Overview

Acceptance criteria for the Huawei Cloud ECS Alert skill. All criteria must hold before the skill is
considered production-ready, and each is verifiable with the listed command.

## 1. Prerequisites

| # | Criterion | Verification Method |
|---|-----------|---------------------|
| 1.1 | hcloud CLI v7.2.2+ is installed | `hcloud version` |
| 1.2 | Credentials are configured through `hcloud configure init` | `hcloud configure list` shows a profile with masked AK/SK |
| 1.3 | Python 3.8+ is available | `python3 --version` |
| 1.4 | jq is installed for JSON post-processing | `jq --version` |

## 2. Query Operations (Read-Only)

| # | Criterion | Verification Method |
|---|-----------|---------------------|
| 2.1 | `list_ecs.sh` returns the ECS instance list in table format | `./scripts/list_ecs.sh` |
| 2.2 | `list_ecs.sh --format json` writes valid JSON | `./scripts/list_ecs.sh --format json > ecs.json` then `jq . ecs.json` |
| 2.3 | `list_ecs.sh --name <filter>` filters by instance name | `./scripts/list_ecs.sh --name ecs-test` |
| 2.4 | `list_alarms.sh` returns the alarm rule list | `./scripts/list_alarms.sh` |
| 2.5 | `list_subscriptions.sh --topics` returns SMN topics | `./scripts/list_subscriptions.sh --topics` |
| 2.6 | `list_subscriptions.sh --subscriptions` returns SMN subscriptions | `./scripts/list_subscriptions.sh --subscriptions` |
| 2.7 | `batch_query_metrics.sh` returns metrics for the specified ECS | `./scripts/batch_query_metrics.sh --ecs-ids <id> --metric cpu_util` |

## 3. Create Operations (Write - Requires User Confirmation)

| # | Criterion | Verification Method |
|---|-----------|---------------------|
| 3.1 | `create_alert_rules.sh --template web` creates web-server alarm rules | Dry run: `--dry-run` |
| 3.2 | `create_alert_rules.sh --template database` creates DB-server alarm rules | Dry run: `--dry-run` |
| 3.3 | `manage_notifications.sh --action create` creates an SMN subscription | Create + verify + clean up |
| 3.4 | `create_email_subscription.sh --email <addr>` creates an email subscription | Create + verify + clean up |
| 3.5 | All create operations prompt for user confirmation before execution | Script flow review (SKILL.md Parameter Confirmation) |

## 4. Update Operations (Write - Requires User Confirmation)

| # | Criterion | Verification Method |
|---|-----------|---------------------|
| 4.1 | `update_alarm_notifications.sh --action add` binds an SMN topic to an alarm | Dry run or test project |
| 4.2 | `update_alarm_notifications.sh --action remove` unbinds the notification | Dry run or test project |

## 5. Delete Operations (Write - Requires User Confirmation)

| # | Criterion | Verification Method |
|---|-----------|---------------------|
| 5.1 | `manage_notifications.sh --action delete` deletes an SMN subscription | Create + delete + verify |
| 5.2 | Delete uses the correct API: `BatchDeleteSubscriptions` | Code review |
| 5.3 | Delete prompts for user confirmation | Script flow review |

## 6. Error Handling

| # | Criterion | Verification Method |
|---|-----------|---------------------|
| 6.1 | Missing hcloud CLI produces a clear error and non-zero exit | `PATH=/usr/bin:/bin ./scripts/list_ecs.sh` |
| 6.2 | Missing credentials produces guidance to run `hcloud configure init` | Run against an unconfigured profile |
| 6.3 | An invalid ECS ID surfaces the API error instead of an empty table | `./scripts/batch_query_metrics.sh --ecs-ids invalid-id --metric cpu_util` |
| 6.4 | A failing hcloud call prints `[ERROR] hcloud <operation> failed (exit <code>)` plus the original stderr and exits non-zero | Point the scripts at an unreachable region |
| 6.5 | Every script supports `--help` / `-h` and exits 0 | `./scripts/*.sh --help` |
| 6.6 | Unknown options or a stray directory argument print the usage block and exit non-zero | `./scripts/list_ecs.sh /some/dir` |

## 7. Security

| # | Criterion | Verification Method |
|---|-----------|---------------------|
| 7.1 | No hardcoded AK/SK literal in any file | `grep -rn "access_key\|secret_key" scripts/ SKILL.md references/` shows documentation only |
| 7.2 | Credentials come only from `hcloud configure init` (`~/.hcloud/config.json`) | Code review |
| 7.3 | No credential value is printed to stdout/stderr | Review + run without credentials |
| 7.4 | Write operations require user confirmation | SKILL.md Parameter Confirmation section |
| 7.5 | Scripts use `set -e` for fail-fast behavior | Code review |
| 7.6 | No per-call `--cli-access-key` / `--cli-secret-key` and no AK/SK environment-variable export anywhere | `grep -rn "cli-access-key\|cli-secret-key" SKILL.md references/ scripts/` returns only prohibition text |
| 7.7 | Static security scan passes (no FAIL) | `validate-skill.sh -s <skill-dir>` reports SEC-001/SEC-002 PASS |

## 8. Compatibility

| # | Criterion | Verification Method |
|---|-----------|---------------------|
| 8.1 | `--cli-region` is accepted by every documented hcloud command | Review + `hcloud <svc> <op> --help` |
| 8.2 | Scripts honor `HUAWEI_CLOUD_REGION` / `HW_REGION_NAME` for their `--cli-region` default | `HUAWEI_CLOUD_REGION=cn-east-3 ./scripts/list_ecs.sh` |
| 8.3 | Default region is `cn-north-4` when nothing is set | Unset region variables and run a script |
| 8.4 | Documented hcloud parameter names match the CLI (`--topic_urn`, `--metric_name`, `--alarm_id`) | `hcloud <svc> <op> --help` |
| 8.5 | `ShowMetricData --from/--to` documented as epoch milliseconds | Review `related-apis.md` and SKILL.md |

## 9. Documentation

| # | Criterion | Verification Method |
|---|-----------|---------------------|
| 9.1 | SKILL.md contains a `## Workflow` section | Section exists |
| 9.2 | SKILL.md contains a `## Core Commands` section | Section exists |
| 9.3 | SKILL.md contains a `## Reference Documents` section listing all 8 reference files | Section exists; every link resolves |
| 9.4 | SKILL.md contains a `## Parameter Confirmation` section | Section exists |
| 9.5 | `references/acceptance-criteria.md` exists | File exists |
| 9.6 | All scripts have `--help` documentation | Run `--help` on each script |
| 9.7 | SKILL.md frontmatter has `name`, `description` (with trigger words) and `triggers`; the `version` field stays absent per the v1 skill specification | Frontmatter review |
| 9.8 | Reference documents agree with SKILL.md (same region/parameter/time conventions) | Cross-read; `validate-skill.sh` WARN-free on CLI format |

## 10. Integration

| # | Criterion | Verification Method |
|---|-----------|---------------------|
| 10.1 | Skill triggers on "ECS alert", "create alert", "monitoring alert", "告警规则", "ECS 监控" | Trigger keyword test |
| 10.2 | Skill refuses unrelated (non-ECS alarm) requests | Send an unrelated request |
| 10.3 | Skill guides credential setup when `hcloud configure list` shows nothing | Run without credentials |

## Related Documents

- [Common Commands](common-commands.md)
- [Related APIs](related-apis.md)
- [Troubleshooting](troubleshooting.md)
- [IAM Policies](iam-policies.md)
- [SMN Subscription Guide](smn-subscription-guide.md)
- [Memory Monitoring Guide](memory-monitoring-guide.md)